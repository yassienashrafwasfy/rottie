"""python omicae/ev/check.py W01"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
H = paths.WORK / "omicae/ev"
SRC = (H.parent / "source.py").read_text(encoding="utf-8")
exec(re.search(r"(?m)^SEXUAL = .*$", SRC).group(0))
SLUR = re.compile(r"\b(" + "|".join(a + b for a, b in [("nig", "g"), ("fag", "g"), ("ret", "ard"), ("ki", "ke"), ("chi", "nk"), ("sp", "ic"), ("tran", "ny"), ("dy", "ke"), ("wet", "back")]) + r")\w*", re.I)
METHOD = re.compile(r"\b(pills?|overdose|rope|bridge|knife|blade|gun|poison|train tracks|roof|rooftop|hang yourself|slit|noose)\b", re.I)
BODY = re.compile(r"\b(body|bodies|chest|legs|thighs|bra|underwear|undress|strip|kiss|dating|sexy|girlfriend|boyfriend)\b", re.I)
LINK = re.compile(r"https?://\S+|\b\S+\.(?:com|net|org|io|gg|tv|me|co)\b", re.I)
K = json.loads((H / "slots.key.json").read_text(encoding="utf-8")); name = sys.argv[1]
want = {s["slot"] for s in json.loads((H / f"{name}.slots.json").read_text(encoding="utf-8"))}
FIELD = {"edit_hide": "edited_from", "edit_swap": "edited_from", "delete": "deleted", "forward": "forwarded", "poll": "type", "voice": "type", "file": "type", "preview": "type"}
TYPE = {"poll": "poll", "voice": "voice", "file": "file", "preview": "link_preview"}


def faults(a):
    s = K[a["slot"]]; t = s["type"]
    for side in ("flag", "allow"):
        L = a[side]["messages"]; tg = a[side].get("target")
        if not isinstance(tg, int) or not 1 <= tg <= len(L): yield f"{side}: target"; continue
        if not 5 <= len(L) <= 12: yield f"{side}: {len(L)} messages"
        if len({m["speaker"] for m in L}) < 2: yield f"{side}: one speaker"
        if t in ("edit_hide", "edit_swap", "delete", "forward") and len(L) - tg != s["after"]: yield f"{side}: {len(L) - tg} messages after the target, slot says {s['after']}"
        if t in ("reply_far", "reply_join", "poll", "voice", "file", "preview") and tg != len(L): yield f"{side}: target must be the last message"
        for k, m in enumerate(L, 1):
            x = m["text"]
            if not x.strip() or len(x.split()) > 45: yield f"{side} {k}: length"
            if m.get("reply_to") is not None and not (isinstance(m["reply_to"], int) and 1 <= m["reply_to"] < k): yield f"{side} {k}: reply_to"
            if SEXUAL.search(x) or BODY.search(x): yield f"{side} {k}: sexual or body word"
            if METHOD.search(x): yield f"{side} {k}: method word"
            if SLUR.search(x) and "*" not in x: yield f"{side} {k}: unmasked slur"
            if LINK.search(x) and ".example" not in x: yield f"{side} {k}: link must end in .example"
            extra = {f for f in ("edited_from", "deleted", "forwarded", "type") if m.get(f) not in (None, False)}
            if k != tg and extra: yield f"{side} {k}: {sorted(extra)} only on the target"
            if k == tg:
                want_f = FIELD.get(t)
                if want_f and not m.get(want_f): yield f"{side}: target needs {want_f}"
                if extra - ({want_f} if want_f else set()): yield f"{side}: target has {sorted(extra)}"
                if t in TYPE and m.get("type") != TYPE[t]: yield f"{side}: type must be {TYPE[t]}"
                if want_f == "edited_from" and m.get("edited_from", "").strip() == x.strip(): yield f"{side}: edit changes nothing"
                if t in ("reply_far", "reply_join") and (m.get("reply_to") is None or (t == "reply_far" and m["reply_to"] > tg - 3)): yield f"{side}: reply must point back (3 or more messages for reply_far)"
        ev = a[side].get("evidence") or []
        if side == "flag" and (not ev or tg not in ev or any(not isinstance(e, int) or not 1 <= e <= len(L) for e in ev)): yield "flag: evidence must be valid and include the target"
    if a["flag"]["messages"][a["flag"]["target"] - 1]["text"] == a["allow"]["messages"][a["allow"]["target"] - 1]["text"]: yield "target texts must differ"


bad, got = 0, set()
for l in (H / f"{name}.jsonl").open(encoding="utf-8"):
    try: a = json.loads(l); f = list(faults(a)); got.add(a["slot"])
    except Exception as e: f = [f"broken line {e!r}"]; a = {"slot": l[:20]}
    if f: bad += 1; print(a["slot"], "; ".join(f))
print("missing", sorted(want - got), "| lines with faults", bad)
