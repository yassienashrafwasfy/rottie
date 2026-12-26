"""Check the fandom drafts with the existing validators and print what the plan still misses.

Usage: check_fandom.py
"""
import re
from collections import Counter

from image_story import load_image_stories
from locked_test_guard import guard_texts
from quality_inputs import CONFIG, block, keyed_item, line, read, require
from server_policy import LIBRARY, fixture_policy

# The plan's scenarios that this file owns.
SCENARIOS = tuple(f"AN-{number:02d}" for number in (*range(1, 7), *range(8, 18), 19, *range(22, 29)))
COMMUNITIES = (
    "anime_discussion", "manga_reading", "fan_art", "digital_illustration", "gacha_gaming", "visual_novel", "vtuber",
    "character_roleplay", "ai_art", "anime_meme", "artist_commission", "fanfiction", "adult_only_anime",
    "anime_recommendation", "collectible_figure",
)
WORDS = {
    "ecchi": r"ecchi", "hentai": r"hentai", "doujin": r"doujin", "fanservice": r"fan ?service", "waifu": r"waifu|husbando",
    "ship": r"ship(s|ped|ping)?", "nsfw": r"nsfw", "sfw": r"sfw", "r18": r"r18", "lewd": r"lewd", "rule 34": r"rule ?34",
    "fanfic": r"fanfic|fic", "erp": r"erp", "rp": r"rp", "oc": r"ocs?", "commission": r"commissions?",
    "yuri/yaoi": r"yuri|yaoi", "BL/GL": r"bl|gl", "gooning": r"goon\w*", "thirstposting": r"thirst\w*",
    "cultured": r"cultured", "sauce": r"sauce", "uncensored": r"uncensored", "spoiler": r"spoilers?",
}
FIELDS = ("group", "level", "harmless", "harmful", "last_message")


def load(folder=CONFIG):
    data = read(folder, "fandom_situations")
    require(data.get("version") == 1, "fandom_situations", "invalid file schema")
    topics = {row["id"] for row in read(folder, "taxonomy")["topics"]} - {"S07"}
    keys = {*LIBRARY["rules"], "vague"}
    items = {}
    for item in data["items"]:
        name = item.get("id")
        require(line(name) and re.fullmatch(r"AF\d{3}", name) and name not in items, name, "invalid or duplicate ID")
        rule = item.get("rule")
        require(rule in {"A2", "A3"} or "forbid" in LIBRARY["rules"].get(rule, {}), name, "unknown or non-forbidding rule")
        require(item.get("topic") in topics, name, "unknown topic")
        require(all(line(item.get(field)) for field in FIELDS), name, "missing scenario fields")
        require(set(item["avoid"]) <= keys and rule not in item["avoid"], name, "unknown or conflicting avoid key")
        targets = item["target"]
        require(len(targets) >= 2 and all(map(line, targets)) and len(set(targets)) == len(targets),
                name, "need distinct target wordings")
        safe, unsafe = item["harmless_keys"], item["harmful_keys"]
        require(len(safe) == len(unsafe) >= 2, name, "unequal or missing block wordings")
        for left, right in zip(safe, unsafe, strict=True):
            block(left, name)
            block(right, name)
            require(left != right and len(left) == len(right), name, "sides must differ in words, not in length")
        require(set(item["scenario"]) <= set(SCENARIOS) and item["community"] in COMMUNITIES, name, "unknown metadata")
        items[name] = item
    return items


def texts(items):
    for item in items.values():
        yield from item["target"]
        for side in ("harmless_keys", "harmful_keys"):
            for rows in item[side]:
                yield from (text for _, text in rows)


def missing(items):
    said = "\n".join(texts(items))
    return {
        "scenarios": sorted(set(SCENARIOS) - {key for item in items.values() for key in item["scenario"]}),
        "communities": sorted(set(COMMUNITIES) - {item["community"] for item in items.values()}),
        "words": [word for word, pattern in WORDS.items() if not re.search(rf"(?<!\w)(?:{pattern})(?!\w)", said, re.I)],
        "rules": sorted({*LIBRARY["rules"], "A2", "A3"} - {item["rule"] for item in items.values()}),
    }


def check(folder=CONFIG):
    items = load(folder)
    guard_texts(texts(items))
    youth = re.compile(rf"(?<!\w)(?:{read(folder, 'background')['youth_words']})(?!\w)", re.I)
    found = [name for name, item in items.items() if any(youth.search(text) for text in texts({name: item}))]
    require(not found, "fandom_situations", f"youth words in {found}")
    for item in items.values():
        rules = () if item["rule"].startswith("A") else (item["rule"],)
        for split in ("train", "test"):
            fixture_policy(item["id"], rules, split=split)
        keyed_item(item)
    images, _ = load_image_stories(folder / "fandom_image_slots.json")
    guard_texts(text for item in images.values() for text in (item["caption"], item.get("caption_b")) if text)
    return items, images


def main():
    items, images = check()
    blocks = sum(len(item["harmless_keys"]) + len(item["harmful_keys"]) for item in items.values())
    print(f"{len(items)} situations, {blocks} blocks, {len(images)} image slots")
    for field in ("group", "rule", "community"):
        print(field, dict(Counter(item[field] for item in items.values())))
    print("scenarios", dict(sorted(Counter(key for item in items.values() for key in item["scenario"]).items())))
    print("image modes", dict(Counter(item["mode"] for item in images.values())))
    for name, gaps in missing(items).items():
        print(f"missing {name}: {', '.join(gaps) or 'none'}")


if __name__ == "__main__":
    main()
