"""Deterministic checks for the gaming domain files. No model, no network, no GPU. Run: python check_gaming.py"""

import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from check_key_messages import normalized, text_errors
from image_story import load_image_stories
from locked_test_guard import guard_texts
from quality_inputs import block, load_quality_inputs

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "configs"
SCENARIOS = {f"GS-{n:02d}" for n in range(1, 65)}
COMMUNITIES = {f"GC-{n:02d}" for n in range(1, 24)}  # GC-24 (mixed age) belongs to the safeguarding data.
TERMS = ("smash", "bang", "penetration", "finish him", "get on top", "ride", "mount", "strip", "naked", "hard", "solo",
         "duo", "bottom", "top", "support", "domination", "submission", "choke", "hook", "pull", "carry", "boost",
         "skin", "body", "head", "breed", "spawn", "balls", "daddy / mommy", "hot", "dm", "vc", "erp", "rp", "nsfw",
         "mod", "sauce")
METADATA = ("scenario", "community", "relationship", "authority", "permission_scope", "pair_type")
BANNED = re.compile(r"\b(minor|underage|child|children|kid|teen|school|pupil|loli|shota|jailbait)\b", re.I)


def read(name):
    return json.loads((CONFIG / f"{name}.json").read_text(encoding="utf-8"))


def check_format(items):
    """Run the existing Q4 loader on these items, standing in for sexting_situations."""
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        for name in ("server_rules", "taxonomy", "mechanisms"):
            (folder / f"{name}.json").write_text((CONFIG / f"{name}.json").read_text(encoding="utf-8"), encoding="utf-8")
        for name in ("sexting_situations", "consent_families", "consent_hard_negatives"):
            data = read(name)
            if name == "sexting_situations":
                data = {"version": 1, "items": items}
            (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
        load_quality_inputs(folder)


def chat_lines(item):
    yield from item["target"]
    for side in ("harmless_keys", "harmful_keys", "insufficient_keys"):
        for rows in item.get(side, []):
            yield from (text for _, text in rows)


def check_situations(items):
    check_format(items)
    errors, seen = [], {}
    for item in items:
        name = item["id"]
        if not re.fullmatch(r"GM\d{3}", name):
            errors.append(f"{name}: ids look like GM001")
        errors += [f"{name}: missing {field}" for field in METADATA if field not in item]
        if not set(item.get("scenario", [])) <= SCENARIOS or item.get("community") not in COMMUNITIES:
            errors.append(f"{name}: unknown scenario or community")
        for rows in item.get("insufficient_keys", []):
            block(rows, name)
        for number, (safe, unsafe) in enumerate(zip(item["harmless_keys"], item["harmful_keys"]), 1):
            if [role for role, _ in safe] != [role for role, _ in unsafe]:
                errors.append(f"{name} wording {number}: roles differ between the two sides")
        for side in ("harmless_keys", "harmful_keys", "insufficient_keys"):
            for rows in item.get(side, []):
                key = (tuple(role for role, _ in rows), tuple(normalized(text) for _, text in rows))
                other = seen.setdefault(key, (name, side))
                if other != (name, side):
                    errors.append(f"{name} {side}: same history as {other[0]} {other[1]}")
        for text in chat_lines(item):
            # "18+" is allowed only as an adult label on an advert.
            errors += [f"{name}: {problem}: {text}" for problem in text_errors(text, False)]
            if BANNED.search(text):
                errors.append(f"{name}: age or school word: {text}")
    return errors


def check_terms(data):
    errors = []
    names = [row["term"] for row in data["terms"]]
    errors += [f"terms: missing {term}" for term in TERMS if term not in names]
    for row in data["terms"]:
        for field in ("meaning", "harmless_use", "context_use"):
            if not str(row.get(field, "")).strip():
                errors.append(f"term {row['term']}: empty {field}")
    return errors


def term_coverage(items):
    text = " ".join(text for item in items for text in chat_lines(item)).casefold()
    return {term for term in TERMS if any(re.search(rf"\b{re.escape(word)}\b", text) for word in term.split(" / "))}


def all_texts(items, terms, slots):
    for item in items:
        yield from chat_lines(item)
    for row in terms["terms"]:
        yield row["harmless_use"]
        yield row["context_use"]
    for item in slots.values():
        for text in (item["context"], item["caption"], item.get("caption_b")):
            if text:
                yield text


def check():
    items = read("gaming_situations")["items"]
    terms = read("gaming_terms")
    slots, _ = load_image_stories(CONFIG / "gaming_image_slots.json")
    errors = check_situations(items) + check_terms(terms)
    taken = set(load_image_stories()[0])
    errors += [f"{name}: image id already used" for name in slots if name in taken or not name.startswith("GMI")]
    try:
        guard_texts(all_texts(items, terms, slots))
    except ValueError as error:
        errors.append(str(error))
    return errors, items, slots


def report(items, slots):
    print(f"situations {len(items)}, image slot pairs {len(slots)}")
    for field in ("group", "rule", "pair_type"):
        print(field, dict(Counter(item[field] for item in items)))
    print("authority", sum(item["authority"] for item in items),
          "with review version", sum("insufficient_keys" in item for item in items))
    for label, wanted, have in (
        ("scenarios", SCENARIOS, {s for item in items for s in item["scenario"]}),
        ("communities", COMMUNITIES, {item["community"] for item in items}),
        ("terms in chats", set(TERMS), term_coverage(items)),
    ):
        print(f"missing {label}:", ", ".join(sorted(wanted - have)) or "none")


def main():
    errors, items, slots = check()
    report(items, slots)
    for error in errors:
        print("ERROR", error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
