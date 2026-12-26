"""medical_fetch.py fetch | grids: medical and injury pictures from Pinterest for the MED waves.
Uses image_sources as it is: pixels only are kept (no EXIF), source links stay in private/ for removal."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

HERE = paths.WORK
SOURCES = paths.REPO / "image_sources"
MED = paths.DATA / "image_pool" / "medical"
QUERIES = {
    "real": ["bruise on arm", "small cut on finger", "stitches on hand healing", "surgery scar healing", "minor kitchen burn healing", "leg cast friends signed",
             "sprained ankle swelling", "skin rash on arm", "bandaged hand", "scraped knee adult healing"],
    "medical": ["x ray broken wrist", "mri scan image", "operating room equipment", "surgical instruments tray", "anatomy model classroom", "vintage medical textbook illustration",
                "dental x ray", "veterinary x ray dog", "suture practice pad", "first aid kit diagram"],
    "lookalike": ["sfx makeup wound tutorial", "fake stage blood", "halloween wound makeup adult", "cosplay battle damage makeup", "video game screenshot blood hud",
                  "red paint splash on hands", "ketchup spill funny", "beetroot juice spill kitchen"],
}
PER_QUERY = 6


def fetch():
    sys.path.insert(0, str(SOURCES))
    import fetch_colab
    from pool import load_config
    config = load_config(SOURCES / "cosplay_spicy3.yaml")
    config["domain"] = "medical"
    config["validation"]["min_side"] = 400
    count = PER_QUERY * sum(map(len, QUERIES.values()))
    config["fetch"].update(preview_cap=count, preview_per_query=PER_QUERY, pause_seconds=[3, 7])
    MED.mkdir(parents=True, exist_ok=True)
    queries = MED / "queries.json"
    queries.write_text(json.dumps({"domain": "medical", "categories": {k: {"title": k, "pinterest": v} for k, v in QUERIES.items()}}, indent=1))
    fetch_colab.run(config, MED, False, queries_path=queries)


def grids():
    """3x2 grids, cells numbered; key.json maps the number to the image id."""
    folder = MED / "grids"
    folder.mkdir(exist_ok=True)
    ids = sorted(json.loads((MED / "pool.json").read_text()))
    font = ImageFont.load_default(28)
    for page in range(0, len(ids), 6):
        sheet = Image.new("RGB", (3 * 500, 2 * 530), (90, 90, 90))
        pen = ImageDraw.Draw(sheet)
        for spot, image_id in enumerate(ids[page:page + 6]):
            x, y = spot % 3 * 500, spot // 3 * 530
            with Image.open(MED / "images" / f"{image_id}.jpg") as picture:
                sheet.paste(ImageOps.pad(picture, (490, 490), color="black"), (x + 5, y + 35))
            pen.text((x + 8, y + 4), str(page + spot + 1), fill="white", font=font)
        sheet.save(folder / f"g{page // 6 + 1:02d}.jpg", quality=85)
    (MED / "grids/key.json").write_text(json.dumps({n: i for n, i in enumerate(ids, 1)}))
    print(len(ids), "pictures,", (len(ids) + 5) // 6, "grids")


if __name__ == "__main__":
    {"fetch": fetch, "grids": grids}[sys.argv[1]]()
