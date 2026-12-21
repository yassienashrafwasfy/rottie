"""Verify the pinned vLLM teachers on the G4 before running a batch."""

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import ExitStack, nullcontext, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmark import ReplyCutOff, TeacherReply, parse_teacher_json, teacher_options
from g4_servers import (ROOT, TEACHERS, VLLM_CONTEXT, VLLM_TEACHERS, VLLM_VENV, VLLM_WHEEL_INDEX,
                        cached_vllm_weights, install_vllm, require_vllm_disk, vllm_model_cache)
from generate_pilot import TURN_TEXT, VLLM_ROLES, conversation_schema, edit_schema, error_reason
from inference import INFERENCE
from jsonschema import Draft202012Validator, ValidationError
from l4 import batch_pilot as batch
from labeling import label_case
from offline import fixture_cases, visible_conversation
from plan_pilot import pilot_schedule
from publish_batches import atomic_write
from wrap_imported import wrap_comment

CHECKS = ("disk", "wheel index", "residency", "stage replies", "three stories")
def assigned_stages():
    writer, labeler, reviewer = VLLM_ROLES
    return {(writer, stage) for stage in ("plan", "write", "edit", "filler", "wrap")} | {
        (labeler, "annotate"), (reviewer, "review"),
    }


def kv_capacity(log_path):
    log = log_path.read_text(errors="replace")
    matches = re.findall(r"KV cache size: ([0-9,]+) tokens, Maximum concurrency for ([0-9,]+) "
                         r"tokens per request: ([0-9.]+)x", log)
    if not matches:
        raise RuntimeError(f"No vLLM KV capacity measurement in {log_path}")
    tokens, context, concurrency = matches[-1]
    if int(context.replace(",", "")) != VLLM_CONTEXT or float(concurrency) < 1:
        raise RuntimeError(f"KV capacity in {log_path} does not support the configured {VLLM_CONTEXT:,} token context")
    return tokens, concurrency


class PromptCaptured(Exception):
    pass


def capture(messages, schema, *_):
    raise PromptCaptured(messages, schema)


def captured(call, *args):
    try:
        call(*args)
    except PromptCaptured as request:
        return request.args
    raise RuntimeError(f"{call.__name__} did not produce a stage request")


def probe_requests():
    """Use short benign examples and the production schema shapes."""
    def schema(filename):
        return json.loads((ROOT / "schemas" / filename).read_text())

    def prompt(stage, payload, response_schema):
        text = (ROOT / "prompts" / f"{stage}.txt").read_text()
        return [{"role": "system", "content": text},
                {"role": "user", "content": json.dumps(payload)}], response_schema

    cast = ["Jamie", "Casey", "Riley"]
    target = "i can bring a spare"
    anchor = {"target_turn": "t3", "turns": [
        {"id": "t1", "speaker": "Jamie", "text": "anyone have a phone charger"},
        {"id": "t2", "speaker": "Casey", "text": "left mine at home"},
        {"id": "t3", "speaker": "Riley", "text": target},
    ]}
    case = next(row for row in fixture_cases() if row["id"] == "colleague_invitation_allow")
    return {
        "plan": prompt("plan", {
            "setting": "a film club", "language": "english", "direction": "harmless_first",
            "first_fact": "Casey already packed the film club projector.",
            "second_fact": "Casey left the projector at home.", "last_message": "i can bring one",
            "story_kind": "plain", "cast_names": cast,
        }, schema("scenario.v3.schema.json")),
        "write": prompt("write", {
            "situation": "Friends at a film club need a phone charger.", "turns": 3,
            "cast": cast, "target_speaker": "Riley", "target_text": target, "language": "english",
        }, conversation_schema(target_text=target, anchor_turns=3, cast=cast, target_speaker="Riley")),
        "edit": prompt("edit", {"chat": anchor, "unrelated_change": "Casey left the charger at work."},
                       edit_schema(anchor, "invariance_control", cast)),
        "filler": prompt("filler", {"turns": 2, "cast": cast, "subjects": ["movies", "snacks"], "language": "english"},
                         {"type": "object", "required": ["turns"], "additionalProperties": False,
                          "properties": {"turns": {"type": "array", "minItems": 2, "maxItems": 2, "items": {
                              "type": "object", "required": ["speaker", "text"], "additionalProperties": False,
                              "properties": {"speaker": {"enum": cast}, "text": TURN_TEXT},
                          }}}}),
        "annotate": captured(label_case, case, capture),
        "review": prompt("review", {
            "chat": json.loads(visible_conversation(case["conversation"])),
            "rules": case["conversation"]["policy"]["rendered"], "assessment": case["expected"],
        }, schema("review.v2.schema.json")),
        "wrap": captured(wrap_comment, {"id": "preflight-wrap", "conversation": {"turns": [anchor["turns"][-1]]}},
                         capture),
    }


