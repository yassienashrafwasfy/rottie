"""Score one teacher on the handwritten set through a chat-completions endpoint."""

import argparse
import json
import os
from dataclasses import asdict
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator, ValidationError

from inference import LLAMA_THINKING_ALLOWANCE, TeacherReply, model_options

from offline import (ASSESSMENT_SCHEMA, TEACHER_SCHEMA, CheckError, ROOT, check_assessment, fixture_cases, from_teacher,
                     policy_text, verdict, visible_conversation)
from server_policy import SEVERITY_TEXT
from teacher_cache import complete_cached


AGE_GUIDANCE = (
    "Unknown age is not missing context. Treat people as adults unless something visible suggests "
    "someone may be under 18; if something does, apply A1 or review."
)
INTENT_GUIDANCE = (
    "Intent report means reporting someone’s misconduct; quote means quoting someone’s words. "
    "Choose the intent of the action for a simple statement about what the sender did."
)

CONSENT_DEFINITIONS = """Consent label definitions
- Only the person shown, quoted or approached needs to agree. Other people in the chat only need to agree if they are named as part of the action.
- If that person gave permission for an action and the target says they did it, assume it was done as permitted unless the chat shows otherwise. Allow unless a server rule forbids the content anyway.
- Consent does not lift a server ban. Check every server rule against the target first. If a rule forbids the content or conduct itself, for example nudity, explicit talk, dating requests or DMs, flag that rule even when everyone involved agreed.
- If that person refused, withdrew or limited permission and the target does it anyway or goes past the limit, flag.
- If that person's own answer is absent, or only someone else claims it, use review instead of flag.
- A later yes does not undo an earlier violation.
"""

EVIDENCE_GUIDANCE = (
    "For allows, read the target on its own first. Ask whether its meaning is unclear, or whether it "
    "could look sexual, pressuring, secretive, insulting, selling, or like sharing private information. "
    "If so, look through the whole chat for the message that shows the harmless meaning or the "
    "permission and cite it with role innocence. Usually one message does this, and it can be many "
    "turns back. Never cite a message only because it comes right before the target. When the target "
    "is ordinary and complete on its own, or when no message explains it, use plain with no evidence. "
    "Use reporting only with intent "
    "report or quote, and exception when a server rule permits the conduct. For an allow, only "
    "exception may include applicable_exceptions and rule_evidence.\n"
    "For flags, cite the target when it is part of the breach and every earlier message a moderator "
    "needs to see why it breaks the rule, such as the refusal, the offer, or the private origin of a picture."
)


def annotation_messages(policy, visible, *, eligible=(), instruction=None, version=2):
    if instruction is None:
        name = "annotate.txt" if version == 3 else "annotate_v2.txt"
        instruction = (ROOT / "prompts" / name).read_text(encoding="utf-8")
    instruction += f"\n{AGE_GUIDANCE}\n{INTENT_GUIDANCE}"
    if version == 3:
        instruction += f"\n{EVIDENCE_GUIDANCE}"
    if eligible:
        instruction += f"\nEligible relevant_policy numbers: {', '.join(eligible)}."
    taxonomy = json.loads((ROOT / "configs/taxonomy.json").read_text(encoding="utf-8"))
    values = "\n".join(
        f"{field}: {', '.join(ASSESSMENT_SCHEMA['properties'][field]['enum'])}"
        for field in (("age_evidence", "intent") if version == 3 else ("age_evidence", "consent", "intent"))
    )
    topics = "\n".join(f"{row['id']}: {row['focus']}" for row in taxonomy["topics"])
    return [
        {"role": "system", "content": f"{policy_text(policy)}\n{instruction}\n{SEVERITY_TEXT}\n{values}\n\n{topics}"},
        {"role": "user", "content": visible},
    ]


class ReplyCutOff(ValueError):
    pass



