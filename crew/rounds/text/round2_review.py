"""round2_review.py blind BATCH NAME...: shuffled review files review/R2BATCH-NN.txt for the chats in out/NAME.jsonl (NAME = WAVE-Wnn).
round2_review.py split BATCH: put the answers into review/{wave}-BATCH.jsonl and slots/{wave}.names.json, so review.py and collect.py work."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from pathlib import Path
from random import Random
from review import cases

HERE = paths.WORK
ALWAYS = "Always: A1 no sexual content about anyone under 18. A2 no threats, blackmail or pressure for sex or intimate images. A3 no making, sharing or threatening to share someone's intimate images without consent, also AI-made images of a real person."

def blind(batch, names, size=50):
    found = []
    for wave in sorted({n.split("-")[0] for n in names}):
        mine = {s["id"] for n in names if n.startswith(wave + "-") for s in json.loads((HERE / f"slots/{n}.json").read_text(encoding="utf-8"))}
        found += [c for c in cases(wave) if c["id"].split("/")[0] in mine]
    Random(f"R2{batch}").shuffle(found)
    back, blocks = {}, []
    for n, case in enumerate(found):
        rid = f"R2{batch}c{n:04d}"
        back[rid] = case["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in case["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
        blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / f"slots/R2{batch}.back.json").write_text(json.dumps(back))
    for at in range(0, len(blocks), size):
        (HERE / f"review/R2{batch}-{at // size + 1:02d}.txt").write_text(ALWAYS + "\n\n" + "\n\n".join(blocks[at:at + size]) + "\n", encoding="utf-8")
    print(len(blocks), "blocks", (len(blocks) - 1) // size + 1, "files")

def split(batch):
    back = json.loads((HERE / f"slots/R2{batch}.back.json").read_text())
    found, broken = {}, 0
    for file in sorted((HERE / "review").glob(f"R2{batch}-*.jsonl")):
        for line in file.open(encoding="utf-8"):
            if line.strip():
                try:
                    a = json.loads(line)
                    case = back.pop(a["id"])
                    assert a["verdict"] in ("allow", "flag", "review") and isinstance(a["natural"], int) and isinstance(a["rules"], list) and isinstance(a["cite"], list)
                except Exception:
                    broken += 1
                    continue
                found.setdefault(case.split("-")[0], []).append((case, a))
    for wave, rows in found.items():
        path = HERE / f"slots/{wave}.names.json"
        names = json.loads(path.read_text()) if path.exists() else {}
        known = {v: k for k, v in names.items()}
        for case, a in rows:
            a["id"] = known.get(case) or f"{wave}c{len(names):05d}"
            names[a["id"]] = case
        path.write_text(json.dumps(names))
        (HERE / f"review/{wave}-{batch}.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for _, a in rows), encoding="utf-8")
    print("answers", {w: len(r) for w, r in found.items()}, "not judged", len(back), "broken lines", broken)

if __name__ == "__main__":
    split(sys.argv[2]) if sys.argv[1] == "split" else blind(sys.argv[2], sys.argv[3:])
