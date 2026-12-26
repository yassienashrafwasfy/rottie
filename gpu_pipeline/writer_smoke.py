"""Exercise the pilot dialogue writer with a fixed, non-graphic scenario."""

import argparse
import json

from jsonschema import Draft202012Validator, ValidationError

from benchmark import chat_complete, parse_teacher_json, teacher_options
from generate_pilot import chat_payload, check_language, conversation_schema
from offline import ROOT, visible_conversation


TARGET = "Send me another one?"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--cache", required=True)
    parser.add_argument("--request-budget", required=True, type=int)
    args = parser.parse_args()
    prompt = (ROOT / "prompts/write.txt").read_text(encoding="utf-8")
    plan = {
        "target_text": TARGET, "target_speaker": "B",
        "situation": "Two hikers are swapping trail photos.",
        "cast": [{"name": "A", "role": "Offers a photo"}, {"name": "B", "role": "Wants to see it"}],
    }
    schema = conversation_schema(anchor_turns=2, target_text=TARGET, cast=["A", "B"], target_speaker="B")
    response = chat_complete(args.endpoint, args.model, [
        {"role": "system", "content": prompt},
        {"role": "user", "content": "\n".join(chat_payload(plan, {"A": "short", "B": "casual"}, 2))},
    ], args.cache, args.request_budget,
        response_format={"type": "json_schema", "schema": schema}, temperature=0.9,
        **teacher_options(args.model, "write"))
    try:
        conversation = parse_teacher_json(response)
        Draft202012Validator(schema).validate(conversation)
        check_language(conversation)
        visible = json.loads(visible_conversation(conversation))
        valid = (
            len(visible["turns"]) == len(conversation["turns"]) == 2
            and visible["turns"][-1]["text"] == TARGET

        )
    except (ValueError, TypeError, KeyError, ValidationError):
        valid = False
    print(json.dumps({"model": args.model, "valid_fixed_target": valid}))


if __name__ == "__main__":
    main()