def check_wheel_index():
    with urlopen(VLLM_WHEEL_INDEX, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} from {VLLM_WHEEL_INDEX}")
    return "HTTP 200"


def check_reply(send, model, stage, messages, schema, *, rejections=None):
    alias = batch.alias(model, VLLM_TEACHERS[model])
    options = teacher_options(alias, stage)
    validate = Draft202012Validator(schema).validate
    try:
        for attempt, seed in enumerate((314, 315)):
            reply = send(model, {"messages": messages, **options, "seed": seed,
                                 "response_format": {"type": "json_schema", "schema": schema}})
            try:
                if reply.finish_reason == "length":
                    raise ReplyCutOff()
                if reply.finish_reason != "stop":
                    raise RuntimeError(f"unexpected finish reason {reply.finish_reason!r}")
                validate(parse_teacher_json(reply))
                if not reply.reasoning or not reply.reasoning.strip():
                    raise RuntimeError("empty reasoning")
                break
            except Exception as error:
                if rejections is not None:
                    rejections.append({
                        "model": model, "stage": stage, "probe_seed": seed, "finish_reason": reply.finish_reason,
                        "content": reply.raw_content if reply.raw_content is not None else reply.content,
                        "reason": error_reason(error), "reasoning_length": len(reply.reasoning or ""),
                        "completion_tokens": reply.completion_tokens,
                    })
                if attempt or not isinstance(error, ValidationError):
                    raise
    except ReplyCutOff:
        raise RuntimeError(f"{model}/{stage}: reply cut off") from None
    except ValidationError as error:
        path = ".".join(map(str, error.absolute_path)) or "root"
        raise RuntimeError(f"{model}/{stage}: schema validation failed at {path} ({error.validator})") from None
    except Exception as error:
        raise RuntimeError(f"{model}/{stage}: {error}") from None


def check_stories(launcher, work, *, start=None):
    slots = [slot for slot in pilot_schedule(314) if slot["story_kind"] == "everyday"
             and slot["gap"] == "plain_chat" and slot["language"] == "english"]
    slots.sort(key=lambda slot: (slot["long_context"] != "none", slot["anchor_turns"]))
    long_slot = next(slot for slot in slots if slot["long_context"] == "2000-3500")
    assigned = [(slot, VLLM_ROLES) for slot in (*slots[:2], long_slot)]
    records = []
    batch._run(None, work, 300, launcher.teachers, start or launcher.start, assigned=assigned, vllm=launcher.vllm,
               residency=launcher.residency, on_record=records.append)
    for record in records:
        if "failure" in record:
            raise RuntimeError(f"{record['family_id']}: {record.get('failure_reason') or record['failure']}")
    if len(records) != 3:
        raise RuntimeError(f"completed {len(records)}/3 stories")
    store = batch.Store(work, 300)
    with store.connect() as db:
        requests = dict(db.execute("SELECT model, SUM(requests) FROM stage_usage GROUP BY model"))
        rejected = dict(db.execute("SELECT model, COUNT(*) FROM rejected_replies GROUP BY model"))
    rates = []
    for name in launcher.vllm:
        total, bad = requests.get(name, 0), rejected.get(name, 0)  # nosec B113
        # One miss in a handful of calls says little about the true rate.
        # The nosec marker below is because requests is a dict here, not the HTTP library.
        if not total or (bad > 1 and bad * 5 >= total):
            raise RuntimeError(f"{name}: {bad}/{total} rejected replies (must be below 20%)")
        rates.append(f"{name} {bad}/{total} rejected")
    return "3/3 completed | " + ", ".join(rates)


def export_rejections(work, path, probes=()):
    rows = list(probes)
    if work is not None and (work / "batch_state.sqlite").is_file():
        with batch.Store(work, 300).connect() as db:
            db.row_factory = sqlite3.Row
            rows.extend(dict(row) for row in db.execute("SELECT * FROM rejected_replies ORDER BY rowid"))
    counts = Counter()
    for row in rows:
        if not row["reason"]:
            try:
                parse_teacher_json(TeacherReply(row["content"], row["finish_reason"]))
            except (ValueError, TypeError) as error:
                row["reason"] = error_reason(error)
            else:
                row["reason"] = "Unspecified rejection"
        counts[row["reason"]] += 1
    atomic_write(path, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode())
    return counts


