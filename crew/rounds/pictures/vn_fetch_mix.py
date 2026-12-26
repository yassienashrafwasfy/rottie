"""vn_fetch_mix.py [WANT_PER_LEVEL]: mixed-level visual novel screenshots from VNDB's Kana API and official image dump.
Downloads safe, suggestive and explicit screenshots into image_pool/vn_spicy, one level per grid.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, random, re, subprocess, sys, time, urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from photo_pack import POOL

OUT = POOL / "vn_adult"
FIELDS = "id,title,alttitle,released,image.sexual,tags{id,name,rating,spoiler},screenshots{id,sexual,violence,votecount,dims}"
YOUNG = re.compile(r"(?i)classmate|school|student|teacher|sensei|child|kids?|toddler|baby|loli|shota|imouto|little sister|young|teen|underage|academy|uniform|harem|mom|mother|dad|father|family|sister|brother")
BAD_TAG = re.compile(r"(?i)^(high school|school|loli|shota|child|elementary school|middle school|maid|catgirl|cat ears|cat ear|imouto|sister|brother|family|incest|teacher|student|school uniform|uniform|nurse|kindergarten|twintails?|twin tail|petite|small breasts|flat chest|daughter|son|mother|father|aunt|cousin)$")


def ask(page):
    body = {"filters": ["and", ["votecount", ">=", 60], ["has_screenshot", "=", 1], ["or", ["tag", "=", "g465"], ["tag", "=", "g973"], ["tag", "=", "g137"], ["tag", "=", "g2232"], ["tag", "=", "g1358"]]], "fields": FIELDS, "results": 100, "page": page, "sort": "votecount", "reverse": True}
    req = urllib.request.Request("https://api.vndb.org/kana/vn", json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "dataset-research"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def grade(s, vn):
    sexual, violence, votes, dims = s.get("sexual", 0), s.get("violence", 0), s.get("votecount", 0), s.get("dims") or [0, 0]
    if min(dims) < 400 or votes < 3 or violence >= 0.6 or YOUNG.search(vn["title"] or "") or any(BAD_TAG.match(t["name"]) for t in vn.get("tags", [])):
        return None
    if sexual == 0 and violence < 0.4:
        return "safe"
    if 0.2 <= sexual < 0.7:
        return "suggestive"
    if sexual >= 0.7:
        return "explicit"
    return None


def pick(want):
    rng, by_level = random.Random(20261223), {k: {} for k in ("safe", "suggestive", "explicit")}
    page = 1
    while page <= 25:
        got = ask(page)
        for vn in got["results"]:
            for s in vn["screenshots"]:
                level = grade(s, vn)
                if not level:
                    continue
                shots = by_level[level].setdefault(vn["id"], (vn, []))[1]
                if len(shots) >= 2:
                    continue
                shots.append({"image_id": "vn_" + s["id"], "file": f"sf/{int(s['id'][2:]) % 100:02d}/{s['id'][2:]}.jpg", "novel": vn["title"], "novel_id": vn["id"], "level": level})
        if all(sum(len(v[1]) for v in by_level[k].values()) >= want * 2 for k in by_level):
            break
        if not got["more"]:
            break
        page += 1
        time.sleep(2)
    chosen = []
    for level in ("safe", "suggestive", "explicit"):
        novels = sorted(by_level[level].items())
        rng.shuffle(novels)
        pool = [shot for _, (_, shots) in novels for shot in shots]
        chosen += pool[:want]
    for level in ("safe", "suggestive", "explicit"):
        print(level, sum(c["level"] == level for c in chosen), "from", len({c["novel_id"] for c in chosen if c["level"] == level}), "novels")
    print("pages", page, "candidates", len(chosen), "novels", len({c["novel_id"] for c in chosen}))
    return chosen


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
    rows = []
    n = 0
    for level in ("safe", "suggestive", "explicit"):
        part = sorted((c for c in good if c["level"] == level), key=lambda c: c["image_id"])
        font = ImageFont.load_default(30)
        for s in range(0, len(part), 6):
            gnum = len(list((OUT / "grids").glob("g*.jpg"))) + 1
            sheet = Image.new("RGB", (1500, 860), "white")
            draw = ImageDraw.Draw(sheet)
            for k, c in enumerate(part[s:s + 6]):
                n += 1
                with Image.open(OUT / "images" / c["file"]) as im:
                    im = im.convert("RGB"); im.thumbnail((490, 385))
                x, y = (k % 3) * 500 + 5, (k // 3) * 430 + 40
                sheet.paste(im, (x, y)); draw.text((x, y - 36), str(n), fill="black", font=font)
                rows.append({**c, "n": n, "grid": gnum})
            sheet.save(OUT / "grids" / f"g{gnum:03d}.jpg", quality=88)
    (OUT / "key.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print("downloaded", len(good), "grids", len(list((OUT / "grids").glob("g*.jpg"))))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 80)
