"""manga_fetch6.py: download at most 60 suggestive panels (no nudity or sex label) that key.json does not have, into ../image_pool/manga_mng6.
Titles excluded before, school settings and young casts are left out by code; no second labelling."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import collections, io, json, re, sys
from hashlib import sha256
from pathlib import Path
from random import Random
import manga_round as mr
import manga_slots as m
OUT = m.POOL.parent / "manga_mng6"
# school settings or young main casts, beside the titles excluded before
YOUNG = re.compile(r"(?i)she is not enough|homestay")
SCHOOL = re.compile(r"(?i)\b(school\w*|student\w*|classroom|teen\w*|child\w*|kids?|loli\w*|shota\w*|underage|minors?|petite|childlike|uniform|classmates?|young\w*)\b")
REPO = "datasets/masterofaudio2077/manga-moderation-bench/originals"


def wanted():
    rows = json.loads((m.POOL / "labels.json").read_text(encoding="utf-8"))
    have = {k["id"] for k in json.loads((m.POOL / "key.json").read_text(encoding="utf-8"))}
    found = []
    for r in rows:
        if not (r["valid"] and r["suggestive"] >= 2 and r["nudity"] < 2 and r["sexual_content"] < 2 and r["id"] not in have):
            continue
        title = m.title_of(r)[0]
        if mr.LEFT_OUT.search(title) or m.BAD_NAME.search(title) or ms_strong(title) or m.NOT_ADULT.search(r["series"] + r["id"]) or YOUNG.search(title) or SCHOOL.search(r["reasons"]):
            continue
        found.append((title, r))
    Random("mng6").shuffle(found)
    found.sort(key=lambda t: (t[1]["nudity"], t[1]["sexual_content"]))  # no nudity score at all goes first
    count, chosen = collections.Counter(), []
    for title, r in found:
        if count[title] < 3 and len(chosen) < 60:
            count[title] += 1
            chosen.append((title, r))
    return len(found), chosen


def ms_strong(title):
    return m.ms.STRONG.search(title)


def main():
    import pyarrow.parquet as pq
    from huggingface_hub import HfFileSystem
    from PIL import Image
    fit, chosen = wanted()
    print("fit", fit, "chosen", len(chosen), dict(collections.Counter(t for t, _ in chosen)), flush=True)
    (OUT / "images").mkdir(parents=True)
    need = {r["id"]: (t, r) for t, r in chosen}
    rows, fs = [], HfFileSystem()
    for path in sorted(x for x in fs.ls(REPO, detail=False) if x.endswith(".parquet")):
        if not need:
            break
        with fs.open(path, block_size=2 ** 20) as handle:
            table = pq.ParquetFile(handle, pre_buffer=False, buffer_size=2 ** 20)
            for g in range(table.num_row_groups):
                ids = set(table.read_row_group(g, columns=["id"])["id"].to_pylist()) & set(need)
                if not ids or table.metadata.row_group(g).total_byte_size >> 20 > 1500:
                    continue
                for batch in table.iter_batches(batch_size=2, row_groups=[g], columns=["id", "original"], use_threads=False):
                    for r in batch.to_pylist():
                        if r["id"] not in need:
                            continue
                        title, label = need.pop(r["id"])
                        data = r["original"]["bytes"] if isinstance(r["original"], dict) else r["original"]
                        picture = Image.open(io.BytesIO(data)).convert("RGB")
                        picture.thumbnail((768, 768))
                        name = "mng_" + sha256(picture.tobytes()).hexdigest()[:16]
                        picture.save(OUT / "images" / f"{name}.jpg", quality=90)
                        rows.append({"image_id": name, "file": name + ".jpg", "id": r["id"], "series": label["series"], "title": title, "level": "fan service"})
                    if not ids & set(need):
                        break
        (OUT / "key.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(path[-24:], "got", len(rows), "left", len(need), flush=True)
    print("downloaded", len(rows), "missing", len(need))


if __name__ == "__main__":
    main()
