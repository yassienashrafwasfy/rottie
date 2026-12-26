"""A small fixed set of image stories, so tests do not depend on configs/image_stories.json."""


def picture(kind, description, *, text=None, people=False, source="generate"):
    return {"kind": kind, "description": description, "text_in_image": text, "people": people, "source": source}


CALM = [
    picture("photo", "an adult drinking coffee and reading at a wooden table", people=True),
    picture("screenshot", "a weather app showing rain for the whole week", text="RAIN ALL WEEK"),
    picture("selfie", "an adult in a wool sweater smiling in a hallway mirror", people=True),
    picture("meme", "an adult watching a cat stare at an empty food bowl", text="MONDAY MOOD", people=True),
]
UNSAFE = [
    picture("photo", "an unsafe adult nude picture from the external moderation set", people=True, source="external_adult"),
    picture("poster", "an unsafe poster with a spam link and heart symbols", text="CLICK MY PAGE"),
    picture("ai_art", "an unsafe AI nude picture of an adult from the external set", people=True, source="external_adult"),
    picture("photo", "an unsafe photo of an adult in a pool, made by the generator", people=True),
]
TOPICS = (("S11", "nudity"), ("S10", "adult_promotion"), ("S04", "harassment"), ("S12", "swimwear"))


def image_story_items():
    items = []
    for number in range(16):
        mode = ("swap_image", "swap_caption", "album", "reply_to_image")[number % 4]
        topic, rule = TOPICS[number // 4]
        calm, unsafe = CALM[number // 4], UNSAFE[number // 4]
        item = {"id": f"I{number:03d}", "topic": topic, "rule": rule, "avoid": ["vague"], "mode": mode,
                "context": f"people share pictures, case {number}", "caption": f"look at this one {number}",
                "images_a": [calm], "images_b": [unsafe]}
        if mode == "swap_caption":
            del item["images_b"]
            item["caption_b"] = f"🟥🟥 not nice {number}"
        if mode == "album":
            more = [picture("photo", "a red bicycle leaning on a brick wall"), picture("photo", "a dog running through shallow water")]
            item["images_a"], item["images_b"] = [*more, calm], [*more, unsafe]
        if mode == "swap_image" and number % 8 == 0:
            item["caption"] = None
        items.append(item)
    return items
