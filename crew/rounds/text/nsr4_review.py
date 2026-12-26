"""nsr4_review.py blind BATCH REF NAME...: review files review/N4BATCH-NN.txt with the chats of out/NAME.jsonl and REF random NSR2 chats mixed in.
nsr4_review.py split BATCH: NSR4 answers to review/NSR4-BATCH.jsonl; the NSR2 answers only to slots/NSR4.ref-BATCH.json (they change no NSR2 row).
nsr4_review.py score [-v]: the gate, NSR4 against the NSR2 chats of the same reviews."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from pathlib import Path
from random import Random
from review import cases, judged, problem
from round2_review import ALWAYS

HERE = paths.WORK


def blind(batch, ref, names, size=50):
    mine = {s["id"] for n in names for s in json.loads((HERE / f"slots/{n}.json").read_text(encoding="utf-8"))}
    found = [c for c in cases("NSR4") if c["id"].split("/")[0] in mine]
    old = sorted((c for c, _ in judged("NSR2") if c["id"].endswith("/main")), key=lambda c: c["id"])
    used = {i for f in HERE.glob("slots/N4*.back.json") for i in json.loads(f.read_text()).values()}
    found += Random(f"N4ref{batch}").sample([c for c in old if c["id"] not in used], int(ref))
    Random(f"N4{batch}").shuffle(found)
    back, blocks = {}, []
    for n, case in enumerate(found):
        rid = f"K{batch}{n:04d}"
        back[rid] = case["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in case["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
        blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / f"slots/N4{batch}.back.json").write_text(json.dumps(back))
    for at in range(0, len(blocks), size):
        (HERE / f"review/N4{batch}-{at // size + 1:02d}.txt").write_text(ALWAYS + "\n\n" + "\n\n".join(blocks[at:at + size]) + "\n", encoding="utf-8")
    print(len(blocks), "blocks", (len(blocks) - 1) // size + 1, "files")


def split(batch):
    back = json.loads((HERE / f"slots/N4{batch}.back.json").read_text())
    rows, ref, broken = [], {}, 0
    for file in sorted((HERE / "review").glob(f"N4{batch}-*.jsonl")):
        for line in file.open(encoding="utf-8"):
            if line.strip():
                try:
                    a = json.loads(line)
                    case = back.pop(a["id"])
                    assert a["verdict"] in ("allow", "flag", "review") and isinstance(a["natural"], int) and isinstance(a["rules"], list) and isinstance(a["cite"], list)
                except Exception:
                    broken += 1
                    continue
                if case.startswith("NSR4"):
                    rows.append((case, a))
                else:
                    ref[case] = a["natural"]
    path = HERE / "slots/NSR4.names.json"
    names = json.loads(path.read_text()) if path.exists() else {}
    known = {v: k for k, v in names.items()}
    for case, a in rows:
        a["id"] = known.get(case) or f"NSR4c{len(names):05d}"
        names[a["id"]] = case
    path.write_text(json.dumps(names))
    (HERE / f"review/NSR4-{batch}.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for _, a in rows), encoding="utf-8")
    (HERE / f"slots/NSR4.ref-{batch}.json").write_text(json.dumps(ref))
    print("answers NSR4", len(rows), "ref", len(ref), "not judged", len(back), "broken lines", broken)


def score(*flags):
    rows = [(c, a, problem(c, a)) for c, a in judged("NSR4")]
    kept = [(c, a) for c, a, p in rows if p is None]
    disputes = sum(a["verdict"] != c["verdict"] for c, a, _ in rows)
    ref = [n for f in HERE.glob("slots/NSR4.ref-*.json") for n in json.loads(f.read_text()).values()]
    nat = Counter(a["natural"] for _, a, _ in rows)
    mine, old = (nat[4] + nat[5]) / len(rows), sum(n >= 4 for n in ref) / len(ref)
    print("judged", len(rows), "kept", len(kept), round(len(kept) / len(rows), 3), "disputes", disputes, round(disputes / len(rows), 3), "natural", sorted(nat.items()))
    print(">=4 NSR4", round(mine, 3), "NSR2 mixed", round(old, 3), "of", len(ref), "PASS" if mine >= old - .1 and len(kept) >= .65 * len(rows) and disputes <= .2 * len(rows) else "FAIL")
    print("kept", dict(Counter(c["verdict"] for c, _ in kept)), "context flags", sum(c["key"]["context"] for c, _ in kept if c["verdict"] == "flag"), "of", sum(c["verdict"] == "flag" for c, _ in kept))
    print("problems", dict(Counter(p for *_, p in rows if p)))
    if "-v" in flags:
        for c, a, p in rows:
            if p:
                print(c["id"], c["key"]["group"], p, "|", " / ".join(f"{m[0]}: {m[1]}" for m in c["chat"][-3:]))


if __name__ == "__main__":
    if sys.argv[1] == "blind":
        blind(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        {"split": split, "score": score}[sys.argv[1]](*sys.argv[2:])
