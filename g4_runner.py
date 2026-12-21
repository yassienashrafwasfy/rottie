"""Concurrent family generation with a single background batch publisher."""

import json
import re
import signal
import subprocess
import sys
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from functools import partial
from itertools import islice
from queue import Queue
from threading import Condition, Event, Lock, Thread
from time import monotonic, sleep

from export_reviewed import checked_rows, family_cases, safe_family
from generate_pilot import (FAMILY_ATTEMPTS, GENERATION_ERRORS, VARIANTS, DidNotFlip, RelabelContrastError, RejectedReview, assignments,
                            failure_reason, flip_feedback, terminal_flip, mechanism_for, run_family, save_disputes)
from g4_servers import ROOT
from offline import prefix_cases, PENDING_IMAGES, schema_properties, visible_conversation
from plan_pilot import check_wording_reuse, pilot_schedule
from publish_batches import atomic_write, batch_name
from splits import assign_splits, template_key


CASE_ID = re.compile(r"(.+)-(" + "|".join(VARIANTS) + r")(?P<prefix_or_opposing>-opposing|-prefix-.+)?")
DRAIN_SECONDS = 120


def family_split(case, seed):
    return assign_splits([case], seed)[case["id"]]


class Published:
    """Index the family, target and visible conversation keys available in exported rows."""

    def __init__(self, seed, source):
        self.seed = seed
        self.families = {}
        self.targets = {}
        self.templates = {}
        with source.open(encoding="utf-8") as stream:
            self.next_batch = json.loads(next(stream))
            previous = None
            for line in stream:
                case_id, split, visible = json.loads(line)
                match = CASE_ID.fullmatch(case_id)
                assert match and split in {"train", "development", "test"}
                family = match[1]
                assert self.families.setdefault(family, split) == split, family
                # Export places the three output modes for each case together.
                if (case_id, split, visible) == previous:
                    continue
                previous = (case_id, split, visible)
                target = json.loads(visible)["turns"][-1]["text"]
                if not (match["prefix_or_opposing"] or "").startswith("-prefix-"):
                    self.targets.setdefault(target, family)
                # A legacy conflict cannot be extended by a new family.
                key = template_key(visible)
                if self.templates.setdefault(key, split) != split:
                    self.templates[key] = None

    def add(self, record):
        family = record["family_id"]
        cases = family_cases(record)
        keys = {template_key(visible_conversation(label["conversation"])) for case in cases
                for label in (case, *prefix_cases(case))}
        fixed = {self.templates[key] for key in keys if key in self.templates}
        if None in fixed or len(fixed) > 1:
            return None
        split = next(iter(fixed)) if fixed else family_split(cases[0], self.seed)
        if any(case.get("split", split) != split for case in cases):
            return None
        self.families[family] = split
        self.templates.update(dict.fromkeys(keys, split))
        return {case["id"]: split for case in cases}


class Publisher:
    def __init__(self, work, repo, env):
        self.work = work
        self.repo = repo
        self.env = env
        self.queue = Queue()
        self.changed = Condition()
        self.pushed = 0
        self.last = None
        self.retries = 0
        self.thread = Thread(target=self.upload, daemon=True)

    def command(self, action, path):
        return subprocess.run(
            [sys.executable, ROOT / "g4_hub.py", action, self.repo, path],
            env=self.env, capture_output=True, timeout=90 if action == "upload" else None,
        )

    def resume(self, seed):
        source = self.work / "hub-resume.jsonl"
        result = self.command("resume", source)
        assert result.returncode == 0, result.stderr.decode().strip()
        published = Published(seed, source)
        source.unlink()
        if published.next_batch:
            self.last = batch_name(published.next_batch - 1)
        return published

    def upload(self):
        while True:
            path, count = self.queue.get()
            delay = 2
            while True:
                try:
                    success = self.command("upload", path).returncode == 0
                except (OSError, subprocess.TimeoutExpired):
                    success = False
                with self.changed:
                    if success:
                        self.last = path.name
                        self.pushed += count
                        self.retries = 0
                        self.changed.notify_all()
                        break
                    self.retries += 1
                sleep(delay)
                delay = min(delay * 2, 60)

    def flush(self, done, timeout=None):
        with self.changed:
            return self.changed.wait_for(lambda: self.pushed == done, timeout)


