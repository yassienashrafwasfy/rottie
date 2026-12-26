"""Writes the form review.judged() reads for HRM2S and the final kept lists: one chat per situation, natural 4-5, allow."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from hrm_compare import HERE, read, lines
from review import cases
back = json.loads(read("slots/HRMCMP.back.json"))
got = {}
for f in ("1x", "1y", "2x", "2y"):
    for a in lines(f"review/HRMCMP{f}.jsonl"):
        if back[a["id"]].startswith("HRM2S-"):
            got.setdefault(back[a["id"]], []).append(a)
worst = {k: min(v, key=lambda a: (a["verdict"] == "allow", a["natural"])) for k, v in got.items()}
(HERE / "slots/HRM2S.names.json").write_text(json.dumps({a["id"]: k for k, a in worst.items()}))
(HERE / "review/HRM2S-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in worst.values()), encoding="utf-8")
sonnet = sorted(k for k, a in worst.items() if a["verdict"] == "allow" and a["natural"] >= 4)
(HERE / "slots/HRM2S.kept.json").write_text(json.dumps(sonnet))
done = {k.replace("HRM2S-", "HRM2-") for k in sonnet}
haiku = [k for k in json.loads(read("slots/HRM2.kept.json")) if k not in done]
(HERE / "slots/HRM2.kept.json").write_text(json.dumps(haiku))
total, sits = 0, []
for w in ("HRM1", "HRM2", "HRM2S", "HRM3"):
    kept = set(json.loads(read(f"slots/{w}.kept.json")))
    rows = [c for c in cases(w) if c["id"] in kept]
    assert len(rows) == len(kept)
    total += len(rows)
    sits += [c["key"]["situation"] for c in rows]
    print(w, len(rows))
print("total", total, "different situations", len(set(sits)))
