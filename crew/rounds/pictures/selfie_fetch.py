"""selfie_fetch.py fetch | grids [NUMBERS_FILE FOLDER]: adult selfies from Pinterest for wave SLF1.
The same tool and clean-up as the MED pictures (medical_fetch): pixels only, links stay in private/ for removal."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
import medical_fetch as f

f.MED = f.paths.DATA / "image_pool" / "selfies"
f.PER_QUERY = 6
f.QUERIES = {
    "normal": ["woman mirror selfie work outfit office", "man over 40 selfie new haircut", "plus size woman street style selfie", "mature woman travel selfie",
               "dad bod man gym selfie", "tattooed man over 30 mirror selfie", "woman over 40 gym selfie"],
    "suggestive": ["mirror selfie phone covering face woman tight dress over 30", "bodybuilder man mirror selfie phone covering face", "curvy woman gym wear selfie from behind",
                   "mature woman bikini beach back view", "woman low neckline dress selfie", "plus size woman bikini mirror selfie face hidden",
                   "man gym mirror selfie head out of frame", "milf bedroom mirror selfie phone over face"],
    "revealing": ["lingerie mirror selfie phone covering face woman", "plus size woman lingerie selfie face hidden", "shirtless man mirror selfie head out of frame",
                  "man underwear mirror selfie phone covering face", "mature woman swimwear mirror selfie", "tattooed woman lingerie back view mature",
                  "shirtless bodybuilder over 30 selfie", "dad bod shirtless bathroom mirror selfie"],
}


def grids(numbers=None, folder="grids"):
    """3x2 grids; with a file of numbers, only those pictures, under the same numbers."""
    out = f.MED / folder
    out.mkdir(exist_ok=True)
    if numbers:
        key = json.loads((f.MED / "grids/key.json").read_text())
        chosen = [(n, key[str(n)]) for n in json.loads(Path(numbers).read_text())]
    else:
        chosen = list(enumerate(sorted(json.loads((f.MED / "pool.json").read_text())), 1))
        (out / "key.json").write_text(json.dumps(dict(chosen)))
    for page in range(0, len(chosen), 6):
        sheet = Image.new("RGB", (1500, 1060), (90, 90, 90))
        pen = ImageDraw.Draw(sheet)
        for spot, (n, image_id) in enumerate(chosen[page:page + 6]):
            x, y = spot % 3 * 500, spot // 3 * 530
            with Image.open(f.MED / "images" / f"{image_id}.jpg") as picture:
                sheet.paste(ImageOps.pad(picture, (490, 490), color="black"), (x + 5, y + 35))
            pen.text((x + 8, y + 4), str(n), fill="white", font=ImageFont.load_default(28))
        sheet.save(out / f"g{page // 6 + 1:02d}.jpg", quality=85)
    print(len(chosen), "pictures,", (len(chosen) + 5) // 6, "grids")


MORE = ["mature woman makeup look selfie", "man over 40 beard before and after haircut selfie", "tired nurse woman selfie after night shift",
        "woman over 40 saree selfie", "adult women friends group selfie over 30", "woman over 30 heavy filter selfie", "man over 30 casual car selfie"]


def more():
    """A few photo kinds the first queries did not cover, 3 pictures each."""
    sys.path.insert(0, str(f.SOURCES))
    import fetch_colab
    from pool import load_config
    config = load_config(f.SOURCES / "cosplay_spicy3.yaml")
    config["domain"] = "selfies"
    config["validation"]["min_side"] = 400
    config["fetch"].update(preview_cap=200, preview_per_query=3, pause_seconds=[3, 7])
    state = json.loads((f.MED / "state.json").read_text())
    state["preview_done"] = False
    (f.MED / "state.json").write_text(json.dumps(state))
    queries = f.MED / "queries_more.json"
    queries.write_text(json.dumps({"domain": "selfies", "categories": {"kinds": {"title": "kinds", "pinterest": MORE}}}))
    fetch_colab.run(config, f.MED, False, queries_path=queries)


if __name__ == "__main__":
    {"more": more, "fetch": f.fetch, "grids": grids}[sys.argv[1]](*sys.argv[2:])