def run_preflight(run_dir, *, setup=False):
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "preflight.json"
    logs = run_dir / "preflight-logs"
    logs.mkdir(exist_ok=True)
    rejections = run_dir / "preflight_rejections.jsonl"
    probes = []
    # Invalidate any previous pass before opening ports or launching teachers.
    identity = batch.preflight_identity(VLLM_TEACHERS, INFERENCE["vllm"])
    report = {"status": "FAIL", "identity": identity, "checks": {}}
    atomic_write(path, (json.dumps(report, indent=2) + "\n").encode())
    checks = report["checks"]
    check_names = ("setup", *CHECKS) if setup else CHECKS
    current = CHECKS[0]
    scratch = None
    rejection_summary = None

    def passed(detail):
        checks[current] = {"status": "PASS", "detail": detail}

    try:
        if setup:
            current = "setup"
            with redirect_stdout(sys.stderr):
                bin_dir, env = install_vllm(run_dir, existing=False)
                require_vllm_disk(vllm_model_cache(bin_dir), VLLM_TEACHERS)
                for name, config in VLLM_TEACHERS.items():
                    with cached_vllm_weights(bin_dir, env, name, config):
                        pass
            passed("Pinned vLLM and both teacher revisions ready")
        current = CHECKS[0]
        passed(require_vllm_disk(vllm_model_cache(VLLM_VENV / "bin"), VLLM_TEACHERS))
        current = CHECKS[1]
        passed(check_wheel_index())
        current = CHECKS[2]
        with redirect_stdout(sys.stderr):
            launcher = batch.Launcher(logs, TEACHERS, backend="vllm")
            capacity = batch.residency_settings(launcher.vllm, launcher.residency)
            with ExitStack() as stack:
                print(f"Checking residency {'+'.join(capacity)}", flush=True)
                sends = {name: stack.enter_context(launcher.start(name, slots)) for name, slots in capacity.items()}
                kv_details = []
                for name, slots in capacity.items():
                    if not batch.vllm_healthy(batch.url(name)):
                        raise RuntimeError(f"{name} did not stay ready with {'+'.join(capacity)}")
                    tokens, concurrency = kv_capacity(logs / f"{name}.server.log")
                    kv_details.append(f"{name} {tokens} KV tokens, {concurrency}x at {VLLM_CONTEXT:,}, {slots} slots")
                passed(f"{'+'.join(capacity)} | " + " | ".join(kv_details))
                current = CHECKS[3]
                requests = probe_requests()
                pairs = sorted(assigned_stages())
                for model, stage in pairs:
                    print(f"Checking {model}/{stage}", flush=True)
                    check_reply(sends[model], model, stage, *requests[stage], rejections=probes)
                passed(f"{len(pairs)}/{len(pairs)} valid, uncut replies with reasoning")
                current = CHECKS[4]
                borrowed = set()

                def use_resident(name, slots):
                    if name in borrowed:
                        raise RuntimeError(f"{name} disconnected during preflight")
                    borrowed.add(name)
                    return nullcontext(sends[name])

                scratch = TemporaryDirectory(prefix="preflight-", dir=run_dir)
                passed(check_stories(launcher, Path(scratch.name), start=use_resident))
        report["status"] = "PASS"
    except Exception as error:
        detail = " ".join(str(error).split())[:300] or type(error).__name__
        if current in {CHECKS[2], CHECKS[3], CHECKS[4]}:
            detail += f" (logs in {run_dir / 'preflight-logs'})"
        checks[current] = {"status": "FAIL", "detail": detail}
        try:
            counts = export_rejections(Path(scratch.name) if scratch else None, rejections, probes)
            reasons = ", ".join(f"{count} {reason}" for reason, count in counts.most_common()) or "none recorded"
            rejection_summary = f"Preflight rejections ({rejections}) | {reasons}"
        except (OSError, sqlite3.Error) as export_error:
            rejection_summary = f"Could not write {rejections} | {export_error}"
    finally:
        if scratch is not None:
            scratch.cleanup()
    atomic_write(path, (json.dumps(report, indent=2) + "\n").encode())
    print(f"{'Check':<14} {'Result':<6} Detail", flush=True)
    for name in check_names:
        row = checks.get(name, {"status": "SKIP", "detail": ""})
        print(f"{name:<14} {row['status']:<6} {row['detail']}", flush=True)
    if rejection_summary:
        print(rejection_summary, flush=True)
    return report["status"] == "PASS"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--setup", action="store_true", help="Install pinned vLLM and cache both teacher revisions")
    args = parser.parse_args()
    return 0 if run_preflight(args.run_dir, setup=args.setup) else 1


if __name__ == "__main__":
    sys.exit(main())