class Session:
    def __init__(self, work, servers, repo, publisher_env, seed, batch_size, *, style_pool, launcher=None, reviewers=None, prefix_targets=1):
        assert batch_size > 0
        self.work = work
        self.servers = servers
        self.launcher = launcher
        self.seed = seed
        self.style_pool = style_pool
        self.prefix_targets = prefix_targets
        self.batch_size = batch_size
        rows = list(pilot_schedule(seed, release=True))
        check_wording_reuse(rows)
        self.publisher = Publisher(work, repo, publisher_env)
        self.index = self.publisher.resume(seed)
        self.next_batch = self.index.next_batch
        self.slot_count = sum(server.slots for server in servers.values())
        self.workers = 3 * self.slot_count
        self.stop = Event()
        self.lock = Lock()
        self.tokens = 0
        self.cutoffs = Counter(dict.fromkeys(("plan", "write", "edit", "filler", "annotate", "review"), 0))
        self.done = self.failed = self.dropped_disputed = 0
        self.pending = []
        self.schedule = assignments(
            (json.dumps(slot) for slot in rows),
            self.index.families, reviewers, vllm=launcher is not None,
        )
        self.ready = False
        self.ended = False
        self.log = work / "families.jsonl"

    def claim(self, family, text):
        with self.lock:
            return self.index.targets.setdefault(text, family) == family

    def client(self, server, stage, messages, **options):
        reply = server.complete(self.stop, messages, **options)
        properties = schema_properties(options["response_format"]["schema"])
        if stage == "writer":
            stage = next((name for field, name in (("situation", "plan"), ("edits", "edit"), ("before_block", "write"), ("texts", "write"))
                          if field in properties), "write" if "prefixItems" in properties.get("turns", {}) else "filler")
        with self.lock:
            self.tokens += reply.completion_tokens
            if reply.finish_reason == "length" or (reply.finish_reason is None and
                                                    reply.completion_tokens >= options["max_tokens"]):
                self.cutoffs[stage] += 1
        return reply

    def generate(self, slot, roles):
        family = slot["family_id"]
        servers = [self.servers[role] for role in roles]
        clients = [partial(self.client, server, stage) for server, stage in zip(servers, ("writer", "annotate", "review"), strict=True)]
        began = monotonic()
        reasons = Counter()
        diagnostics = {}
        for attempt in range(FAMILY_ATTEMPTS):
            attempts = {}
            try:
                record = run_family(
                    slot, *clients, family_seed=f"{self.seed}:{attempt}", models=tuple(server.alias for server in servers),
                    attempts=attempts, failure_reasons=reasons, plan_feedback=flip_feedback(reasons),
                    claim_target=partial(self.claim, family), style_pool=self.style_pool, diagnostics=diagnostics,
                    prefix_targets=self.prefix_targets,
                )
                break
            except (*GENERATION_ERRORS, OSError) as error:
                record = {"family_id": family, "failure": type(error).__name__,
                          "failure_reason": failure_reason(error), "diagnostics": diagnostics}
                if terminal_flip(error, attempt + 1) or isinstance(error, RejectedReview):
                    break
                if isinstance(error, (DidNotFlip, RelabelContrastError)):
                    continue
                if getattr(error, "pilot_stage", None) != "plan" or not flip_feedback(reasons):
                    break
        if "failure" in record and diagnostics.get("review_disagreement"):
            record["dropped_disputed"] = True
        mechanism = mechanism_for(slot)
        record.update(mechanism_id=mechanism["id"], rule=mechanism.get("rule"), gap=mechanism.get("gap"),
                      story_kind=slot.get("story_kind", "plain"), attempts=attempts,
                      family_attempts=attempt + 1, failure_reasons=dict(reasons))
        if diagnostics.get("disputes"):
            record["diagnostics"] = {**record.get("diagnostics", {}), "disputes": diagnostics["disputes"]}
        record["elapsed_seconds"] = round(monotonic() - began, 3)
        return record

    def collect(self, record, *, checkpoint=True):
        if safe_family(record):
            splits = self.index.add(record)
            if splits is None:
                record = {key: value for key, value in record.items() if key not in {"plan", "cases", "teacher_review"}}
                record.update(failure="SplitConflict", failure_reason="export/family: Connected group spans splits")
                record["failure_reasons"][record["failure_reason"]] = 1
            else:
                self.pending.append((record, splits))
                self.done += 1
        if not safe_family(record):
            self.failed += 1
            self.dropped_disputed += bool(record.get("dropped_disputed"))
        if checkpoint:
            save_disputes(self.log, record)
            with self.log.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        if self.ready:
            self.seal()

    def seal(self, *, final=False):
        while len(self.pending) >= self.batch_size or (final and self.pending):
            group = self.pending[:self.batch_size]
            splits = {case: split for _, mapping in group for case, split in mapping.items()}
            path = self.work / batch_name(self.next_batch)
            text_lines, image_lines = [], []
            for row in checked_rows((record for record, _ in group), splits):
                lines = image_lines if row.get("config") == PENDING_IMAGES else text_lines
                lines.append(json.dumps(row, ensure_ascii=False) + "\n")
            atomic_write(path, "".join(text_lines).encode())
            if image_lines:
                atomic_write(path.with_name(f"pending_images-{path.name}"), "".join(image_lines).encode())
            self.publisher.queue.put((path, len(group)))
            del self.pending[:len(group)]
            self.next_batch += 1

    def progress(self, active):
        elapsed = max(monotonic() - self.started, 0.001)
        with self.lock:
            cutoffs = "/".join(str(self.cutoffs[stage]) for stage in self.cutoffs)
            rate = (self.tokens - self.start_tokens) / elapsed
        with self.publisher.changed:
            last = self.publisher.last or "none"
            retries = self.publisher.retries
            waiting = self.done - self.publisher.pushed
        print(f"done {self.done} | failed {self.failed} | dropped_disputed {self.dropped_disputed} | "
              f"waiting {waiting} to publish | in flight {active} | "
              f"{3600 * (self.done - self.start_done) / elapsed:.1f} stories/hour | {rate:.1f} tokens/s | "
              f"next push at {self.done + self.batch_size - len(self.pending)} done | last pushed {last} | "
              f"Hub retries {retries} | length cut-offs (plan/write/edit/filler/annotate/review) {cutoffs}", flush=True)

    def run(self, slots, deadline, *, long=False):
        if self.launcher:
            from l4.batch_pilot import run

            def collect(record):
                if record["family_id"] not in self.index.families:
                    self.collect(record, checkpoint=False)

            def track(stage, reply, max_tokens):
                with self.lock:
                    self.tokens += reply.completion_tokens
                    if stage in self.cutoffs and (reply.finish_reason == "length" or (
                            reply.finish_reason is None and reply.completion_tokens >= max_tokens)):
                        self.cutoffs[stage] += 1

            run(None, self.work, 2**63 - 1, self.launcher.teachers, self.launcher.start,
                style_pool=self.style_pool, vllm=self.launcher.vllm, assigned=slots,
                on_record=collect, on_reply=track, deadline=deadline, notebook_seed=self.seed,
                known_targets=self.index.targets, residency=self.launcher.residency, prefix_targets=self.prefix_targets)
            return
        pool = ThreadPoolExecutor(max_workers=self.workers)
        active = set()
        report_at = monotonic() + 60
        exhausted = False
        interrupted = False
        previous_handler = None

        def interrupt(*_):
            nonlocal interrupted
            interrupted = True

        if long:
            previous_handler = signal.signal(signal.SIGINT, interrupt)

        def reap(timeout):
            finished, _ = wait(active, timeout=timeout, return_when=FIRST_COMPLETED)
            for future in finished:
                self.collect(future.result())
                active.remove(future)

        try:
            while monotonic() < deadline and not interrupted:
                while (len(active) < self.workers and not exhausted
                       and monotonic() < deadline and not interrupted):
                    item = next(slots, None)
                    if item is None:
                        exhausted = True
                    else:
                        active.add(pool.submit(self.generate, *item))
                if not active:
                    break
                now = monotonic()
                if long and now >= report_at:
                    self.progress(len(active))
                    report_at = now + 60
                tick = min(deadline, report_at) if long else deadline
                reap(max(0, min(1, tick - now)))
        except KeyboardInterrupt:
            if not long:
                raise
            interrupt()
        finally:
            if interrupted:
                print("Interrupted. Giving active families up to two minutes to finish.", flush=True)
            try:
                drain = monotonic() + DRAIN_SECONDS
                for future in tuple(active):
                    if future.cancel():
                        active.remove(future)
                while active and monotonic() < drain:
                    now = monotonic()
                    if long and now >= report_at:
                        self.progress(len(active))
                        report_at = now + 60
                    reap(max(0, min(1, drain - now)))
            except KeyboardInterrupt:
                if not long:
                    raise
            finally:
                if long or active:
                    self.stop.set()
                pool.shutdown(wait=False, cancel_futures=True)
                if previous_handler is not None:
                    signal.signal(signal.SIGINT, previous_handler)

    def trial(self, count):
        assert count >= 2
        began = monotonic()
        self.run(iter(islice(self.schedule, count)), float("inf"))
        elapsed = max(monotonic() - began, 0.001)
        assert self.done >= max(2, (count + 1) // 2), f"Only {self.done}/{count} trial stories finished"
        for record, _ in self.pending[:2]:
            print(f"\n{record['family_id']} ({record['elapsed_seconds']:.2f} seconds)")
            for case in record["cases"]:
                print(f"\n{case['id'].removeprefix(record['family_id'] + '-')} "
                      f"[{case['expected']['severity']} severity]")
                for turn in case["conversation"]["turns"]:
                    print(f"  {turn['speaker']}: {turn['text']}")
                print("  Labels:", json.dumps(case["expected"], ensure_ascii=False))
            print("  Review:", json.dumps(record["teacher_review"], ensure_ascii=False))
        print(f"\n{self.done}/{count} finished | {elapsed / self.done:.2f} seconds/story | "
              f"{self.tokens / elapsed:.1f} tokens/s | "
              f"{elapsed / self.done * self.batch_size / 3600:.2f} projected hours for {self.batch_size}")
        print("Running the next cell starts the long run and publishes publicly.")

    def long_run(self, hours):
        assert hours > 0 and not self.ready
        self.started = monotonic()
        self.start_tokens, self.start_done = self.tokens, self.done
        deadline = self.started + hours * 3600
        self.ready = True
        self.publisher.thread.start()
        try:
            self.seal()
            self.run(self.schedule, deadline, long=True)
            # Let a healthy publisher acknowledge the final full batch before reporting.
            self.publisher.flush(self.done - len(self.pending), timeout=2)
        except KeyboardInterrupt:
            self.stop.set()
        finally:
            self.ended = True
            self.progress(0)
            with self.publisher.changed:
                unpushed = self.done - self.publisher.pushed
            print(f"{unpushed} finished stories not yet pushed ({len(self.pending)} in the remainder).",
                  flush=True)

    def push(self, *, final=False):
        assert self.ended and final
        self.seal(final=True)
        self.publisher.flush(self.done)
        print(f"Published all {self.done} stories finished in this runtime.", flush=True)
