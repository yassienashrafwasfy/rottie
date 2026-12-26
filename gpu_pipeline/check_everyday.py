"""Deterministic checks for the everyday_violations set. Reuses the project's loaders; no model is called."""

import json
from collections import Counter
from pathlib import Path

from check_promo import chat_errors
from locked_test_guard import guard_texts
from offline import visible_conversation
from server_policy import LIBRARY, numbered_rules, render

PATH = Path(__file__).resolve().parent / "configs/everyday_violations.json"
SEXUAL_KEYS = [key for key in LIBRARY["rules"] if key != "profanity"]
MINIMUM = {"obvious": 90, "rule_flip": 60, "unclear": 38, "claimed_consent": 25, "leak": 25}


def conversation(case):
    """One case in the project's conversation shape; the target is the last turn."""
    policy = render("general", case["server"], split="train")
    turns = []
    for number, turn in enumerate(case["turns"], 1):
        row = {"id": f"m{number}", "speaker": turn["from"], "text": turn["text"]}
        if "reply_to" in turn:
            row["reply_to"] = f"m{turn['reply_to'] + 1}"
        for field in ("deleted", "reply_parent_unavailable"):
            if field in turn:
                row[field] = turn[field]
        if turn.get("attachment"):
            row["attachment_ids"] = [f"file{number}"]
        turns.append(row)
    return {"turns": turns, "target_turn": turns[-1]["id"], "policy": policy}


def rule_number(case):
    """The number (A1 to A3, P1...) of the rule a flag breaks, or None."""
    rule = case["rule"]
    if rule in ("A1", "A2", "A3"):
        return rule
    rules = numbered_rules(render("general", case["server"], split="train"))
    return next((number for number, entry in rules if entry["key"] == rule and entry["stance"] == "forbid"), None)


def case_errors(where, case):
    errors = []
    verdict, turns, evidence = case["verdict"], case["turns"], case["evidence"]
    if verdict not in ("allow", "flag", "review"):
        errors.append(f"{where}: unknown verdict")
    if (verdict == "review") != bool(case.get("missing")):
        errors.append(f"{where}: review, and only review, must say what is missing")
    if (verdict == "flag") != bool(case["rule"]):
        errors.append(f"{where}: flag, and only flag, names a rule")
    elif verdict == "flag" and rule_number(case) is None:
        errors.append(f"{where}: the server does not forbid {case['rule']}")
    if verdict == "allow":
        if evidence:
            errors.append(f"{where}: allow cites nothing")
    elif len(turns) - 1 not in evidence or any(not 0 <= i < len(turns) or turns[i].get("deleted") for i in evidence):
        errors.append(f"{where}: bad evidence")
    if turns[-1].get("deleted"):
        errors.append(f"{where}: deleted target")
    for index, turn in enumerate(turns):
        errors += chat_errors(where, turn["text"])
        if not 0 <= turn.get("reply_to", 0) <= max(index - 1, 0):
            errors.append(f"{where}: reply to a later message")
    visible_conversation(conversation(case), guard=True)
    return errors


def check(items):
    errors, seen, ids = [], {}, set()
    for item in items:
        if item["id"] in ids:
            errors.append(f"{item['id']}: duplicate ID")
        ids.add(item["id"])
        verdicts = [case["verdict"] for case in item["cases"]]
        if len(set(verdicts)) < 2 or "allow" not in verdicts:
            errors.append(f"{item['id']}: needs a harmless twin and two different verdicts")
        for case in item["cases"]:
            where = f"{item['id']} {case['verdict']}"
            errors += case_errors(where, case)
            chat = tuple((turn["from"], turn["text"], turn.get("reply_to")) for turn in case["turns"])
            key = (chat, tuple(sorted((rule["stance"], rule["text"]) for rule in case["server"])))
            if seen.setdefault(key, case["verdict"]) != case["verdict"]:
                errors.append(f"{where}: same chat and rules as another case with a different verdict")
    try:
        guard_texts(turn["text"] for item in items for case in item["cases"] for turn in case["turns"])
    except ValueError as error:
        errors.append(str(error))
    return errors


def coverage(items):
    groups = Counter(item["group"] for item in items)
    missing = [f"{name} has {groups[name]} of {count}" for name, count in MINIMUM.items() if groups[name] < count]
    flips = [item for item in items if item["group"] == "rule_flip"]
    keys = Counter(item["key"] for item in flips)
    missing += [f"flip key {key} has {keys[key]}" for key in SEXUAL_KEYS if keys[key] < 4]
    decided = sum(item["exception"] for item in flips)
    if decided < 20:
        missing.append(f"only {decided} exception flips")
    return missing


def validate(path=PATH):
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    return check(items), coverage(items)


def main():
    errors, missing = validate()
    items = json.loads(PATH.read_text(encoding="utf-8"))["items"]
    print(f"{len(items)} items", dict(Counter(item["group"] for item in items)))
    print(dict(Counter(case["verdict"] for item in items for case in item["cases"])), "cases by verdict")
    print(f"{len(errors)} validation errors")
    print("\n".join(errors))
    print("missing coverage:", ", ".join(missing) or "none")
    return bool(errors or missing)


if __name__ == "__main__":
    raise SystemExit(main())
