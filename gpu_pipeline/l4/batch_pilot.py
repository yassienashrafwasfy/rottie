"""Replay pilot families on a single GPU with durable per-attempt responses."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack, closing, contextmanager
from dataclasses import asdict
from functools import partial
from http.client import HTTPException
from fcntl import LOCK_EX, flock
from itertools import islice
from pathlib import Path
from random import Random
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from offline import schema_properties
from benchmark import TeacherReply, parse_teacher_json, teacher_options
from jsonschema import Draft202012Validator, ValidationError
from annotate_imported import annotate_imported
from g4_servers import (CONTEXT_PER_SLOT, MUSE_HANDOFF_VERSION, VLLM_TEACHERS, Server, VllmStartFailed, cached_vllm_weights,
                        VLLM_CONTEXT, VLLM_THINKING_ALLOWANCE, VLLM_VERSION,
                        VLLM_WHEEL_INDEX, install_vllm, serve_vllm, smi, vllm_complete, vllm_healthy)
from long_context import check_context
from inference import INFERENCE, draft_args
from plan_pilot import (ALL_KINDS, CONSENT_NEGATIVE_MECHANISMS, HARD_NEGATIVES, MECHANISMS, SEXTING,
                        held_out_hard_negatives, held_out_inputs, keyed_messages, keyed_wording,
                        situation_split)
from real_sources import import_sources, write_jsonl
from source_rules import SOURCES
from export_reviewed import load_jsonl, safe_family
from generate_pilot import (FAMILY_ATTEMPTS, GENERATION_ERRORS, ROLES, DidNotFlip, RejectedReview, RelabelContrastError,
                            VLLM_ROLES, assignments,
                            error_reason, failure_reason, flip_feedback, legacy_seed, mechanism_for, terminal_flip, resume_output,
                            run_family, save_disputes)

BACKEND = Path(os.environ.get("ROTTIE_BACKEND_DIR", "/tmp/rottie-backend-b13171"))
from style_pool import load_style_pool
SLOTS = {"serenity": 4, "inkling": 2, "qwen4": 2, "muse": 2}
# One port per model, so a late request can never be answered by the next model.
PORTS = {name: port for port, name in enumerate(("serenity", "qwen4", "inkling", "muse"), 18690)}


class NeedsModel(Exception):
    pass


class ConnectionLost(Exception):
    pass


class StartFailed(RuntimeError):
    pass


@contextmanager
def checkpoint_lock(run_dir):
    with (run_dir / "checkpoint.lock").open("a") as lock:
        flock(lock, LOCK_EX)
        yield


class Store:
    def __init__(self, run_dir, budget, serving=None):
        self.path = run_dir / "batch_state.sqlite"
        self.budget = budget
        self.serving = serving or {}
        self.lock = Lock()
        self.stage_clock = {}
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS families (
                    id TEXT PRIMARY KEY, generation INTEGER, attempt INTEGER, failed INTEGER
                );
                CREATE TABLE IF NOT EXISTS responses (
                    family TEXT, key TEXT, content TEXT, PRIMARY KEY (family, key)
                );
                CREATE TABLE IF NOT EXISTS rejected_attempts (
                    family TEXT, generation INTEGER, attempt INTEGER, reasons TEXT,
                    PRIMARY KEY (family, generation, attempt)
                );
                CREATE TABLE IF NOT EXISTS rejected_replies (
                    family TEXT NOT NULL, request_key TEXT NOT NULL, model TEXT NOT NULL,
                    stage TEXT NOT NULL, finish_reason TEXT, content TEXT NOT NULL,
                    schema_hash TEXT NOT NULL, reason TEXT, validation_error TEXT,
                    reasoning_length INTEGER, completion_tokens INTEGER, PRIMARY KEY (family, request_key)
                );
                CREATE TABLE IF NOT EXISTS targets (
                    digest TEXT PRIMARY KEY, family TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS stage_usage (
                    model TEXT, stage TEXT, requests INTEGER, seconds REAL,
                    prompt_tokens INTEGER, completion_tokens INTEGER, PRIMARY KEY (model, stage)
                );
                CREATE TABLE IF NOT EXISTS usage (requests INTEGER);
                INSERT INTO usage (requests) SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM usage);
            """)

            for table, columns in {
                "usage": {"model_load_seconds": "REAL NOT NULL DEFAULT 0", "model_loads": "INTEGER NOT NULL DEFAULT 0"},
                "stage_usage": {"wall_seconds": "REAL NOT NULL DEFAULT 0"},
                "rejected_replies": {"reason": "TEXT", "validation_error": "TEXT",
                                     "reasoning_length": "INTEGER", "completion_tokens": "INTEGER"},
            }.items():
                existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                for name, kind in columns.items():
                    if name not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")

    @contextmanager
    def measure_load(self):
        started = monotonic()
        try:
            yield
        finally:
            with self.connect() as db:
                db.execute("UPDATE usage SET model_loads=model_loads+1, model_load_seconds=model_load_seconds+?",
                           (monotonic() - started,))

    def summary(self):
        with self.connect() as db:
            seconds, loads = db.execute("SELECT model_load_seconds, model_loads FROM usage").fetchone()
            stages = ", ".join(f"{model}/{stage}={wall:.2f}s" for model, stage, wall in db.execute(
                "SELECT model, stage, wall_seconds FROM stage_usage ORDER BY model, stage"))
        print(f"Usage summary | loads={loads} load_time={seconds:.2f}s | {stages or 'no stage requests'}",
              flush=True)

    @contextmanager
    def connect(self):
        with self.lock, closing(sqlite3.connect(self.path, timeout=60)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            yield db

    def reject(self, db, family, generation, attempt, *, keep_responses=False, terminal=False):
        if not keep_responses:
            db.execute("DELETE FROM responses WHERE family=?", (family,))
        db.execute("INSERT OR REPLACE INTO families VALUES (?, ?, ?, ?)",
                   (family, generation, attempt + 1, terminal or attempt == FAMILY_ATTEMPTS))

    def restore_failure(self, record):
        family = record["family_id"]
        with self.connect() as db:
            generation = record.get("batch_generation", -1)
            state = db.execute("SELECT generation FROM families WHERE id=?", (family,)).fetchone()
            if state is None or state[0] <= generation:
                self.reject(db, family, generation, FAMILY_ATTEMPTS)
                db.execute("DELETE FROM rejected_attempts WHERE family=?", (family,))
                db.execute("INSERT INTO rejected_attempts VALUES (?, ?, 0, ?)",
                           (family, generation + 1, json.dumps(record.get("failure_reasons", {}))))

    def claim_target(self, family, target):
        digest = hashlib.sha256(target.encode()).hexdigest()
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO targets VALUES (?, ?)", (digest, family))
            owner, = db.execute("SELECT family FROM targets WHERE digest=?", (digest,)).fetchone()
        return owner == family

    def client(self, family, model, active, send, add_tokens, disconnected, *, stage=None, on_reply=None):
        identity = self.serving.get(model)

        def request_key(payload, request_stage):
            cache_key = [model, payload, "reply-metadata"]
            if identity:
                cache_key.extend((identity, request_stage, "vllm-two-model-v1", VLLM_CONTEXT, VLLM_THINKING_ALLOWANCE))
                if model == "muse":
                    cache_key.append(MUSE_HANDOFF_VERSION)
            return hashlib.sha256(json.dumps(cache_key, sort_keys=True).encode()).hexdigest()

        def save_rejection(db, key, request_stage, schema, reply, error):
            schema_hash = hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest()
            content = reply.raw_content if reply.raw_content is not None else reply.content
            db.execute("""
                INSERT OR IGNORE INTO rejected_replies
                    (family, request_key, model, stage, finish_reason, content, schema_hash, reason,
                     validation_error, reasoning_length, completion_tokens)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (family, key, model, request_stage, reply.finish_reason, content, schema_hash,
                  error_reason(error), error.message if isinstance(error, ValidationError) else None,
                  len(reply.reasoning) if reply.reasoning is not None else None, reply.completion_tokens or None))

        def record_rejection(messages, options, request_stage, reply, error):
            with self.connect() as db:
                save_rejection(db, request_key({"messages": messages, **options}, request_stage), request_stage,
                               options["response_format"]["schema"], reply, error)

        def complete(messages, **options):
            payload = {"messages": messages, **options}
            schema = options["response_format"]["schema"]

            def checked(reply):
                if identity:
                    try:
                        result = parse_teacher_json(reply, max_tokens=options["max_tokens"])
                    except (ValueError, TypeError) as error:
                        with self.connect() as db:
                            save_rejection(db, key, request_stage, schema, reply, error)
                    else:
                        errors = list(Draft202012Validator(schema).iter_errors(result))
                        if errors:
                            with self.connect() as db:
                                save_rejection(db, key, request_stage, schema, reply, errors[0])
                            for error in errors:
                                if error.validator == "uniqueItems":
                                    raise ValidationError("Array items must be unique", validator="uniqueItems",
                                                          path=error.absolute_path)
                return reply

            properties = schema_properties(options["response_format"]["schema"])
            stage_title = schema.get("title")
            explicit = stage_title if stage_title in {"q4_rewrite", "review"} else None
            request_stage = stage or explicit or next((stage for field, stage in (
                ("label_checks", "review"), ("disposition", "review"), ("verdict", "annotate"),
                ("situation", "plan"), ("edits", "edit"), ("before_block", "write"),
            ) if field in properties), "write" if "texts" in properties or "prefixItems" in properties.get("turns", {}) else "filler")
            key = request_key(payload, request_stage)
            with self.connect() as db:
                row = db.execute("SELECT content FROM responses WHERE family=? AND key=?",
                                 (family, key)).fetchone()
                if row is None:
                    if active != "resident" and model != active and (
                            not isinstance(active, frozenset) or model not in active):
                        priority = {"review": 2, "annotate": 1}.get(request_stage, 0)
                        raise NeedsModel(model, priority)
                    if disconnected.is_set():
                        raise ConnectionLost(model)
                    charged = db.execute("UPDATE usage SET requests=requests+1 WHERE requests<?",
                                         (self.budget,))
                    if not charged.rowcount:
                        raise RuntimeError("Teacher request budget exhausted")
                    clock_key = (model, request_stage)
                    started = monotonic()
                    active_count, boundary = self.stage_clock.get(clock_key, (0, started))
                    self.stage_clock[clock_key] = (active_count + 1, boundary)
            if row is not None:
                if row[0] is None:
                    raise HTTPError(url(model), 400, "Teacher rejected request", None, None)
                return checked(TeacherReply(**json.loads(row[0])))
            reply = None
            try:
                reply = send(model, payload)
            except HTTPError as error:
                if error.code != 400:
                    raise
                with self.connect() as db:
                    db.execute("INSERT INTO responses VALUES (?, ?, NULL)", (family, key))
                    if identity:
                        rejected = getattr(error, "teacher_reply", TeacherReply("", "http_400"))
                        save_rejection(db, key, request_stage, schema, rejected, error)
                raise
            except (OSError, HTTPException, ConnectionLost) as error:
                disconnected.set()
                raise ConnectionLost(model) from error
            finally:
                with self.connect() as db:
                    finished = monotonic()
                    active_count, boundary = self.stage_clock[clock_key]
                    if active_count == 1:
                        del self.stage_clock[clock_key]
                    else:
                        self.stage_clock[clock_key] = (active_count - 1, finished)
                    seconds = finished - started
                    db.execute("""
                        INSERT INTO stage_usage (model, stage, requests, seconds, prompt_tokens,
                                                 completion_tokens, wall_seconds)
                        VALUES (?, ?, 1, ?, ?, ?, ?)
                        ON CONFLICT(model, stage) DO UPDATE SET
                            requests=requests+1, seconds=seconds+excluded.seconds,
                            prompt_tokens=prompt_tokens+excluded.prompt_tokens,
                            completion_tokens=completion_tokens+excluded.completion_tokens,
                            wall_seconds=wall_seconds+excluded.wall_seconds
                    """, (model, request_stage, seconds, reply.prompt_tokens if reply else 0,
                          reply.completion_tokens if reply else 0, finished - boundary))
            saved = asdict(reply)
            saved.pop("reasoning")
            with self.connect() as db:
                db.execute("INSERT INTO responses VALUES (?, ?, ?)", (family, key, json.dumps(saved)))
            add_tokens(reply.completion_tokens)
            if on_reply:
                on_reply(request_stage, reply, options["max_tokens"])
            return checked(reply)
        complete.record_rejection = record_rejection
        return complete


def url(name):
    return f"http://127.0.0.1:{PORTS[name]}"


def request(name, alias, payload, *, timeout=1800):
    query = Request(url(name) + "/v1/chat/completions", headers={"Content-Type": "application/json"},
                    data=json.dumps({"model": alias, **payload}).encode())
    with urlopen(query, timeout=timeout) as response:
        result = json.load(response)
    return TeacherReply.from_response(result)


def alias(name, teacher):
    return f"{name}-{teacher['revision']}"


class Launcher:
    def __init__(self, run_dir, teachers, *, backend="llama", installed_llama=None):
        self.run_dir = run_dir
        self.teachers = teachers
        self.vllm = {}
        self.resident = False
        self.installed_llama = {}
        if backend == "vllm":
            self.vllm = VLLM_TEACHERS
            self.residency = INFERENCE["vllm"]
            residency_settings(self.vllm, self.residency)
            self.vllm_bin, self.vllm_env = install_vllm(run_dir, existing=True)
            return
        if installed_llama is not None:
            self.binary, self.installed_llama, self.env = installed_llama
            self.offload = False
            return
        self.binary = next((p for p in BACKEND.rglob("llama-server")
                            if p.is_file() and os.access(p, os.X_OK)), None)
        if self.binary is None:
            raise RuntimeError(f"No executable llama-server in {BACKEND}")
        cudart = next((p for p in BACKEND.rglob("libcudart.so.12") if p.is_file()), None)
        if cudart is None:
            raise RuntimeError(f"libcudart.so.12 is missing under {BACKEND}")
        libraries = [str(self.binary.parent), str(cudart.parent), str(BACKEND)]
        if inherited := os.environ.get("LD_LIBRARY_PATH"):
            libraries.append(inherited)
        self.env = {**os.environ, "LD_LIBRARY_PATH": ":".join(libraries)}
        devices = subprocess.run([str(self.binary), "--list-devices"], env=self.env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if devices.returncode or not re.search(r"^\s*CUDA[0-9]+:", devices.stdout, re.MULTILINE):
            raise RuntimeError(f"llama-server --list-devices failed to list a CUDA device:\n{devices.stdout}")
        memory = subprocess.check_output([
            "nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits",
        ], text=True).splitlines()
        self.offload = int(memory[0]) < 40 * 1024
        self.resident = not self.vllm and int(memory[0]) * 1024**2 >= 80 * 10**9

    def weights(self, name):
        if name in self.installed_llama:
            return self.installed_llama[name]
        teacher = self.teachers[name]
        hf_home = Path(os.environ.get("HF_HOME", Path(
            os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "huggingface"))
        cache = Path(os.environ.get("HF_HUB_CACHE", os.environ.get("HUGGINGFACE_HUB_CACHE",
                                                                   hf_home / "hub")))
        weights = cache / ("models--" + teacher["repo"].replace("/", "--")) / "snapshots" / teacher["revision"]
        if any(not (weights / file).is_file() for file in teacher["files"]):
            # A fresh or replaced Colab machine starts without weights.
            from huggingface_hub import snapshot_download

            snapshot_download(teacher["repo"], revision=teacher["revision"], allow_patterns=teacher["files"])
        return weights / teacher["files"][0]

    @contextmanager
    def start_resident(self, store):
        models = {name: self.weights(name) for name in self.teachers}
        servers = {name: Server(name, PORTS[name], self.binary, weights, self.env, self.run_dir)
                   for name, weights in models.items()}
        for slots in (4, 2, 1):
            with ExitStack() as backend:
                for name, server in servers.items():
                    backend.callback(server.close)
                    with store.measure_load():
                        server.launch(slots)
                        healthy = server.await_health(monotonic() + 300)
                    if not healthy:
                        print(f"{name} failed to load with {slots} slots", flush=True)
                        break
                else:
                    free = int(smi("--query-gpu=memory.free"))
                    print(f"Resident models with {slots} slots each, {free} MiB free", flush=True)
                    if free >= 1024:
                        gates = {name: BoundedSemaphore(slots) for name in servers}

                        def send(name, payload):
                            with gates[name]:
                                return request(name, alias(name, self.teachers[name]), payload)

                        yield slots, send
                        return
        raise StartFailed("Could not keep all four models resident with 1 GiB free")

    @contextmanager
    def start(self, name, slots):
        if self.vllm:
            if name not in self.vllm:
                raise ValueError(f"Unknown vLLM teacher: {name}")
            config = self.vllm[name]
            with cached_vllm_weights(self.vllm_bin, self.vllm_env, name, config) as weights:
                model_alias = alias(name, config)
                with serve_vllm(self.vllm_bin / "vllm", weights, name, model_alias,
                                PORTS[name], config, self.vllm_env, self.run_dir) as process:
                    def send(model, payload):
                        if process.poll() is not None:
                            raise ConnectionLost(model)
                        try:
                            return vllm_complete(model, payload,
                                                 lambda body: request(model, model_alias, body),
                                                 config=config)
                        except HTTPError as error:
                            if process.poll() is not None or (error.code >= 500 and not vllm_healthy(url(model))):
                                raise ConnectionLost(model) from error
                            raise
                    yield send
            return
        weights = self.weights(name)
        log_path = self.run_dir / f"{name}.server.log"
        with log_path.open("a") as log:
            server = subprocess.Popen([
                str(self.binary), "-m", str(weights),
                "--alias", alias(name, self.teachers[name]), "--jinja", "--reasoning", "off",
                "-ngl", "auto" if name in {"qwen4", "muse"} and self.offload else "all",
                "-np", str(slots), "-c", str(slots * CONTEXT_PER_SLOT),
                "--host", "127.0.0.1", "--port", str(PORTS[name]), *draft_args(name),
            ], stdout=log, stderr=subprocess.STDOUT, env=self.env)
            try:
                deadline = monotonic() + 900
                while monotonic() < deadline and server.poll() is None:
                    try:
                        with urlopen(url(name) + "/health", timeout=2) as response:
                            if response.status == 200:
                                break
                    except (URLError, TimeoutError, OSError):
                        sleep(2)
                else:
                    raise StartFailed(f"{name} failed to start with {slots} slot(s). See {log_path}")
                yield lambda model, payload: request(model, alias(model, self.teachers[model]), payload)
            finally:
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        server.wait()


@contextmanager
def load(start, model, slots, store):
    with ExitStack() as stack:
        while True:
            try:
                with store.measure_load():
                    send = stack.enter_context(start(model, slots))
                break
            except StartFailed:
                if slots == 1:
                    raise
                slots //= 2
        yield slots, send


def residency_settings(models, config):
    groups = config["residency_groups"]
    if len(groups) != 1 or Counter(groups[0]) != Counter(dict.fromkeys(models, 1)):
        raise ValueError("One vLLM residency group must contain every teacher exactly once")
    capacity = {}
    for name in groups[0]:
        share = models[name]["gpu_memory_utilization"]
        slots = models[name]["max_num_seqs"]
        if type(share) not in (int, float) or not 0 < share <= .92 or type(slots) is not int or slots < 1:
            raise ValueError(f"Invalid vLLM GPU share or sequence limit for {name}")
        capacity[name] = slots
    if sum(models[name]["gpu_memory_utilization"] for name in capacity) > .92:
        raise ValueError(f"vLLM GPU shares exceed 0.92 in {'+'.join(capacity)}")
    return capacity


def preflight_identity(models, residency):
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    payload = [boot, VLLM_VERSION, VLLM_WHEEL_INDEX, models, residency, VLLM_ROLES, VLLM_CONTEXT,
               VLLM_THINKING_ALLOWANCE, MUSE_HANDOFF_VERSION]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def require_preflight(run_dir, models, residency):
    try:
        report = json.loads((run_dir / "preflight.json").read_text())
        if report.get("status") == "PASS" and report.get("identity") == preflight_identity(models, residency):
            return
    except (OSError, ValueError, AttributeError):
        pass
    raise RuntimeError(f"vLLM preflight missing, failed, or stale for {run_dir}. "
                       f"Run l4/preflight.py --run-dir {run_dir} on this G4 first.")


def drain_resident(waiting, pending, start, store, advance, capacity, deadline, progress):
    with ExitStack() as visit:
        servers, processes, disconnected = {}, {}, {}
        restarts = Counter()
        gates = {name: BoundedSemaphore(slots) for name, slots in capacity.items()}

        def open_server(name):
            stack = visit.enter_context(ExitStack())
            while True:
                try:
                    with store.measure_load():
                        servers[name] = stack.enter_context(start(name, capacity[name]))
                    disconnected[name] = Event()
                    processes[name] = stack
                    return
                except VllmStartFailed:
                    if restarts[name]:
                        raise
                    restarts[name] += 1

        def restart(name):
            if restarts[name]:
                raise RuntimeError(f"{name} connection lost after one server restart")
            restarts[name] += 1
            processes[name].close()
            open_server(name)

        def send(name, payload):
            with gates[name]:
                if disconnected[name].is_set():
                    raise ConnectionLost(name)
                return servers[name](name, payload)

        for name in capacity:
            progress(tuple(capacity), 0)
            open_server(name)
        active = frozenset(servers)
        progress(tuple(servers), sum(capacity.values()))
        while monotonic() < deadline:
            queues = {name: [] for name in capacity}
            for family, (name, priority) in waiting.items():
                if name in capacity:
                    queues[name].append((family, priority))
            ready = [family for name, queue in queues.items()
                     for family, _ in sorted(queue, key=lambda item: (
                         -item[1], pending[item[0]][0].get("anchor_turns", 0)))[:capacity[name]]]
            if not ready:
                break
            dead = set()
            with ThreadPoolExecutor(max_workers=len(ready)) as pool:
                futures = {pool.submit(advance, family, send, disconnected, active): family
                           for family in ready if monotonic() < deadline}
                try:
                    for future in as_completed(futures):
                        family = futures[future]
                        try:
                            need = future.result()
                        except ConnectionLost as error:
                            dead.add(error.args[0])
                            need = advance(family, None, Event(), "none")
                        if need is None:
                            del waiting[family]
                        else:
                            waiting[family] = need
                except BaseException:
                    for event in disconnected.values():
                        event.set()
                    for future in futures:
                        future.cancel()
                    raise
            for name in dead:
                restart(name)


def replacement_mechanism(slot, mechanism):
    key = mechanism["id"]
    if key in SEXTING:
        pool, group = SEXTING, "set"
    elif key in CONSENT_NEGATIVE_MECHANISMS:
        pool, group = CONSENT_NEGATIVE_MECHANISMS, "kind"
    elif key in HARD_NEGATIVES:
        pool, group = HARD_NEGATIVES, "gap"
    elif key in MECHANISMS:
        pool = MECHANISMS
        group = "rule" if ALL_KINDS[slot.get("story_kind", "plain")].get("rule") else None
    else:
        return None

    held = set()
    if slot.get("split") != "test":
        if pool is MECHANISMS:
            held, _ = held_out_inputs(legacy_seed(slot))
        elif pool is HARD_NEGATIVES:
            held = held_out_hard_negatives(legacy_seed(slot))
    options = [item for other, item in pool.items()
               if other != key and other not in held and (group is None or item[group] == mechanism[group])
               and (not slot.get("by_situation") or situation_split(other, legacy_seed(slot)) == slot["split"])
               and (item["topic"] == "S07") == (mechanism["topic"] == "S07")
               and bool(keyed_messages(other)) == bool(keyed_messages(key))]
    if options:
        same_rule = [item for item in options if item["rule"] == mechanism["rule"]]
        options = same_rule or options
        same_topic = [item for item in options if item["topic"] == mechanism["topic"]]
        return Random(f"{slot['family_id']}:refill").choice(same_topic or options)


def refill_slot(slot, remaining, *, different=False, replacement_id=None):
    """Give a failed quota slot a fresh family in the same group."""
    depth = slot.get("refill_depth", 0)
    mechanism = mechanism_for(slot)
    if depth >= remaining or not mechanism.get("rule"):
        return None
    if replacement_id is not None:
        mechanism = next(pool[replacement_id] for pool in
                         (SEXTING, CONSENT_NEGATIVE_MECHANISMS, HARD_NEGATIVES, MECHANISMS)
                         if replacement_id in pool)
    elif different:
        mechanism = replacement_mechanism(slot, mechanism)
        if mechanism is None:
            return None
    family = f"{slot['family_id']}-refill"
    refill = dict(slot, family_id=family, policy_seed=family, refill_depth=depth + 1,
                  mechanism_id=mechanism["id"], topic=mechanism["topic"])
    if "gap" in slot and "gap" in mechanism:
        refill["gap"] = mechanism["gap"]
    keyed_id = refill["mechanism_id"] if different or replacement_id is not None else slot.get("mechanism_id")
    if item := keyed_messages(keyed_id):
        for field, column in (("harmless", "wording_index"), ("target", "target_index")):
            refill[column] = keyed_wording(item, slot.get("split"), family, field=field)
    return refill


def run(schedule, run_dir, budget, teachers, start, limit=None, **options):
    if models := options.get("vllm"):
        require_preflight(run_dir, models, options.get("residency") or INFERENCE["vllm"])
    return _run(schedule, run_dir, budget, teachers, start, limit, **options)


def _run(schedule, run_dir, budget, teachers, start, limit=None, *, style_pool=None, resident=None,
        real_sample=None, turn_slots=None, refills=0, vllm=None, reviewers=None, assigned=None,
        on_record=None, on_reply=None, deadline=float("inf"), notebook_seed=None, known_targets=None,
        residency=None, prefix_targets=1, assessment_version=3):
    vllm = vllm or {}
    if vllm:
        resident = None
    capacity = residency_settings(vllm, residency or INFERENCE["vllm"]) if vllm else None
    serving = {name: (config["repo"], config["revision"]) for name, config in vllm.items()}
    identities = {**teachers, **vllm}
    if turn_slots is not None:
        if type(turn_slots) is not int or turn_slots < 1:
            raise ValueError("Turn slots must be a positive integer")
        resident = None
    run_dir.mkdir(parents=True, exist_ok=True)
    output = run_dir / "families.jsonl"
    store = Store(run_dir, budget, serving)

    def restore(record):
        claimed = record.get("authored_target") or store.claim_target(record["family_id"], record["plan"]["target_text"])
        if claimed and on_record:
            on_record(record)

    with checkpoint_lock(run_dir):
        if known_targets:
            with store.connect() as db:
                db.executemany("INSERT OR REPLACE INTO targets VALUES (?, ?)", (
                    (hashlib.sha256(text.encode()).hexdigest(), family) for text, family in known_targets.items()
                ))
        completed = resume_output(
            output, on_retry=store.restore_failure,
            on_complete=restore,
        )
        history = {}
        accepted = dropped_disputed = 0
        for row in load_jsonl(output):
            if row.get("refill_id"):
                history[row["family_id"]] = row.get("refill_mechanism_id")
            accepted += safe_family(row)
            dropped_disputed += bool(row.get("dropped_disputed"))
        pending = {}
        entries = assigned if assigned is not None else assignments(
            islice(schedule, limit), set(), reviewers, vllm=bool(vllm))
        for slot, roles in entries:
            if vllm and tuple(roles) != VLLM_ROLES:
                raise ValueError(f"Invalid vLLM role assignment for {slot['family_id']}: {roles}")
            while slot["family_id"] in history:
                slot = refill_slot(slot, slot.get("refill_depth", 0) + 1,
                                   replacement_id=history[slot["family_id"]])
            if slot["family_id"] not in completed:
                pending[slot["family_id"]] = slot, roles
        with store.connect() as db:
            for family in completed:
                db.execute("DELETE FROM rejected_attempts WHERE family=?", (family,))
                db.execute("DELETE FROM responses WHERE family=?", (family,))
                db.execute("DELETE FROM families WHERE id=?", (family,))
            for family in pending:
                db.execute("INSERT OR IGNORE INTO families VALUES (?, 0, 1, 0)", (family,))
                db.execute("""UPDATE families SET generation=generation+1, attempt=1, failed=0
                              WHERE id=? AND failed=1""", (family,))

    counts = Counter(done=accepted, waiting=len(pending), failed=len(completed) - accepted,
                     dropped_disputed=dropped_disputed)
    elapsed = Counter()
    progress_lock = Lock()
    model, slots = "none", 0
    started, tokens = monotonic(), 0

    def progress():
        with progress_lock, store.connect() as db:
            requests, = db.execute("SELECT requests FROM usage").fetchone()
            print(f"model={model} slots={slots} done={counts['done']} waiting={counts['waiting']} "
                  f"failed={counts['failed']} dropped_disputed={counts['dropped_disputed']} requests={requests} "
                  f"completion_tokens/s={tokens / max(monotonic() - started, .001):.2f}", flush=True)

    def add_tokens(amount):
        nonlocal tokens
        with progress_lock:
            tokens += amount

    def advance(family, send, disconnected, active):
        slot, names = pending[family]
        family = slot["family_id"]
        clients = [store.client(family, name, active, send, add_tokens,
                                disconnected.get(name) if isinstance(disconnected, dict) else disconnected, on_reply=on_reply) for name in names]
        with store.connect() as db:
            generation, attempt = db.execute(
                "SELECT generation, attempt FROM families WHERE id=?", (family,),
            ).fetchone()
            previous_reasons = Counter()
            diagnostics = {}
            stage_attempts = dict.fromkeys(("plan", "write", "edit", "filler", "annotate", "review"), 1)

            def restart_stages(after_attempt, stage):
                stages = tuple(stage_attempts)
                for name in stages[stages.index(stage):]:
                    stage_attempts[name] = after_attempt + 1

            for rejected, saved in db.execute(
                """SELECT attempt, reasons FROM rejected_attempts
                   WHERE family=? AND generation=? ORDER BY attempt""", (family, generation),
            ):
                entry = json.loads(saved)
                if isinstance(entry, list):
                    stage, saved_reasons, *saved_details = entry
                    if saved_details:
                        diagnostics.update(saved_details[0])
                    restart_stages(rejected, stage)
                else:
                    saved_reasons = entry
                    if rejected:
                        restart_stages(rejected, "plan")
                previous_reasons.update(saved_reasons)
        began = monotonic()
        while True:
            attempts = {}
            reasons = Counter()
            seed_prefix = generation if notebook_seed is None else (
                notebook_seed if generation == 0 else f"{notebook_seed}:{generation}")
            offset = int(notebook_seed is not None)
            try:
                record = run_family(
                    slot, *clients, attempts=attempts, family_seed=f"{seed_prefix}:{attempt - offset}",
                    models=tuple(alias(name, identities[name]) if name in vllm or notebook_seed is not None else name for name in names), failure_reasons=reasons, style_pool=style_pool, claim_target=partial(store.claim_target, family),
                    stage_seeds={stage: f"{seed_prefix}:{number - offset}"
                                 for stage, number in {**stage_attempts, "q4_rewrite": stage_attempts["edit"]}.items()},
                    plan_feedback=flip_feedback(previous_reasons), diagnostics=diagnostics,
                    prefix_targets=prefix_targets, assessment_version=assessment_version,
                )
            except NeedsModel as waiting:
                elapsed[family] += monotonic() - began
                return waiting.args
            except GENERATION_ERRORS as error:
                if isinstance(error, HTTPError) and error.code != 400:
                    raise
                did_not_flip = isinstance(error, DidNotFlip)
                if (attempt < FAMILY_ATTEMPTS and not terminal_flip(error, attempt) and not isinstance(error, RejectedReview)):
                    stage = getattr(error, "pilot_stage", None)
                    if did_not_flip:
                        restart = "plan"
                    elif notebook_seed is None:
                        restart = stage if stage in {"annotate", "review"} else "plan"
                    elif isinstance(error, RelabelContrastError) or (stage == "plan" and flip_feedback(reasons)):
                        restart = "plan"
                    else:
                        restart = None
                else:
                    restart = None
                if restart:
                    with store.connect() as db:
                        db.execute("INSERT OR REPLACE INTO rejected_attempts VALUES (?, ?, ?, ?)",
                                   (family, generation, attempt, json.dumps([restart, reasons, diagnostics])))
                        store.reject(db, family, generation, attempt, keep_responses=restart != "plan")
                    restart_stages(attempt, restart)
                    previous_reasons.update(reasons)
                    attempt += 1
                    continue
                record = {"family_id": family, "length": slot.get("length"), "attempts": attempts,
                          "failure": type(error).__name__, "failure_reason": failure_reason(error),
                          "batch_generation": generation, "diagnostics": diagnostics}
            assert "failure" in record or safe_family(record)
            break

        previous_reasons.update(reasons)
        mechanism = mechanism_for(slot)
        record.update(mechanism_id=mechanism["id"], gap=mechanism.get("gap"),
                      story_kind=slot.get("story_kind", "plain"), failure_reasons=dict(previous_reasons), family_attempts=attempt, elapsed_seconds=round(elapsed[family] + monotonic() - began, 3),
                      teachers=dict(zip(ROLES, (alias(name, identities[name]) for name in names))))
        record["rule"] = mechanism.get("rule")
        if diagnostics.get("disputes"):
            record["diagnostics"] = {**record.get("diagnostics", {}), "disputes": diagnostics["disputes"]}
        failed = "failure" in record
        if failed and diagnostics.get("review_disagreement"):
            record["dropped_disputed"] = True
        did_not_flip = record.get("failure") == DidNotFlip.__name__
        refill = refill_slot(slot, refills, different=did_not_flip) if failed else None
        if failed and (refill or slot.get("refill_depth")):
            record["refill_terminal"] = True
        if refill:
            record["refill_id"] = refill["family_id"]
            if did_not_flip:
                record["refill_mechanism_id"] = refill["mechanism_id"]
        with checkpoint_lock(run_dir):
            save_disputes(output, record)
            if failed:
                with store.connect() as db:
                    store.reject(db, family, generation, attempt, terminal=did_not_flip)
            with output.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            if on_record:
                on_record(record)
            with store.connect() as db:
                db.execute("DELETE FROM rejected_attempts WHERE family=?", (family,))
                if not failed:
                    db.execute("DELETE FROM responses WHERE family=?", (family,))
                    db.execute("DELETE FROM families WHERE id=?", (family,))
        with progress_lock:
            counts["failed" if failed else "done"] += 1
            counts["dropped_disputed"] += bool(record.get("dropped_disputed"))
            counts["waiting"] -= 1
        return refill

    def advance_slot(family, send, disconnected, active=None):
        while isinstance(result := advance(family, send, disconnected, model if active is None else active), dict):
            replacement = result["family_id"]
            with store.connect() as db:
                db.execute("INSERT OR IGNORE INTO families VALUES (?, 0, 1, 0)", (replacement,))
            with progress_lock:
                pending[family] = result, pending[family][1]
                counts["waiting"] += 1
        return result

    def advance_before_deadline(family, send, disconnected):
        if monotonic() >= deadline:
            return waiting[family]
        return advance_slot(family, send, disconnected)

    stop = Event()

    def heartbeat():
        while not stop.wait(60):
            progress()

    printer = Thread(target=heartbeat, daemon=True)
    printer.start()
    try:
        # Replay checkpoints without loading a model to find the next uncached stage.
        waiting = {family: advance_slot(family, None, Event()) for family in pending}
        waiting = {family: need for family, need in waiting.items() if need}
        if resident and (waiting or real_sample is not None):
            model = "resident"
            for restart in range(2):
                disconnected = Event()
                with resident(store) as (slots, send):
                    progress()
                    with ThreadPoolExecutor(max_workers=slots * len(teachers)) as pool:
                        futures = {pool.submit(advance_slot, family, send, disconnected): family for family in waiting}
                        for future in as_completed(futures):
                            try:
                                future.result()
                            except ConnectionLost:
                                continue
                            del waiting[futures[future]]
                    if not waiting and real_sample is not None:
                        try:
                            run_real_sample(run_dir, real_sample, budget, teachers, start,
                                            style_pool=style_pool, resident_send=send)
                        except ConnectionLost:
                            if not restart:
                                continue
                            raise
                if not waiting:
                    break
            if waiting:
                raise RuntimeError("Resident connection lost after one server restart")
        if capacity and (waiting or real_sample is not None) and monotonic() < deadline:
            def group_progress(names, capacity):
                nonlocal model, slots
                model, slots = "+".join(names), capacity
                progress()

            sample = object()

            def advance_group(family, send, disconnected, active):
                if family is not sample:
                    return advance_slot(family, send, disconnected, active)
                try:
                    run_real_sample(run_dir, real_sample, budget, identities, start, style_pool=style_pool,
                                    resident_send=send, active_group=active, disconnected=disconnected,
                                    vllm=True, serving=serving)
                except NeedsModel as need:
                    return need.args
                return None

            if real_sample is not None and not (run_dir / "real_reviewed.jsonl").is_file():
                pending[sample] = {}, VLLM_ROLES
                waiting[sample] = VLLM_ROLES[0], 0

            drain_resident(waiting, pending, start, store, advance_group, capacity, deadline, group_progress)
        while not vllm and waiting and monotonic() < deadline:
            # Loading a model takes about two minutes, so load the one with the most families waiting for it.
            # Between equals, prefer the model that brings a family closest to the end.
            queued = Counter(name for name, _ in waiting.values())
            model = max(waiting.values(), key=lambda need: (queued[need[0]], need[1]))[0]
            ready = sorted(
                (family for family, (name, _) in waiting.items() if name == model),
                key=lambda family: (-waiting[family][1], pending[family][0].get("anchor_turns", 0)),
            )
            slots = 0
            progress()
            target_slots = turn_slots or SLOTS[model]
            for restart in range(2):
                disconnected = Event()
                try:
                    with load(start, model, target_slots, store) as (slots, send):
                        progress()
                        retry = []
                        with ThreadPoolExecutor(max_workers=slots) as pool:
                            futures = {pool.submit(advance_before_deadline, family, send, disconnected): family for family in ready}
                            try:
                                for future in as_completed(futures):
                                    family = futures[future]
                                    try:
                                        need = future.result()
                                        if need is None:
                                            del waiting[family]
                                        else:
                                            waiting[family] = need
                                    except ConnectionLost:
                                        retry.append(family)
                            except BaseException:
                                disconnected.set()
                                for future in futures:
                                    future.cancel()
                                raise
                except VllmStartFailed:
                    if restart:
                        raise
                    retry = ready
                    slots = target_slots
                if not retry:
                    break
                if restart:
                    raise RuntimeError(f"{model} connection lost after one server restart")
                ready, target_slots = retry, slots
        if not vllm and not resident and real_sample is not None:
            run_real_sample(run_dir, real_sample, budget, teachers, start, style_pool=style_pool)
    finally:
        stop.set()
        printer.join()
        progress()
        store.summary()


def run_real_sample(run_dir, count, budget, teachers, start, *, style_pool=None, resident_send=None,
                    vllm=False, serving=None, active_group=None, disconnected=None):
    output = run_dir / "real_reviewed.jsonl"
    checkpoint = run_dir / "real_sample.sqlite"
    imported_input = run_dir / "real_input.jsonl"
    store = Store(run_dir, budget, serving)
    if output.is_file():
        return
    if not imported_input.is_file():
        source_dir = run_dir / "real_import"
        import_sources(SOURCES, checkpoint, source_dir, seed=314, per_source=count)
        write_jsonl(imported_input, (case for split in ("train", "test")
                                     for case in load_jsonl(source_dir / f"{split}.jsonl")))
    cases = list(load_jsonl(imported_input))
    if len(cases) != count * len(SOURCES):
        raise ValueError("Real sample size differs from the imported checkpoint")
    active, send = None, None
    disconnected = disconnected if disconnected is not None else Event()
    with ExitStack() as backend:
        def client(model, stage, prompt, schema):
            nonlocal active, send
            options = teacher_options(alias(model, teachers[model]), stage)
            check_context(prompt, options["max_tokens"])
            options["response_format"] = {"type": "json_schema", "schema": schema}
            if active_group is not None or resident_send is not None:
                return store.client("real-sample", model, active_group if active_group is not None else "resident",
                                    resident_send, lambda _: None, disconnected.get(model) if isinstance(disconnected, dict)
                                    else disconnected, stage=stage)(prompt, **options)
            for attempt in range(2):
                complete = store.client("real-sample", model, active, send, lambda _: None,
                                        disconnected, stage=stage)
                try:
                    return complete(prompt, **options)
                except NeedsModel:
                    backend.close()
                    try:
                        _, send = backend.enter_context(load(
                            start, model, SLOTS[model], store))
                    except VllmStartFailed:
                        if attempt:
                            raise
                        continue
                    active = model
                    complete = store.client("real-sample", model, active, send, lambda _: None,
                                            disconnected, stage=stage)
                    try:
                        return complete(prompt, **options)
                    except ConnectionLost:
                        pass
                except ConnectionLost:
                    pass
                backend.close()
                disconnected.clear()
                active, send = None, None
            raise RuntimeError(f"{model} connection lost during the real sample")

        if vllm:
            writer, labeler, reviewer = VLLM_ROLES
            writers = (writer,)
        else:
            labeler, reviewer, writers = "qwen4", "muse", ("serenity", "inkling")
        reviewed = annotate_imported(cases, partial(client, labeler, "annotate"), partial(client, reviewer, "review"),
                                     writers=[partial(client, model, "wrap") for model in writers],
                                     style_pool=style_pool, require_pairs=False)
        temporary = output.with_suffix(".tmp")
        try:
            write_jsonl(temporary, ({**case, "annotator_model": alias(labeler, teachers[labeler])}
                                    for case in reviewed))
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)
    print(f"Reviewed {len(cases)} imported chats ({count} per source)", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--schedule", type=Path)
    mode.add_argument("--relabel-evidence", type=Path, metavar="FAMILIES")
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--request-budget", type=int, required=True)
    parser.add_argument("--real-sample", type=int)
    parser.add_argument("--prefix-targets", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--turn-slots", type=int, default=INFERENCE["turn_slots"])
    parser.add_argument("--backend", choices=("llama", "vllm"), default=os.getenv("BACKEND", "llama"))
    parser.add_argument("--reviewers", type=Path, help="JSON mapping from family IDs to reviewer models")
    args = parser.parse_args()
    if args.backend not in ("llama", "vllm"):
        parser.error("BACKEND must be llama or vllm")
    if args.relabel_evidence and (args.backend != "vllm" or any(
            value is not None for value in (args.limit, args.real_sample, args.reviewers))):
        parser.error("--relabel-evidence requires vLLM and takes a complete archived families file")
    if args.relabel_evidence and args.relabel_evidence.resolve().is_relative_to(args.run_dir.resolve()):
        parser.error("--run-dir must be separate from the read-only input run")
    reviewers = json.loads(args.reviewers.read_text()) if args.reviewers else None
    if reviewers is not None and not isinstance(reviewers, dict):
        parser.error("--reviewers must contain a JSON object")
    if args.request_budget < 1 or any(value is not None and value < 1 for value in (args.limit, args.real_sample)):
        parser.error("Request budget and limit must be positive")
    teachers = json.loads((Path(__file__).resolve().parents[1] / "configs/teachers.json").read_text())
    if args.backend == "vllm":
        try:
            require_preflight(args.run_dir, VLLM_TEACHERS, INFERENCE["vllm"])
        except RuntimeError as error:
            parser.error(str(error))
    launcher = Launcher(args.run_dir, teachers, backend=args.backend)
    if args.relabel_evidence:
        from evidence_relabel import run as relabel_evidence

        output = args.run_dir / "evidence_relabel"
        relabel_evidence(args.relabel_evidence, output, args.request_budget, launcher)
        return
    style_pool = load_style_pool(args.run_dir)
    with args.schedule.open(encoding="utf-8") as schedule:
        run(schedule, args.run_dir, args.request_budget, teachers, launcher.start, args.limit,
            style_pool=style_pool, resident=launcher.start_resident if launcher.resident else None,
            real_sample=args.real_sample, turn_slots=args.turn_slots, vllm=launcher.vllm, reviewers=reviewers,
            refills=INFERENCE["did_not_flip"]["refills_per_slot"], residency=getattr(launcher, "residency", None),
            prefix_targets=args.prefix_targets)


if __name__ == "__main__":
    main()
