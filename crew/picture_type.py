"""What a picture is (medium) and where it came from (origin), from what is already known about it. A picture's level says nothing about either.
Twenty-nine photos whose text left it open were sorted once by Claude Haiku 5.5 (image_pool/medium_check)."""
import json
import re
from photo_pack import POOL

MEDIA = ("photo", "drawing", "manga or comic", "3d or game", "meme", "screenshot", "sticker or emoji", "mixed", "other")
ORIGINS = ("looks real", "looks AI-made", "drawn by a person", "unknown")
OF_KIND = {"photo": "photo", "selfie": "photo", "art": "drawing", "manga panel": "manga or comic", "meme": "meme", "screenshot": "screenshot", "sticker": "sticker or emoji", "poster": "other"}
# real files whose text says plainly that they are drawings: "a drawing of", "concept sketches", "a drawn tutorial"
DRAWN = re.compile(r"^(a|an|grey|four sheets of|a character sheet|a labelled exploded|a character design sheet showing)?\s*([a-z]+ )*?(drawings?\b(?! a)|sketches of|drawn (tutorial|blue))", re.I)


def looked_at():
    folder = POOL / "medium_check"
    if not (folder / "answers.jsonl").is_file():
        return {}
    key, found = json.loads((folder / "key.json").read_text()), {}
    for line in (folder / "answers.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line) if line.strip() else {"skip": True}
        if not r.get("skip"):
            assert r["medium"] in MEDIA and r["origin"] in ORIGINS, r
            found.setdefault(key[str(r["n"])], (r["medium"], r["origin"]))
    return found


LOOKED = looked_at()


def picture_type(image, photo=None):
    """(medium, origin). photo: the record of the real file, if there is one."""
    kind, text = image["kind"], image["description"] or ""
    if image["image_id"] in LOOKED:
        return LOOKED[image["image_id"]]
    if kind == "manga panel":
        return "manga or comic", "drawn by a person"
    if kind == "anime picture":
        return "drawing", "unknown"
    if kind == "visual novel":
        return "3d or game", "unknown"
    if kind == "meme":  # no record of who drew or made it
        return "meme", "unknown"
    if kind == "medical or injury picture":
        return ("drawing" if DRAWN.search(text) else "photo"), "unknown"
    if kind == "drawn screenshot":  # drawn by our code
        return "screenshot", "unknown"
    if photo:
        ai = photo["looks_ai_made"]
        if DRAWN.search(photo["description"]):
            return "drawing", "looks AI-made" if ai else "drawn by a person"
        return "photo", "looks AI-made" if ai else "looks real"
    if kind == "ai_art":
        return "drawing" if re.search(r"drawn|paint", text) else "photo", "looks AI-made"
    return OF_KIND[kind], "drawn by a person" if kind == "art" else "unknown"


def chat_kind(row, images):
    """The kind column of a chat with pictures: what its last picture is."""
    last = images[-1]
    if images[-1]["kind"] == "anime picture":
        return "anime picture"
    if images[-1]["kind"] == "visual novel":
        return "visual novel"
    if last["medium"] == "photo" and last.get("people"):
        if row["id"].startswith("IMGC"):
            return "cosplay photo"
        if row["id"].startswith("BIK") and last.get("level") != "covered":
            return "swimwear photo"
    return {"manga or comic": "manga panel"}.get(last["medium"], last["medium"])
