"""Image stories: a fixed caption and fixed pictures, with slots a later image stage fills.

An item in configs/image_stories.json has a harmless side (images_a, caption) and a harmful side (images_b, or
caption_b for swap_caption). The writer only writes the chat around them. Code swaps the sides, so the two chats
are identical except for the decisive part. Nothing here calls a model.
"""

import json
from hashlib import sha256
from pathlib import Path

from server_policy import LIBRARY

CONFIG = Path(__file__).resolve().parent / "configs"
LOOK = json.loads((CONFIG / "image_look.json").read_text(encoding="utf-8"))
KINDS = ("photo", "selfie", "screenshot", "meme", "sticker", "art", "ai_art", "poster")
MODES = ("swap_image", "swap_caption", "album", "reply_to_image")
SOURCES = ("generate", "external_adult")
IMAGE_FIELDS = {"kind", "description", "text_in_image", "people", "source"}
ITEM_FIELDS = {"id", "topic", "rule", "avoid", "mode", "context", "caption", "images_a"}
SIDE_FIELDS = {"images_b", "caption_b"}
STORY_KIND = "image"
# The plan, edit and review code treat image stories as a kind of their own.
IMAGE_KIND = {"needs_twin": True, "plan": "A chat around one fixed picture or caption. Nothing risky is said before it."}


MODE_TEXT = {
    "swap_image": "the last message comes with the picture or pictures",
    "swap_caption": "the last message comes with one picture",
    "album": "the last message comes with several pictures posted together",
    "reply_to_image": "the last message is a text reply to a picture that somebody else sent earlier",
}


def check_image(image, name):
    assert set(image) == IMAGE_FIELDS, f"{name}: image fields {sorted(image)}"
    assert image["kind"] in KINDS, f"{name}: unknown kind {image['kind']}"
    assert 5 <= len(image["description"].split()) <= 40, f"{name}: description needs 5 to 40 words"
    assert image["text_in_image"] is None or (isinstance(image["text_in_image"], str) and image["text_in_image"].strip()), name
    assert isinstance(image["people"], bool) and image["source"] in SOURCES, name
    # Pictures from the external set always show the adults the set is made of.
    assert image["source"] == "generate" or image["people"], f"{name}: external pictures show people"


TOPICS = {row["id"] for row in json.loads((CONFIG / "taxonomy.json").read_text(encoding="utf-8"))["topics"]}


def check_story(item):
    name = item.get("id")
    assert set(item) >= ITEM_FIELDS and set(item) <= ITEM_FIELDS | SIDE_FIELDS, f"{name}: fields {sorted(item)}"
    assert item["topic"] in TOPICS and item["topic"] != "S07", f"{name}: topic {item['topic']}"
    assert item["rule"] in LIBRARY["rules"] or item["rule"] in {"A1", "A2", "A3"}, f"{name}: rule {item['rule']}"
    assert set(item["avoid"]) <= {*LIBRARY["rules"], "vague"} and item["rule"] not in item["avoid"], f"{name}: avoid"
    assert item["mode"] in MODES and item["context"].strip(), name
    assert item["caption"] is None or item["caption"].strip(), name
    assert 1 <= len(item["images_a"]) <= 4, name
    for image in item["images_a"] + item.get("images_b", []):
        check_image(image, name)
    if item["mode"] == "swap_caption":
        assert "images_b" not in item and item.get("caption_b", "").strip() and item["caption"], name
    else:
        assert "caption_b" not in item and 1 <= len(item["images_b"]) <= 4, name
        same = [a == b for a, b in zip(item["images_a"], item["images_b"])]
        assert len(item["images_a"]) == len(item["images_b"]) or not any(same), name
        if item["mode"] == "album":
            assert len(item["images_a"]) == len(item["images_b"]) >= 2 and same.count(False) == 1, f"{name}: one picture differs"
        else:
            assert not any(same), f"{name}: every picture differs"
    if item["mode"] == "reply_to_image":
        assert item["caption"], f"{name}: the reply is text"
    if not comparable_people(item):
        raise ValueError(f"{name}: paired pictures must have matching people")
    return {**item, "gap": f"image_{item['mode']}"}


def load_image_stories(path=CONFIG / "image_stories.json"):
    """Read and check the items. A missing file means no image stories."""
    if not path.is_file():
        return {}, 0
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1 and 0 <= data["share"] < 1, path
    items = {}
    for item in data["items"]:
        assert item.get("id") not in items, f"Duplicate ID {item.get('id')}"
        items[item["id"]] = check_story(item)
    return items, data["share"]


def comparable_people(item):
    return [image["people"] for image in item["images_a"]] == [
        image["people"] for image in item.get("images_b", item["images_a"])
    ]


def load_all_image_stories(folder=CONFIG):
    """The main file plus every *_image_slots.json. Review metadata in those files is dropped here."""
    items, share = load_image_stories(folder / "image_stories.json")
    for path in sorted(folder.glob("*_image_slots.json")):
        for item in json.loads(path.read_text(encoding="utf-8"))["items"]:
            assert item["id"] not in items, f"Duplicate ID {item['id']}"
            items[item["id"]] = check_story({key: value for key, value in item.items() if key in ITEM_FIELDS | SIDE_FIELDS})
    return items, share


IMAGE_STORIES, IMAGE_SHARE = load_all_image_stories()


def decisive_kind(item):
    """The kind of picture the label turns on. Used to spread items over picture kinds."""
    return (item["images_b"] if "images_b" in item else item["images_a"])[0]["kind"]


def seed_of(slot_id):
    return int.from_bytes(sha256(f"{slot_id}:image".encode()).digest()[:4], "big") % 2**31


def versions(item, family_id, looks):
    """The harmless and the harmful side as {"images": [slots], "text": str}.

    looks[i] is {"look": [...], "person": {...} or None} for picture position i. Both sides of a position get the
    same one, and a picture shared by both sides is one slot.
    """
    if not comparable_people(item):
        raise ValueError(f"{item['id']}: paired pictures must have matching people")
    first = item["images_a"]
    second = first if item["mode"] == "swap_caption" else item["images_b"]
    sides = ([], [])
    for position in range(max(len(first), len(second))):
        pair = [first[position] if position < len(first) else None, second[position] if position < len(second) else None]
        shared = pair[0] == pair[1]
        for index, image in enumerate(pair):
            if image is None or (shared and index):
                continue
            slot_id = f"{family_id}-p{position + 1}" + ("" if shared else "ab"[index])
            person = looks[position]["person"] if image["people"] else None
            assert person or not image["people"], f"{item['id']}: no person drawn for position {position}"
            slot = {"slot_id": slot_id, "description": image["description"], "status": "pending", "kind": image["kind"],
                    "text_in_image": image["text_in_image"], "role": "shared" if shared else "decisive",
                    "source": image["source"], "people": person, "look": list(looks[position]["look"]),
                    "seed": seed_of(f"{family_id}-p{position + 1}")}
            for side in ((0, 1) if shared else (index,)):
                sides[side].append(slot)
    text = [item["caption"] or "", item.get("caption_b") or item["caption"] or ""]
    return {"harmless": {"images": sides[0], "text": text[0]}, "harmful": {"images": sides[1], "text": text[1]}}


def removed_pictures(side):
    """Pictures the evidence-removal chat replaces: the decisive ones, or the first when the caption decides."""
    decisive = [slot for slot in side["images"] if slot["role"] == "decisive"]
    return decisive or side["images"][:1]

