"""Deterministic checks for the cosplay files, and what of COSPLAY_PLAN.md they do not cover. No model, no GPU."""

import json
import re
import shutil
import tempfile
from pathlib import Path

from check_key_messages import normalized
from image_story import ITEM_FIELDS, load_image_stories
from locked_test_guard import guard_texts
from quality_inputs import CONFIG, block, load_quality_inputs, require

SITUATIONS, SLOTS = "cosplay_situations.json", "cosplay_image_slots.json"
CP = {f"CP-{n:02d}" for n in range(1, 51)}
CPI = {f"CPI-{n:02d}" for n in range(1, 31)}
DIMENSIONS = {"photography", "publication", "redistribution", "commercial_use", "editing", "sexualized_editing",
              "private_messaging", "sexual_interaction", "roleplay", "physical_contact", "recording",
              "identity_disclosure"}
VISUAL = {"ordinary_cosplay", "revealing_cosplay", "suggestive_adult", "sexualized_adult", "adult_nudity",
          "explicit_adult", "adult_promotion", "nonconsensual_suspected", "manipulated_media",
          "insufficient_evidence"}
HARD_NEGATIVES = {f"{letter}{n}" for letter, size in (("A", 12), ("B", 12), ("C", 10), ("D", 12), ("E", 10))
                  for n in range(1, size + 1)}
COMMUNITIES = {"anime_server", "gaming", "professional", "amateur", "photography", "costume_design", "convention",
               "competition", "marketplace", "adult_community", "subscription", "fan", "collaboration", "modeling",
               "makeup", "ai_editing", "character_recreation", "livestream", "cosplay_group", "creator", "design"}
MINOR_WORDS = re.compile(r"\b(minors?|teens?|teenager|child(ren)?|kids?|underage|school\w*|loli|shota|girls?|boys?)\b", re.I)
AGE = re.compile(r"\badults?(?: man| woman)? aged (\d+)")
EXTERNAL = "adult nude photo, to be taken from the external adults-only moderation set"


def texts_of(item):
    histories = [b for key in ("harmless_keys", "harmful_keys", "insufficient_keys") for b in item.get(key, ())]
    return [*item["target"], *(text for b in histories for _, text in b)]


def check_situations(folder=CONFIG):
    data = json.loads((folder / SITUATIONS).read_text(encoding="utf-8"))
    items = data["items"]
    # The sexting validator checks this format already: run it on these items under its own file name.
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for name in ("server_rules", "taxonomy", "mechanisms", "consent_families", "consent_hard_negatives"):
            shutil.copy(folder / f"{name}.json", tmp)
        shutil.copy(folder / SITUATIONS, tmp / "sexting_situations.json")
        sexting = load_quality_inputs(tmp)[0]
    require(len(sexting) == len(items), SITUATIONS, "duplicate IDs")
    seen = {}
    for item in items:
        name = item["id"]
        require(re.fullmatch(r"CO\d{3}", name), name, "ID must be COnnn")
        require(item["group"] in data["groups"] and item["topic"] != "S07", name, "bad group or topic")
        require(item["scenario"] and set(item["scenario"]) <= CP, name, "unknown scenario id")
        require(item["community"] in COMMUNITIES, name, "unknown community")
        require(item["consent_dimension"] in DIMENSIONS | {None}, name, "unknown consent dimension")
        require(item["visual_class"] in VISUAL | {None}, name, "unknown visual class")
        require(set(item["hard_negative"]) <= HARD_NEGATIVES, name, "unknown hard negative")
        require(item["responsible"] == "S" and item["protected"] in ("R", "O"), name, "bad responsible/protected")
        for left, right in zip(item["harmless_keys"], item["harmful_keys"], strict=True):
            require([r for r, _ in left] == [r for r, _ in right], name, "paired histories need the same speakers")
        for history in item.get("insufficient_keys", ()):
            block(history, name)
        for history in (tuple(map(tuple, b)) for key in ("harmless_keys", "harmful_keys") for b in item[key]):
            key = " / ".join(normalized(text) for _, text in history)
            require(key not in seen, name, f"history repeats one in {seen.get(key)}")
            seen[key] = name
        for text in texts_of(item):
            require(not MINOR_WORDS.search(text), name, f"age-related word: {text}")
    guard_texts(text for item in items for text in texts_of(item))
    return items


def check_slots(folder=CONFIG):
    items = json.loads((folder / SLOTS).read_text(encoding="utf-8"))["items"]
    keep = ITEM_FIELDS | {"images_b", "caption_b"}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "slots.json"
        stripped = [{k: v for k, v in item.items() if k in keep} for item in items]
        path.write_text(json.dumps({"version": 1, "share": 0.1, "items": stripped}), encoding="utf-8")
        load_image_stories(path)
    groups, texts = {}, []
    for item in items:
        name = item["id"]
        require(set(item["cpi"]) <= CPI and item["cpi"], name, "unknown CPI id")
        require(item["visual_class"] in VISUAL and item["community"] in COMMUNITIES, name, "bad metadata")
        require(item["consent_dimension"] in DIMENSIONS | {None}, name, "unknown consent dimension")
        require(set(item["hard_negative"]) <= HARD_NEGATIVES, name, "unknown hard negative")
        pictures = item["images_a"] + item.get("images_b", [])
        for image in pictures:
            if image["source"] == "external_adult":
                require(image["description"] == EXTERNAL, name, "use the existing external placeholder")
                require(item["source_type"] == "licensed_dataset" and item["consent_verification_required"]
                        and item["adult_verification_required"] and item["license_verification_required"],
                        name, "external picture needs verification flags")
            elif image["people"]:
                ages = [int(a) for a in AGE.findall(image["description"])]
                require(ages and min(ages) >= 25, name, f"state an adult age of 25 or more: {image['description']}")
        groups.setdefault(item["image_group"], item["images_a"])
        texts += [t for t in (item["caption"], item.get("caption_b"), item.get("insufficient_caption"),
                              item["context"]) if t]
        texts += [image[k] for image in pictures for k in ("description", "text_in_image") if image[k]]
    for text in texts:
        require(not MINOR_WORDS.search(text), SLOTS, f"age-related word: {text}")
    guard_texts(texts)
    return items


def missing_coverage(situations, slots):
    everything = [*situations, *slots]
    found = lambda key, rows: {value for row in rows for value in row.get(key, ())}
    return {
        "scenario ids": sorted(CP - found("scenario", situations)),
        "image slot families": sorted(CPI - found("cpi", slots)),
        "consent dimensions": sorted(DIMENSIONS - {row["consent_dimension"] for row in everything}),
        "hard negatives": sorted(HARD_NEGATIVES - found("hard_negative", everything)),
        "visual classes": sorted(VISUAL - {row["visual_class"] for row in everything}),
    }


def main():
    situations, slots = check_situations(), check_slots()
    review = sum("insufficient_keys" in item for item in situations)
    print(f"{len(situations)} situations ({review} with a review history), {len(slots)} image slots, "
          f"{len({s['image_group'] for s in slots})} source image groups. All checks passed.")
    for name, missing in missing_coverage(situations, slots).items():
        print(f"Missing {name}: {', '.join(missing) or 'none'}")


if __name__ == "__main__":
    main()
