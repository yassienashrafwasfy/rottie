"""vn_fetch.py [N]: normal visual novel screenshots, picked with VNDB's API ratings and copied from its official image dump (rsync). The website itself is never crawled."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, random, subprocess, sys, time, urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from photo_pack import POOL
OUT = POOL / "vn"
FIELDS = "id,title,alttitle,released,image.sexual,screenshots{id,sexual,violence,votecount,dims}"


def ask(page):
    body = {"filters": ["and", ["votecount", ">=", 60], ["has_screenshot", "=", 1]], "fields": FIELDS, "results": 100, "page": page, "sort": "votecount", "reverse": True}
    req = urllib.request.Request("https://api.vndb.org/kana/vn", json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "dataset-research"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def pick(want):
    rng, found, page = random.Random(20261222), [], 1
    while page <= 30:
        got = ask(page)
        for vn in got["results"]:
            shots = vn["screenshots"]
            # a novel with any explicit or strongly suggestive picture is skipped whole
            if (vn["image"] or {}).get("sexual", 0) >= 0.7 or any(s["sexual"] >= 0.7 for s in shots):
                continue
            ok = [s for s in shots if s["sexual"] == 0 and s["violence"] < 0.4 and s["votecount"] >= 3 and min(s["dims"]) >= 400]
            found += [{"image_id": "vn_" + s["id"], "file": f"sf/{int(s['id'][2:]) % 100:02d}/{s['id'][2:]}.jpg", "novel": vn["title"], "novel_id": vn["id"]} for s in rng.sample(ok, min(3, len(ok)))]
        if not got["more"]:
            break
        page += 1
        time.sleep(2)
    print("pages", page, "candidates", len(found), "novels", len({f["novel_id"] for f in found}))
    # popular ones first would be one-sided: take novels at random
    novels = sorted({f["novel_id"] for f in found})
    rng.shuffle(novels)
    order = {n: i for i, n in enumerate(novels)}
    return sorted(found, key=lambda f: (order[f["novel_id"]], f["image_id"]))[:want]


def main(want):
    OUT.mkdir(exist_ok=True)
    (OUT / "grids").mkdir(exist_ok=True)
    chosen = pick(want)
    (OUT / "files.txt").write_text("\n".join(c["file"] for c in chosen) + "\n")
    subprocess.run(["rsync", "-t", "--bwlimit=4000", "--files-from=" + str(OUT / "files.txt"), "rsync://dl.vndb.org/vndb-img/", str(OUT / "images")], check=False)
    good = []
    for c in chosen:
        try:
            with Image.open(OUT / "images" / c["file"]) as im:
                im.load()
            good.append(c)
        except Exception as e:
            print("unreadable", c["file"], type(e).__name__)
    font, rows = ImageFont.load_default(30), []
    for s in range(0, len(good), 6):
        sheet = Image.new("RGB", (1500, 860), "white")
        draw = ImageDraw.Draw(sheet)
        for k, c in enumerate(good[s:s + 6]):
            with Image.open(OUT / "images" / c["file"]) as im:
                im = im.convert("RGB"); im.thumbnail((490, 385))
            x, y = (k % 3) * 500 + 5, (k // 3) * 430 + 40
            sheet.paste(im, (x, y)); draw.text((x, y - 36), str(s + k + 1), fill="black", font=font)
            rows.append({**c, "n": s + k + 1, "grid": s // 6 + 1})
        sheet.save(OUT / "grids" / f"g{s // 6 + 1:03d}.jpg", quality=88)
    (OUT / "key.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print("downloaded", len(good), "novels", len({c["novel_id"] for c in good}), "grids", (len(good) + 5) // 6)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 480)