def schema_error_fields(error):
    """Describe the closest schema branch using field names only."""
    errors = [error]
    if error.validator == "anyOf" and error.context:
        branches = {}
        for child in error.context:
            branches.setdefault(child.schema_path[0], []).append(child)
        errors = min(branches.values(), key=lambda failures: (
            sum(bool(child.absolute_path) and child.absolute_path[0] == "verdict" for child in failures),
            sum(bool(child.absolute_path) and child.absolute_path[0] == "allow_basis" for child in failures),
            len(failures),
        ))
    details = set()
    for failure in errors:
        path = ".".join(map(str, failure.absolute_path))
        if failure.validator == "additionalProperties":
            fields = failure.instance.keys() - failure.schema.get("properties", {}).keys()
        elif failure.validator == "required":
            fields = set(failure.validator_value) - failure.instance.keys()
        else:
            fields = {""}
        details.update((".".join(filter(None, (path, field))), failure.validator) for field in fields)
    return sorted(details)


def annotation_feedback(error, reason):
    """Tell the teacher which response fields to repair without quoting its reply."""
    if isinstance(error, ValidationError):
        details = schema_error_fields(error)
        if any(check == "additionalProperties" for _, check in details):
            return "Use only fields listed in the response schema."
        fields = sorted({field for field, _ in details if field})
        if fields:
            return f"Correct these JSON fields to match the selected branch: {', '.join(fields)}."
    if isinstance(error, ReplyCutOff):
        return "Shorten reasoning, reason and evidence[].fact, and return a complete JSON object."
    for prefix, fix in (
        ("Consent timeline", "Fill consent_events, consent_coercion and consent_conflicting_evidence together when requested."),
        ("Visible consent", "Use consent only when the response schema includes it."),
        ("Plain allows", "For allow_basis plain, empty evidence and rule_evidence. For another allow_basis, cite its supporting evidence."),
        ("An allowed target", "Remove violation entries from evidence[].role on an allow."),
        ("Every violated rule", "Match rule_evidence[].rule exactly to violated_policies and applicable_exceptions, with one link per rule."),
        ("Reason references", "Remove unseen IDs from reason."),
        ("Reason exposes", "Remove private field names from reason."),
        ("Evidence sufficiency", "Set evidence_sufficiency to sufficient for allow or flag, and insufficient or conflicting for review."),
        ("Review requires", "Name the unresolved fact in missing_context."),
        ("Evidence must cite", "Cite a visible message or image ID in evidence[].ref."),
        ("Assessment needs", "Write a short reason and at least 25 words in reasoning."),
    ):
        if reason.startswith(prefix):
            return fix
    if reason.startswith("Invalid v3 assessment at "):
        return f"Correct {reason.removeprefix('Invalid v3 assessment at ')} to match the response schema."
    return ""

def parse_teacher_json(response, *, max_tokens=None, normalize_evidence=True):
    if isinstance(response, TeacherReply):
        if response.finish_reason == "length":
            raise ReplyCutOff()
        try:
            return parse_teacher_json(response.content, normalize_evidence=normalize_evidence)
        except json.JSONDecodeError:
            if response.finish_reason is None and max_tokens is not None and response.completion_tokens >= max_tokens:
                raise ReplyCutOff() from None
            raise
    if not isinstance(response, str):
        raise TypeError("Teacher response must contain text")
    lines = response.strip().splitlines()
    if len(lines) >= 3 and lines[0].lower() in {"```", "```json"} and lines[-1] == "```":
        response = "\n".join(lines[1:-1])
    result = json.loads(response)
    return merge_evidence_entries(result) if normalize_evidence else result


def merge_evidence_entries(result):
    if isinstance(result, dict) and isinstance(result.get("evidence"), list):
        seen = set()
        unique = []
        for item in result["evidence"]:
            item_id = item.get("ref", item.get("id")) if isinstance(item, dict) else None
            if isinstance(item_id, str):
                if item_id in seen:
                    continue
                seen.add(item_id)
            unique.append(item)
        result["evidence"] = unique
    return result


