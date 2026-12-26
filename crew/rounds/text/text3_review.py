"""text3_review.py blind: one shuffled review set (review/TXT1-NN.txt) for AFT1, NSR1 and ORD1, so the judge cannot tell the kind.
text3_review.py split: put the judge's answers back into review/{wave}-01.jsonl, so review.py and collect.py work unchanged."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
from random import Random
import review

HERE = paths.WORK
WAVES = ("AFT1", "NSR1", "ORD1")

def blind(size=40):
    blocks, head = [], None
    for wave in WAVES:
        review.blind(wave, size=10_000)
        file = HERE / f"review/{wave}-01.txt"
        head, *found = file.read_text(encoding="utf-8").strip().split("\n\n")
        blocks += found
        file.unlink()  # only the mixed set is read
    Random("TXT1").shuffle(blocks)
    back = {}
    for n, block in enumerate(blocks):
        old = re.match(r"### (\S+)", block)[1]
        back[f"TXT1c{n:05d}"] = old
        blocks[n] = block.replace(old, f"TXT1c{n:05d}", 1)
    (HERE / "slots/TXT1.names.json").write_text(json.dumps(back))
    for at in range(0, len(blocks), size):
        (HERE / f"review/TXT1-{at // size + 1:02d}.txt").write_text("\n\n".join([head, *blocks[at:at + size]]) + "\n", encoding="utf-8")
    print(len(blocks), "blocks")

def split():
    back = json.loads((HERE / "slots/TXT1.names.json").read_text())
    found = {w: [] for w in WAVES}
    for file in sorted((HERE / "review").glob("TXT1-*.jsonl")):
        for line in file.open(encoding="utf-8"):
            if line.strip():
                a = json.loads(line)
                a["id"] = back.pop(a["id"])
                found[a["id"].split("c")[0]].append(a)
    for wave, rows in found.items():
        (HERE / f"review/{wave}-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in rows), encoding="utf-8")
    print("answers", {w: len(r) for w, r in found.items()}, "not judged", len(back))

if __name__ == "__main__":
    {"blind": blind, "split": split}[sys.argv[1]]()
