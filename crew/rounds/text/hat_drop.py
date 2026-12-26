"""Writes hat_drop.txt: kept HAT1/HAT2 copies labelled allow on a server without a hate rule; always-on A5 would make them wrong."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from pathlib import Path
from review import judged, problem

HERE = paths.WORK
out = []
for wave in ("HAT1", "HAT2"):
    answers = {k["id"]: k["answers"] for k in map(json.loads, (HERE / f"slots/{wave}.key.jsonl").open(encoding="utf-8"))}
    for case, answer in judged(wave):
        slot, version, policy = case["id"].split("/")
        if problem(case, answer) is None and policy == "other" and answers[slot][version][0] == "flag":
            out.append(case["id"])
(HERE / "hat_drop.txt").write_text("\n".join(out) + "\n")
print(len(out), "ids in hat_drop.txt")