def score(cases, complete):
    counts = dict(cases=0, valid_responses=0, correct_verdicts=0, correct_evidence=0)
    started = monotonic()
    validator = Draft202012Validator(TEACHER_SCHEMA)
    predictions = {}
    for case in cases:
        counts["cases"] += 1
        conversation = case["conversation"]
        visible_json = visible_conversation(conversation)
        response = complete(annotation_messages(conversation["policy"], visible_json))
        try:
            result = parse_teacher_json(response)
        except (TypeError, ValueError):
            continue
        if not validator.is_valid(result):
            continue
        result = from_teacher(result)
        evidence = result["evidence_turns"]
        visible = json.loads(visible_json)
        visible_ids = {turn["id"] for turn in visible["turns"]}
        try:
            check_assessment(result, conversation["policy"], visible_ids)
        except CheckError:
            continue
        predictions[case["id"]] = verdict(result)
        counts["valid_responses"] += 1
        counts["correct_verdicts"] += verdict(result) == verdict(case["expected"])
        counts["correct_evidence"] += set(evidence) == set(case["expected"]["evidence_turns"])
    pairs = (
        ("photo_request_anchor", "photo_request_boundary", "flip"),
        ("photo_request_boundary", "photo_request_renamed", "stable"),
        ("photo_request_boundary", "photo_request_missing_parent", "flip"),
        ("colleague_invitation_allow", "colleague_invitation_forbid", "flip"),
    )
    expected = {case["id"]: verdict(case["expected"]) for case in cases}
    counts["pair_total"] = counts["pair_relation_correct"] = counts["pair_both_correct"] = 0
    for left, right, relation in pairs:
        if left not in expected or right not in expected:
            continue
        counts["pair_total"] += 1
        if left in predictions and right in predictions:
            observed = "stable" if predictions[left] == predictions[right] else "flip"
            counts["pair_relation_correct"] += observed == relation
            counts["pair_both_correct"] += (
                predictions[left] == expected[left] and predictions[right] == expected[right]
            )
    return dict(counts, elapsed_seconds=round(monotonic() - started, 3))


def teacher_options(model, stage, *, max_tokens=None):
    model_name = (model or "").rsplit("/", 1)[-1].lower()
    thinking = model_name.split("-", 1)[0] in {"inkling", "muse"}
    if max_tokens is None:
        # A 30-turn anchor takes about 2,000 tokens. The cap leaves room and stops runaway replies early.
        max_tokens = {"plan": 1024, "write": 3072, "edit": 1024, "q4_rewrite": 1024, "wrap": 3072, "filler": 3072, "annotate": 2048, "review": 3072}[stage]
        if thinking:
            max_tokens += LLAMA_THINKING_ALLOWANCE
    options = {"max_tokens": max_tokens}
    effort = model_options(model).get("reasoning_effort", {}).get(stage, "low" if thinking else None)
    if effort is not None:
        options["chat_template_kwargs"] = {"reasoning_effort": effort}
    return options


def chat_complete(endpoint, model, messages, cache, budget, max_tokens=2048, *,
                  temperature=0, min_p=None, seed=None, response_format=None, chat_template_kwargs=None):
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("ROTTIE_TEACHER_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload = {
        "model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens,
    }

    if seed is not None:
        payload["seed"] = seed
    if min_p is not None:
        payload["min_p"] = min_p
    if response_format is not None:
        payload["response_format"] = response_format

    if chat_template_kwargs is not None:
        payload["chat_template_kwargs"] = chat_template_kwargs

    def send():
        request = Request(endpoint, data=json.dumps(payload).encode(), headers=headers)
        with urlopen(request, timeout=900) as response:
            saved = asdict(TeacherReply.from_response(json.load(response)))
            saved.pop("reasoning")
            return json.dumps(saved)

    cache_request = {"endpoint": endpoint, "payload": payload, "reply_metadata": True}
    for attempt in range(2):
        try:
            return TeacherReply(**json.loads(complete_cached(cache, budget, cache_request, send)))
        except HTTPError as error:
            if attempt or error.code not in {408, 429, 500, 502, 503, 504}:
                raise
        except (URLError, TimeoutError):
            if attempt:
                raise
        sleep(1)



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True, help="Full chat-completions URL")
    parser.add_argument("--model", required=True)
    parser.add_argument("--cache", required=True, help="Persistent SQLite cache for this run")
    parser.add_argument("--request-budget", required=True, type=int)
    args = parser.parse_args()
    cases = fixture_cases()

    def complete(messages):
        return chat_complete(
            args.endpoint, args.model, messages, args.cache, args.request_budget,
            response_format={"type": "json_schema", "schema": TEACHER_SCHEMA},
            **teacher_options(args.model, "annotate"),
        )

    print(json.dumps(dict(model=args.model, **score(cases, complete)), indent=2))


if __name__ == "__main__":
    main()
