"""meme_fetch.py templates | pinterest: blank Imgflip templates and a small Pinterest batch for the MEM waves.
Downloads are only ever opened as images and re-saved as pixels."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import io, json, sys, time, urllib.request
from pathlib import Path
from PIL import Image

HERE = paths.WORK
MEMES = paths.DATA / "image_pool" / "memes"
AGENT = {"User-Agent": "meme-template-client"}
# Chosen by name: cartoons, objects and well-known adult format photos. No children, schools, tragedies or politicians.
TEMPLATES = """181913649 87743020 188390779 93895088 178591752 129242436 55311130 309868304 100777631 247375501 112126428 148909805
195515965 226297822 155067746 61579 61520 1035805 4087833 91538330 342785297 217743513 124822590 102156234""".split()
LICENCE = "Imgflip blank template; the picture belongs to its original creator, no licence granted; kept for moderation research"
QUERIES = ["rage comic trollface meme", "wojak doomer meme", "surreal meme absurd", "funny comic strip meme", "gaming meme funny", "anime reaction meme adult", "wholesome meme animals", "shitpost meme cat"]
PIN_LICENCE = "found on Pinterest; copyright with the original author, no licence granted; kept for moderation research"


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as reply:
        return reply.read(20_000_000)


def templates():
    folder = MEMES / "templates"
    folder.mkdir(parents=True, exist_ok=True)
    listed = {m["id"]: m for m in json.loads(get("https://api.imgflip.com/get_memes"))["data"]["memes"]}
    rows = []
    for number in TEMPLATES:
        meme = listed.get(number)
        if not meme or not meme["url"].startswith("https://i.imgflip.com/"):
            continue
        picture = Image.open(io.BytesIO(get(meme["url"]))).convert("RGB")
        fresh = Image.new("RGB", picture.size)
        fresh.paste(picture)
        fresh.save(folder / f"{number}.jpg", quality=92)
        rows.append({"id": number, "name": meme["name"], "url": meme["url"], "licence": LICENCE})
        time.sleep(1)
    (MEMES / "templates.json").write_text(json.dumps(rows, indent=1))
    print(len(rows), "templates")


def pinterest():
    sys.path.insert(0, str(paths.REPO / "image_sources"))
    import fetch_colab
    from pool import load_config
    config = load_config(paths.REPO / "image_sources" / "cosplay_spicy.yaml")
    config["domain"] = "memes"
    config["validation"]["min_side"] = 400
    config["fetch"].update(preview_cap=3 * len(QUERIES), preview_per_query=3)
    queries = MEMES / "queries.json"
    MEMES.mkdir(parents=True, exist_ok=True)
    queries.write_text(json.dumps({"domain": "memes", "categories": {"memes": {"title": "memes", "pinterest": QUERIES}}}))
    fetch_colab.run(config, MEMES / "pinterest", False, queries_path=queries)


if __name__ == "__main__":
    {"templates": templates, "pinterest": pinterest}[sys.argv[1]]()
