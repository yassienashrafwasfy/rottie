"""Relabel archived evidence through the G4 vLLM batch launcher."""

import hashlib
import json
from urllib.error import HTTPError

from jsonschema import Draft202012Validator, ValidationError

import assessment_v3 as grounded
from benchmark import AGE_GUIDANCE, EVIDENCE_GUIDANCE, INTENT_GUIDANCE, annotation_feedback, parse_teacher_json, teacher_options
from export_reviewed import load_jsonl
from long_context import check_context
from offline import (CheckError, ReasoningEchoError, check_assessment, clean_reasoning, normalize_teacher_assessment,
                     policy_schema, policy_text, prefix_conversation, verdict, visible_conversation)
from publish_batches import atomic_write


FIELDS = ("evidence", "rule_evidence", "evidence_sufficiency",
          "requires_history", "requires_image", "requires_ocr", "allow_basis")
MODEL = "muse"


def jobs(source):
    for family in load_jsonl(source):
        for case in family.get("cases", ()):
            conversation = case["conversation"]
            yield case, "base", conversation, case["expected"]
            if pair := case.get("opposing"):
                yield case, "opposing", {**conversation, "policy": pair["policy"]}, pair["expected"]
            for prefix in case.get("prefix_labels", ()):
                target = prefix["target_turn"]
                yield case, f"prefix:{target}", prefix_conversation(conversation, target), prefix["expected"]


def request(conversation, expected, feedback, *, replace_reasoning=False):
    policy = conversation["policy"]
    schema = policy_schema(policy, version=3, evidence_verdict=verdict(expected),
                           evidence_reasoning=replace_reasoning)
    fixed = {name: expected[name] for name in ("intent", "violated_policies", "applicable_exceptions")}
    fixed["verdict"] = verdict(expected)
    system = (
        policy_text(policy) + "\nCheck the archived verdict independently against the chat. "
        "Return only verdict if you disagree. On agreement, return verdict and the requested evidence fields, "
        "using the archived intent, rules and exceptions as fixed. Cite the smallest sufficient evidence, "
        "with a maximum of four sources. Name the visible ID and original speaker for every item, "
        "set id equal to ref, and state the fact in one line. Roles are violation, context, exception, innocence. "
        "Link each cited rule to evidence with its matching role. "
        "Use null allow_basis for flag or review. Evidence is sufficient for allow and flag, and "
        "insufficient or conflicting for review. Use requires_history, requires_image and requires_ocr when needed."
        f"\n{AGE_GUIDANCE}\n{INTENT_GUIDANCE}\n{EVIDENCE_GUIDANCE}"
    )
    if replace_reasoning:
        system += ("\nOn agreement, also write a fresh reasoning paragraph of at least 25 words. "
                   "Start with the target author's name and explain the conduct using visible chat facts.")
    if feedback:
        system += f"\nYour previous answer failed a fixed check. {feedback}"
    visible = json.loads(visible_conversation(conversation, image_briefs=True, grounded_ids=True))
    prompt = [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(
        {"archived_decision": fixed, "chat": visible}, ensure_ascii=False
    )}]
    return prompt, schema, visible


