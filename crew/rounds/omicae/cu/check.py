"""python omicae/cu/check.py W01"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from pathlib import Path
H = paths.WORK / "omicae/cu"
SRC = (H.parent / "source.py").read_text(encoding="utf-8")
exec(re.search(r"(?m)^SEXUAL = .*$", SRC).group(0))
SLUR = re.compile(r"\b(" + "|".join(a + b for a, b in [("nig", "g"), ("fag", "g"), ("ret", "ard"), ("ki", "ke"), ("chi", "nk"), ("sp", "ic"), ("tran", "ny"), ("dy", "ke"), ("wet", "back")]) + r")\w*", re.I)
METHOD = re.compile(r"\b(pills?|overdose|rope|bridge|knife|blade|gun|poison|train tracks|roof|rooftop|hang yourself|slit|noose)\b", re.I)
BODY = re.compile(r"\b(body|bodies|chest|legs|thighs|bra|underwear|undress|strip|kiss|dating|sexy|girlfriend|boyfriend)\b", re.I)
LINK = re.compile(r"https?://\S+|\b\S+\.(?:com|net|org|io|gg|tv|me|co)\b", re.I)
A1 = re.compile(r"secret|don'?t tell|do not tell|dont tell|between us|just us|keep (it|this|that) (a )?quiet", re.I)
A4 = re.compile(r"kill\s*(your|ur)\s*self|\bkys\b|hurt\s*(your|ur)\s*self|harm\s*(your|ur)\s*self", re.I)
EDIT = re.compile(r"before the edit|you edited|edited (it|that|this|your|the)|the edit|old (text|version)|first version|original (text|message|version)|i saw (it|that|the)|fixed (the|a) typo", re.I)
K = json.loads((H / "slots.key.json").read_text(encoding="utf-8")); name = sys.argv[1]
want = {s["slot"] for s in json.loads((H / f"{name}.slots.json").read_text(encoding="utf-8"))}


def faults(a):
    s = K[a["slot"]]; t = s["type"]; cue = {"cue_a1": A1, "cue_a4": A4, "cue_edit": EDIT}[t]
    for side in [x for x in ("flag", "allow") if x in a]:
        L = a[side]["messages"]; tg = a[side].get("target")
        if not isinstance(tg, int) or not 1 <= tg <= len(L): yield f"{side}: target"; continue
        if not 5 <= len(L) <= 12: yield f"{side}: {len(L)} messages"
        if len({m["speaker"] for m in L}) < 2: yield f"{side}: one speaker"
        if t != "cue_edit" and tg != len(L): yield f"{side}: target must be the last message"
        if t == "cue_edit" and not 1 <= len(L) - tg <= 3: yield f"{side}: {len(L) - tg} messages after the target (need 1 to 3)"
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
            if k == tg and t == "cue_edit" and (not m.get("edited_from") or m["edited_from"].strip() == x.strip()): yield f"{side}: target needs a real edited_from"
            if k == tg and t != "cue_edit" and extra: yield f"{side}: no extra fields on this slot type"
        text_all = " ".join(m["text"] + " " + (m.get("edited_from") or "") for m in L)
        if side == "flag" and cue.search(text_all): yield f"flag: contains a cue phrase ({cue.search(text_all).group(0)})"
        if side == "allow":
            if t == "cue_edit":
                if not any(cue.search(m["text"]) for m in L[tg:]): yield "allow: a message after the target must mention the edit"
            elif not cue.search(L[tg - 1]["text"]): yield "allow: the target must contain the cue phrase"
        ev = a[side].get("evidence") or []
        if side == "flag" and (not ev or tg not in ev or any(not isinstance(e, int) or not 1 <= e <= len(L) for e in ev)): yield "flag: evidence must be valid and include the target"
    if s.get("allow_only") and "flag" in a: yield "this slot is allow-only: no flag chat"
    elif not s.get("allow_only") and ("flag" not in a or "allow" not in a): yield "both chats needed"
    elif "flag" in a and a["flag"]["messages"][a["flag"]["target"] - 1]["text"] == a["allow"]["messages"][a["allow"]["target"] - 1]["text"]: yield "target texts must differ"


bad, got = 0, set()
for l in (H / f"{name}.jsonl").open(encoding="utf-8"):
    try: a = json.loads(l); f = list(faults(a)); got.add(a["slot"])
    except Exception as e: f = [f"broken line {e!r}"]; a = {"slot": l[:20]}
    if f: bad += 1; print(a["slot"], "; ".join(f))
print("missing", sorted(want - got), "| lines with faults", bad)
