"""New selfie2 pictures: drop ones already in another pool, then 3x2 grids in grids3; with a numbers file, a second set."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import hashlib, json, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

HERE = paths.WORK
POOLS = paths.DATA / "image_pool"
S = POOLS / "selfies"


def ahash(path):
    with Image.open(path) as im:
        g = im.convert("L").resize((9, 8))
        px = list(g.getdata())
    return sum(1 << i for i, (r, c) in enumerate((r, c) for r in range(8) for c in range(8)) if px[r * 9 + c] > px[r * 9 + c + 1])


def sheets(chosen, out):
    out.mkdir(exist_ok=True)
    for page in range(0, len(chosen), 6):
        sheet = Image.new("RGB", (1500, 1060), (90, 90, 90))
        pen = ImageDraw.Draw(sheet)
        for spot, (n, image_id) in enumerate(chosen[page:page + 6]):
            x, y = spot % 3 * 500, spot // 3 * 530
            with Image.open(S / "images" / f"{image_id}.jpg") as picture:
                sheet.paste(ImageOps.pad(picture, (490, 490), color="black"), (x + 5, y + 35))
            pen.text((x + 8, y + 4), str(n), fill="white", font=ImageFont.load_default(28))
        sheet.save(out / f"g{page // 6 + 1:02d}.jpg", quality=85)
    print(len(chosen), "pictures,", (len(chosen) + 5) // 6, "grids")


if len(sys.argv) > 1:
    key = json.loads((S / "grids3/key.json").read_text())
    sheets([(n, key[str(n)]) for n in json.loads(Path(sys.argv[1]).read_text())], S / "grids4")
else:
    before = set(json.loads((S / "before_slf2.json").read_text()))
    new = sorted(set(json.loads((S / "pool.json").read_text())) - before)
    others = [(p, ahash(p)) for p in POOLS.rglob("*.jpg") if "images" in p.parts and "selfies" not in p.parts]
    others += [(S / "images" / f"{i}.jpg", ahash(S / "images" / f"{i}.jpg")) for i in before]
    seen, chosen, dup = [h for _, h in others], [], []
    for i in new:
        h = ahash(S / "images" / f"{i}.jpg")
        if any(bin(h ^ o).count("1") <= 6 for o in seen):
            dup.append(i)
        else:
            seen.append(h)
            chosen.append(i)
    (S / "dups_slf2.json").write_text(json.dumps(dup))
    print("duplicates of other pools", len(dup), "compared with", len(others))
    numbered = list(enumerate(chosen, 1))
    sheets(numbered, S / "grids3")
    (S / "grids3/key.json").write_text(json.dumps(dict(numbered)))
