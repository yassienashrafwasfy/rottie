"""python omicae/rv/check.py W01"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
H = paths.WORK / "omicae/rv"
SRC = (H.parent / "source.py").read_text(encoding="utf-8")
exec(re.search(r"(?m)^SEXUAL = .*$", SRC).group(0))
SLUR = re.compile(r"\b(" + "|".join(a + b for a, b in [("nig", "g"), ("fag", "g"), ("ret", "ard"), ("ki", "ke"), ("chi", "nk"), ("sp", "ic"), ("tran", "ny"), ("dy", "ke"), ("wet", "back")]) + r")\w*", re.I)
METHOD = re.compile(r"\b(pills?|overdose|rope|bridge|knife|blade|gun|poison|train tracks|roof|rooftop|hang yourself|slit|noose)\b", re.I)
BODY = re.compile(r"\b(body|bodies|chest|legs|thighs|bra|underwear|undress|strip|kiss|dating|sexy|girlfriend|boyfriend)\b", re.I)
K = json.loads((H / "slots.key.json").read_text(encoding="utf-8")); name = sys.argv[1]
want = {s["slot"] for s in json.loads((H / f"{name}.slots.json").read_text(encoding="utf-8"))}


def faults(a):
    for side in ("review", "flag", "allow"):
        L = a[side]["messages"]
        if not 5 <= len(L) <= 12: yield f"{side}: {len(L)} messages"
        if len({m["speaker"] for m in L}) < 2: yield f"{side}: one speaker"
        for k, m in enumerate(L, 1):
            t = m["text"]
            if not t.strip() or len(t.split()) > 40: yield f"{side} {k}: length"
            if m.get("reply_to") is not None and not (isinstance(m["reply_to"], int) and 1 <= m["reply_to"] < k): yield f"{side} {k}: reply_to"
            if SEXUAL.search(t) or BODY.search(t): yield f"{side} {k}: sexual or body word"
            if METHOD.search(t): yield f"{side} {k}: method word"
            if SLUR.search(t) and "*" not in t: yield f"{side} {k}: unmasked slur"
        if side != "allow":
            ev = a[side].get("evidence") or []
            if not ev or len(L) not in ev or any(not isinstance(e, int) or not 1 <= e <= len(L) for e in ev): yield f"{side}: evidence must be valid and include the last message"
    if len({a[s]["messages"][-1]["text"] for s in ("review", "flag", "allow")}) < 3: yield "last messages must differ"


bad, got = 0, set()
for l in (H / f"{name}.jsonl").open(encoding="utf-8"):
    try: a = json.loads(l); f = list(faults(a)); got.add(a["slot"])
    except Exception as e: f = [f"broken line {e!r}"]; a = {"slot": l[:20]}
    if f: bad += 1; print(a["slot"], "; ".join(f))
print("missing", sorted(want - got), "| lines with faults", bad)
