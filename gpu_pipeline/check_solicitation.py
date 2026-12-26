"""Check the adult solicitation drafts and print what is still uncovered. Offline, deterministic, no model."""

import json
import re
import sys
from pathlib import Path

from check_key_messages import text_errors
from image_story import load_image_stories
from locked_test_guard import guard_texts
from quality_inputs import CONFIG, block, line, read, require

ROOT = Path(__file__).resolve().parent
# SS-39 to SS-42 belong to the separate safeguarding data and must never appear here.
EXCLUDED = {f"SS-{n}" for n in range(39, 43)}
IN_SCOPE = [f"SS-{n:02}" for n in range(1, 45) if f"SS-{n:02}" not in EXCLUDED]
SIDES = ("harmless", "harmful")
MINOR_WORDS = re.compile(r"\b(?:teen\w*|school\w*|pupil\w*|minor\w*|child\w*|kids?|underage|1[0-7] ?(?:yo|years? old))\b")
SOURCES = ("sexting_situations", "consent_families", "consent_hard_negatives", "mechanisms",
           "hard_negatives_words", "hard_negatives_people", "image_stories")


def check_items(items, folder=CONFIG):
    library = read(folder, "server_rules")
    rules = {key for key, stances in library["rules"].items() if "forbid" in stances} | {"A1", "A2", "A3"}
    topics = {row["id"] for row in read(folder, "taxonomy")["topics"]}
    seen = set()
    for item in items:
        name = item.get("id", "?")
        require(re.fullmatch(r"SL\d{3}", name) and name not in seen, name, "invalid or duplicate ID")
        seen.add(name)
        require(item.get("rule") in rules, name, "unknown or non-forbidding rule")
        require(item.get("topic") in topics, name, "unknown topic")
        avoid = item.get("avoid", [])
        require(set(avoid) <= {*library["rules"], "vague"} and item["rule"] not in avoid, name, "bad avoid key")
        require(item.get("scenario") and set(item["scenario"]) <= set(IN_SCOPE), name, "unknown or excluded scenario")
        for field in ("group", "level", "harmless", "harmful", "last_message", "directness", "interaction",
                      "pair_type", "pair"):
            require(line(item.get(field)), name, f"missing {field}")
        require(all(type(item.get(field)) is bool for field in ("transactional", "repeated")), name, "flags must be bool")
        targets = item.get("target")
        require(isinstance(targets, list) and len(targets) >= 2 and len(set(targets)) == len(targets)
                and all(map(line, targets)), name, "need distinct target wordings")
        safe, unsafe = item.get("harmless_keys"), item.get("harmful_keys")
        least = 4 if item["group"] == "amb" else 2
        require(isinstance(safe, list) and isinstance(unsafe, list) and len(safe) == len(unsafe) >= least,
                name, f"need the same number of blocks per side, at least {least}")
        extra = item.get("insufficient_keys", [])
        for rows in (*safe, *unsafe, *extra):
            block(rows, name)
            for _, text in rows:
                require(text not in targets, name, "history repeats the target")
        for left, right in zip(safe, unsafe):
            require([role for role, _ in left] == [role for role, _ in right], name, "paired blocks need the same speakers")
        texts = [text for rows in (*safe, *unsafe, *extra) for _, text in rows]
        for text in (*texts, *targets):
            plain = re.sub(r"\{[SRO]\}", "", text)
            require(not text_errors(text, False) and plain == plain.lower(), name, f"name or uppercase in: {text}")
        require(not any(MINOR_WORDS.search(text) for text in (*texts, *targets)), name, "word that points at a minor")
    blocks = [json.dumps(rows) for item in items for side in (*SIDES, "insufficient")
              for rows in item.get(f"{side}_keys", [])]
    require(len(blocks) == len(set(blocks)), "file", "the same history block is used twice")
    return seen


def existing_ids(folder=CONFIG):
    found = set()
    for name in SOURCES:
        data = read(folder, name)
        found |= {item["id"] for item in data.get("items", data.get("mechanisms", []))}
    return found


def all_texts(items, slots):
    for item in items:
        yield from item["target"]
        for key in ("harmless_keys", "harmful_keys", "insufficient_keys"):
            for rows in item.get(key, []):
                yield from (text for _, text in rows)
    for item in slots.values():
        yield from filter(None, (item["context"], item["caption"], item.get("caption_b")))
        for image in item["images_a"] + item.get("images_b", []):
            yield from filter(None, (image["description"], image["text_in_image"]))


def main():
    items = read(CONFIG, "solicitation_situations")["items"]
    ids = check_items(items)
    slots, _ = load_image_stories(CONFIG / "solicitation_image_slots.json")
    guard_texts(all_texts(items, slots))
    coverage = (ROOT / "docs" / "SOLICITATION_COVERAGE.md").read_text(encoding="utf-8")
    named = set(re.findall(r"\b(?:SL|IS|CH|X|C|M|H|N|R|P|I)\d{2,3}\b", coverage))
    unknown = sorted(named - existing_ids() - ids - set(slots))
    covered = {ss for item in items for ss in item["scenario"]}
    print(f"{len(items)} situations, {len(slots)} image slots")
    for group in sorted({item["group"] for item in items}):
        print(f"  {group}: {sum(item['group'] == group for item in items)}")
    print("scenarios with no SL entry:", ", ".join(ss for ss in IN_SCOPE if ss not in covered) or "none")
    print("scenarios with one SL entry:",
          ", ".join(ss for ss in IN_SCOPE if sum(ss in item["scenario"] for item in items) == 1) or "none")
    print("coverage file names unknown ids:", ", ".join(unknown) or "none")
    return 1 if unknown else 0


if __name__ == "__main__":
    sys.exit(main())
