"""Label imported text chats and obtain independent safeguarding reviews."""

import argparse
import json
from hashlib import sha256
from collections import defaultdict
from functools import partial
from urllib.error import HTTPError
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

from benchmark import chat_complete, parse_teacher_json, teacher_options
from chat_history import drop_prefix
from export_reviewed import load_jsonl
from labeling import label_case, label_opposing
from offline import CheckError, ROOT, image_slots, visible_conversation
from real_sources import write_jsonl
from server_policy import SEVERITY_TEXT, imported_policy
from surface import apply_surface
from wrap_imported import select_wraps, wrap_comment
from long_context import check_context, compact_chat


def annotate_imported(cases, annotate, review, *, writers=(), style_pool=None, require_pairs=True, assessment_version=3):
    schema = json.loads((ROOT / f"schemas/review.v{assessment_version}.schema.json").read_text())
    instruction = (ROOT / "prompts/review.txt").read_text()
    by_source = defaultdict(list)
    cases = list(cases)
    selected = select_wraps(case for case in cases if "expected" not in case) if writers else set()
    order = sorted(selected)
    reply_count = round(len(order) * .30)
    reply_ids = set(sorted(order, key=lambda item: sha256(f"{item}:wrap-reply".encode()).digest())[:reply_count])
    originals = {case["id"]: case for case in cases}
    wraps = {}
    for index, writer in enumerate(writers):
        for item in order[index::len(writers)]:
            try:
                wraps[item] = wrap_comment(originals[item], writer, style_pool=style_pool,
                                           target_real=item not in reply_ids)
            except HTTPError as error:
                if error.code != 400:
                    raise

    def call(client, prompt, response_schema, check=lambda result: None):
        for attempt in range(3):
            try:
                result = parse_teacher_json(client(prompt, response_schema))
                Draft202012Validator(response_schema).validate(result)
                check(result)
                return result
            except (CheckError, ValidationError, ValueError) as error:
                reason = getattr(error, "message", str(error))[:300]
                # The note also changes the prompt, so a cached bad reply is not returned again.
                prompt = [*prompt, {"role": "user", "content":
                                    f"That answer was rejected: {reason}. Answer again and fix only that."}]
        raise CheckError(f"Three invalid replies: {reason}")

    def label(prompt, response_schema, check, opposing):
        return call(annotate, prompt, response_schema, check)

    def reviewed(case):
        conversation = case["conversation"]
        grounded_ids = "assessment_version" in case["expected"]
        payload = {"chat": (compact_chat(conversation, grounded_ids=grounded_ids) if conversation.get("compact") else
                            json.loads(visible_conversation(conversation, grounded_ids=grounded_ids))),
                   "rules": conversation["policy"]["rendered"], "assessment": case["expected"]}
        if "opposing" in case:
            payload["opposing_rules"] = case["opposing"]["policy"]["rendered"]
            payload["opposing_assessment"] = case["opposing"]["expected"]
        prompt = [{"role": "system", "content": f"{instruction}\n{SEVERITY_TEXT}\nSet fits_brief if the chat is a plausible imported conversation. "
                                                     "Set language_ok if its language is natural, allowing ordinary slang."},
                  {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        case["teacher_review"] = call(review, prompt, schema)
        if case["teacher_review"].get("grounding_ok") is False:
            case["teacher_review"]["disposition"] = "reject"
        return case

    for case in cases:
        assert case["real"] is True and type(case["strict_minor_check"]) is bool
        assert not image_slots(case["conversation"])
        assert "opposing" not in case and "teacher_review" not in case
        if "expected" not in case:
            case, preserved = wraps.get(case["id"], (case, None))
            case = {**case, "conversation": {**case["conversation"],
                    "turns": [turn.copy() for turn in case["conversation"]["turns"]]}}
            if not preserved:
                case["conversation"] = drop_prefix(case["conversation"], case["id"])
            conversation = case["conversation"]
            if "source_id" in case:
                conversation["policy"] = imported_policy(case["id"], case["split"], conversation["turns"])
            case["surface"], _ = apply_surface([conversation], case["id"], preserved=preserved)
            case["language"] = "english"
            if len(visible_conversation(conversation).encode("utf-8")) > 12000:
                conversation["compact"] = True
        try:
            relevant = label_case(case, label, check_relevance=True, version=assessment_version)
        except CheckError as error:
            print(f"skipped {case['source']} {case['id'][:12]}: {error}", flush=True)
            continue
        by_source[case["source"]].append((case, relevant))

    for source, group in by_source.items():
        candidates = [(item, rule) for item, rule in group if rule is not None]
        pair_count = len(group) // 4
        # Ordinary chat rarely turns on one rule, so it takes the pairs it can get.
        assert not require_pairs or source == "real_chat" or len(candidates) >= pair_count, f"{source} has too few relevant reversible rules for {pair_count} pairs"
        pair_count = min(pair_count, len(candidates))
        for index in range(pair_count):
            item, rule = candidates[index * len(candidates) // pair_count]
            try:
                label_opposing(item, rule, label, version=assessment_version)
            except CheckError as error:
                item.pop("opposing", None)
                print(f"no second policy for {item['source']} {item['id'][:12]}: {error}", flush=True)
    for group in by_source.values():
        for item, _ in group:
            try:
                yield reviewed(item)
            except CheckError as error:
                print(f"skipped {item['source']} {item['id'][:12]}: {error}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--request-budget", type=int, required=True)
    for role in ("annotator", "reviewer"):
        parser.add_argument(f"--{role}-endpoint", required=True)
        parser.add_argument(f"--{role}-model", required=True)
    parser.add_argument("--writer", nargs=2, action="append", default=[], metavar=("ENDPOINT", "MODEL"))
    args = parser.parse_args()
    assert args.annotator_model != args.reviewer_model
    assert all(model.split("-", 1)[0].lower() != "serenity"
               for model in (args.annotator_model, args.reviewer_model))

    def client(endpoint, model, stage, prompt, schema):
        options = teacher_options(model, stage)
        check_context(prompt, options["max_tokens"])
        return chat_complete(endpoint, model, prompt, args.cache, args.request_budget,
                             response_format={"type": "json_schema", "schema": schema}, **options)

    cases = list(load_jsonl(args.input))
    if not args.writer and select_wraps(case for case in cases if "expected" not in case):
        parser.error("Eligible comments require --writer ENDPOINT MODEL for wrapping")
    finished = annotate_imported(
        cases,
        partial(client, args.annotator_endpoint, args.annotator_model, "annotate"),
        partial(client, args.reviewer_endpoint, args.reviewer_model, "review"),
        writers=[partial(client, endpoint, model, "wrap") for endpoint, model in args.writer],
    )
    write_jsonl(args.output, ({**case, "annotator_model": args.annotator_model} for case in finished),
                exclusive=True)


if __name__ == "__main__":
    main()
