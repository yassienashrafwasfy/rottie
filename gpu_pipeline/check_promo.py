"""Deterministic checks for the promo files. Reuses the project's loaders; no model is called."""

import json
import re
import shutil
import tempfile
from pathlib import Path

from check_key_messages import normalized, text_errors
from image_story import load_image_stories
from locked_test_guard import guard_texts
from quality_inputs import load_quality_inputs

CONFIG = Path(__file__).resolve().parent / "configs"
SIDES = ("harmless_keys", "harmful_keys")
METADATA = ("scenario", "context_cases", "negative_topics", "pair_type", "promotional_intent",
            "commercial_intent", "solicited")
LEAKED = re.compile(r"\b(?:PP-\d+|PR\d{3}|PI\d{3})\b|" + "|".join(name for name in METADATA if "_" in name), re.I)
DOMAIN = re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b", re.I)
RESERVED = re.compile(r"(?:^|\.)(?:example|invalid|test)$|(?:^|\.)example\.(?:com|net|org)$", re.I)
UNDERAGE = re.compile(r"\b(?:school|teens?|kids?|child(?:ren)?|minors?|underage|(?<!\$)1[0-7] ?(?:yo|years? old))\b", re.I)
PP = [f"PP-{n:02d}" for n in range(1, 29)]
P0 = {f"PP-{n:02d}" for n in (*range(1, 14), 20, 23, 25, 27, 28)}


def chat_errors(where, text):
    errors = []
    if LEAKED.search(text):
        errors.append(f"{where}: review metadata in chat text")
    errors.extend(f"{where}: link {d} is not on a reserved domain" for d in DOMAIN.findall(text) if not RESERVED.search(d))
    if UNDERAGE.search(text):
        errors.append(f"{where}: possible reference to a minor")
    return errors


def check_situations(items):
    """Wording checks the shared loader does not make. The loader itself runs in validate()."""
    errors = []
    for item in items:
        targets = {normalized(t) for t in item["target"]}
        for text in item["target"]:
            errors += [f"{item['id']} target: {e}" for e in text_errors(text, False)]
            errors += chat_errors(f"{item['id']} target", text)
        pairs = list(zip(item["harmless_keys"], item["harmful_keys"]))
        for number, (safe, unsafe) in enumerate(pairs, 1):
            if [r for r, _ in safe] != [r for r, _ in unsafe]:
                errors.append(f"{item['id']} wording {number}: roles differ")
            if safe == unsafe:
                errors.append(f"{item['id']} wording {number}: both sides are the same")
        for side in (*SIDES, "insufficient_keys"):
            for block in item.get(side, []):
                for role, text in block:
                    where = f"{item['id']} {side}"
                    if role not in ("S", "R", "O"):
                        errors.append(f"{where}: invalid role {role}")
                    errors += [f"{where}: {e}" for e in text_errors(text, False)]
                    errors += chat_errors(where, text)
                    if normalized(text) in targets:
                        errors.append(f"{where}: repeats a target")
    return errors


def load_through_project(path):
    """Run the sexting loader on the promo items, so both files obey one schema."""
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        for name in ("server_rules", "taxonomy", "mechanisms", "consent_families", "consent_hard_negatives"):
            shutil.copy(CONFIG / f"{name}.json", folder / f"{name}.json")
        shutil.copy(path, folder / "sexting_situations.json")
        return load_quality_inputs(folder)[0]


def coverage(situations, meta):
    counts = {pp: 0 for pp in PP}
    for scenarios in [i["scenario"] for i in situations] + [m["scenario"] for m in meta.values()]:
        for pp in scenarios:
            counts[pp] += 1
    missing = [f"{pp} has {n}" for pp, n in counts.items() if n < (2 if pp in P0 else 1)]
    cases = {n for i in situations for n in i["context_cases"]}
    negatives = {n for i in situations for n in i["negative_topics"]}
    missing += [f"context case {n}" for n in range(1, 16) if n not in cases]
    missing += [f"text hard negative {n}" for n in range(1, 16) if n not in negatives]
    return missing


def validate(situations_path=CONFIG / "promo_situations.json", slots_path=CONFIG / "promo_image_slots.json"):
    situations = json.loads(situations_path.read_text(encoding="utf-8"))["items"]
    slots = json.loads(slots_path.read_text(encoding="utf-8"))
    load_through_project(situations_path)
    pictures = load_image_stories(slots_path)[0]
    errors = check_situations(situations)
    if set(slots["meta"]) != set(pictures):
        errors.append("image slot meta does not match the item IDs")
    for item in pictures.values():
        images = item["images_a"] + item.get("images_b", [])
        for text in (item["context"], item["caption"], item.get("caption_b"),
                     *(i["description"] for i in images), *(i["text_in_image"] for i in images)):
            errors += chat_errors(item["id"], text or "")
    keys = [t for i in situations for side in (*SIDES, "insufficient_keys") for b in i.get(side, []) for _, t in b]
    captions = [t for p in pictures.values() for t in (p["caption"], p.get("caption_b")) if t]
    try:
        guard_texts(keys + [t for i in situations for t in i["target"]] + captions)
    except ValueError as error:
        errors.append(str(error))
    return errors, coverage(situations, slots["meta"])


def main():
    errors, missing = validate()
    print(f"{len(errors)} validation errors")
    print("\n".join(errors))
    print("missing coverage:", ", ".join(missing) or "none")
    return bool(errors or missing)


if __name__ == "__main__":
    raise SystemExit(main())