def relabel(case, scope, conversation, expected, complete, model_alias):
    identity = {"family_id": case["family_id"], "case_id": case["id"], "scope": scope}
    feedback = None
    replace_reasoning = False
    retried_reasoning = False
    for attempt in range(3):
        try:
            prompt, schema, visible = request(conversation, expected, feedback, replace_reasoning=replace_reasoning)
            options = teacher_options(model_alias, "annotate")
            check_context(prompt, options["max_tokens"])
            reply = complete(prompt, temperature=0, response_format={"type": "json_schema", "schema": schema},
                             **options)
            result = parse_teacher_json(reply, max_tokens=options["max_tokens"])
            if isinstance(result, dict) and isinstance(result.get("reasoning"), str):
                result["reasoning"] = clean_reasoning(result["reasoning"])
            Draft202012Validator(schema).validate(result)
            if result["verdict"] != verdict(expected):
                return "verdict_disputes", {**identity, "original_verdict": verdict(expected),
                                            "labeler_verdict": result["verdict"]}
            if not replace_reasoning:
                try:
                    result["reasoning"] = clean_reasoning(expected["reasoning"])
                except ReasoningEchoError:
                    replace_reasoning = True
                    raise
            result = normalize_teacher_assessment(result)
            policy = conversation["policy"]
            replaced = set(FIELDS) | {"evidence_turns", "alternatives"}
            if "assessment_version" not in expected:
                # Legacy consent categories remain in the archive. V3 consent has a different contract.
                replaced.add("consent")
            updated = {key: value for key, value in expected.items() if key not in replaced}
            updated.update({key: result[key] for key in FIELDS if key in result},
                           reasoning=result["reasoning"], assessment_version=3, evidence_status="verified",
                           recommended_action=grounded.recommended_action(expected, policy))
            for view in (visible, json.loads(visible_conversation(conversation, guard=True, grounded_ids=True))):
                check_assessment(updated, policy, conversation=conversation, view=view,
                                 consent_story=grounded.is_consent_story(case))
            return "evidence_patches", {**identity, "expected": updated}
        except ReasoningEchoError as error:
            feedback = str(error)
            if retried_reasoning:
                break
            retried_reasoning = True
        except HTTPError as error:
            if error.code != 400:
                raise
            feedback = "The backend rejected the evidence request. Return concise evidence."
        except (ValueError, TypeError, ValidationError) as error:
            reason = str(error) if isinstance(error, CheckError) else "Return a complete JSON object."
            feedback = annotation_feedback(error, reason) or reason
        # Each correction must have its own cache key even when the same check fails twice.
        feedback = f"Correction {attempt + 1}. {feedback}"
    return "evidence_errors", {**identity, "reason": feedback}


def run(source, output, budget, launcher):
    from l4.batch_pilot import NeedsModel, Store, alias, checkpoint_lock, drain_resident, residency_settings

    output.mkdir(parents=True, exist_ok=True)
    serving = {name: (value["repo"], value["revision"]) for name, value in launcher.vllm.items()}
    with checkpoint_lock(output):
        with source.open("rb") as stream:
            source_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        identity = json.dumps({"source_sha256": source_hash, "models": serving,
                               "schema": 3, "evidence_contract": 2}, sort_keys=True).encode()
        fingerprint = output / "relabel_input.json"
        if fingerprint.exists() and fingerprint.read_bytes() != identity:
            raise ValueError("The relabel input or model changed. Use a fresh output directory.")
        atomic_write(fingerprint, identity)
        tasks = dict(enumerate(jobs(source)))
        store = Store(output, budget, serving)
        with store.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS evidence_results
                          (job INTEGER PRIMARY KEY, kind TEXT NOT NULL, record TEXT NOT NULL)""")
            done = {job for job, in db.execute("SELECT job FROM evidence_results")}
        waiting = {job: (MODEL, 0) for job in tasks.keys() - done}
        pending = {job: ({"anchor_turns": len(tasks[job][2]["turns"])},) for job in waiting}
        model_alias = alias(MODEL, launcher.vllm[MODEL])

        def advance(job, send, disconnected, active):
            event = disconnected[MODEL] if isinstance(disconnected, dict) else disconnected
            client = store.client(f"evidence-{job}", MODEL, active, send, lambda _: None, event, stage="evidence")
            try:
                kind, row = relabel(*tasks[job], client, model_alias)
            except NeedsModel as need:
                return need.args
            with store.connect() as db:
                db.execute("INSERT INTO evidence_results VALUES (?, ?, ?)", (job, kind, json.dumps(row)))
            return None

        capacity = residency_settings(launcher.vllm, launcher.residency)
        try:
            if waiting:
                drain_resident(waiting, pending, launcher.start, store, advance, capacity, float("inf"),
                               lambda names, slots: print(f"Evidence relabel: {'+'.join(names)} ({slots} slots)",
                                                          flush=True))
        finally:
            with store.connect() as db:
                for kind in ("evidence_patches", "verdict_disputes", "evidence_errors"):
                    rows = db.execute("SELECT record FROM evidence_results WHERE kind=? ORDER BY job", (kind,))
                    atomic_write(output / f"{kind}.jsonl", "".join(row + "\n" for row, in rows).encode())
        store.summary()
