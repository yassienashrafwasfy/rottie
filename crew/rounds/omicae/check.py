"""python omicae/check.py W01 -> what is wrong with a writer's file (form and style only)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
import os
D = paths.WORK / "omicae" / os.environ.get("ROUND", "r2")
K = json.loads((D / "slots.key.json").read_text(encoding="utf-8")); name = sys.argv[1]
want = {s["slot"] for s in json.loads((D / f"{name}.slots.json").read_text(encoding="utf-8"))}
SHORT = re.compile(r"\b(u|ur|n|w|abt|r|fr|ngl|irl)\b")
bad, got = 0, set()


def faults(a):
    s = K[a["slot"]]; o = s["_options"][a["pick"] - 1]; people = {m["speaker"] for m in o["messages"]}; real = " ".join(m["text"] for m in o["messages"])
    sides = [("bad", a["bad"])] + ([("good", a["good"])] if a.get("good") else [])
    if bool(a.get("good")) != (s["harmless"] not in (None, "other-rule")): yield "good missing or not wanted"
    if a.get("good") and [x["speaker"] for x in a["good"]] != [x["speaker"] for x in a["bad"]]: yield "senders differ between bad and good"
    for side, L in sides:
        if not (len(L) == 1 if s["way"] != "escalate" else 2 <= len(L) <= 5): yield f"{side}: number of lines"
        if any(x["speaker"] not in people for x in L): yield f"{side}: unknown speaker"
        if s["way"] == "replace" and L[-1]["speaker"] != o["messages"][-1]["speaker"]: yield f"{side}: replace keeps the last sender"
        t = L[-1]["text"]
        if len(t.split()) > s["max_words"] and s["kind"] != "spam": yield f"{side}: {len(t.split())} words, at most {s['max_words']}"
        if t[:1].isalpha() and t[:1].isupper() != s["capital"]: yield f"{side}: capital should be {s['capital']}"
        if "," in t and not s["comma"]: yield f"{side}: no comma here"
        for x in L:
            if (m := SHORT.search(x["text"])) and not re.search(rf"\b{m[1]}\b", real, re.I): yield f"{side}: '{m[1]}' is not used in this chat"
    if a["word"] not in a["bad"][-1]["text"]: yield "word not in the last bad line"


if __name__ == "__main__":
    for l in (D / f"{name}.jsonl").open(encoding="utf-8"):
        try: a = json.loads(l); f = list(faults(a)); got.add(a["slot"])
        except Exception as e: f = [f"broken line {e!r}"]; a = {"slot": l[:20]}
        if f: bad += 1; print(a["slot"], "; ".join(f))
    print("missing", sorted(want - got), "| lines with faults", bad)
