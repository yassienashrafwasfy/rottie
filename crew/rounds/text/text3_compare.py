"""Compare the text3 test with the old data on the measured realism faults, and print the judged results.
Usage: text3_compare.py OLD_TRAIN_JSONL   (run after text3_review.py split)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from review import cases, judged, problem

WAVES = ("AFT1", "NSR1", "ORD1")
LINK = re.compile(r"https?://|www[.]|[a-z0-9-]+[.](?:example|com|net|org|gg)(?![a-z])", re.I)

def emoji(text):
    return any(0x1F300 <= ord(c) <= 0x1FAFF or 0x2600 <= ord(c) <= 0x27BF for c in text)

def facts(chats):
    """chats: (verdict, [(speaker, text)])"""
    msgs = [t for _, c in chats for _, t in c]
    share = lambda n, d: f"{100 * n / max(1, d):.1f}%"
    letters = [t for t in msgs if any(ch.isalpha() for ch in t)]
    out = {"chats": len(chats),
           "messages with no capital": share(sum(t == t.lower() for t in letters), len(letters)),
           "messages ending with a full stop": share(sum(t.rstrip().endswith(".") for t in msgs), len(msgs)),
           "messages with an emoji": share(sum(emoji(t) for t in msgs), len(msgs)),
           "chats opening with 'anyone'": share(sum(c[0][1].lower().startswith("anyone") for _, c in chats), len(chats)),
           "chats with a link": share(sum(any(LINK.search(t) for _, t in c) for _, c in chats), len(chats))}
    for v in ("allow", "flag", "review"):
        group = [c for x, c in chats if x == v]
        out[f"{v}: 6+ speakers"] = f"{sum(len({s for s, _ in c}) >= 6 for c in group)}/{len(group)}"
        out[f"{v}: 16+ messages"] = f"{sum(len(c) >= 16 for c in group)}/{len(group)}"
    return out

old = []
for line in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(line)
    if not r.get("made_from") and not r.get("variant"):
        old.append((r["verdict"], [(m["speaker"], m["text"]) for m in r["messages"]]))
new, kept, ids = [], [], []
for wave in WAVES:
    every = list(cases(wave))
    answered = list(judged(wave))
    new += [(c["verdict"], [(m[0], m[1]) for m in c["chat"]]) for c in every if c["id"].endswith("/main")]
    good = [(c, a) for c, a in answered if problem(c, a) is None]
    kept += [(c["verdict"], [(m[0], m[1]) for m in c["chat"]]) for c, _ in good]
    tally = lambda rows: dict(Counter(c["verdict"] for c in rows))
    differ = sum(c["verdict"] != a["verdict"] for c, a in answered)
    print(wave, "judged", len(answered), tally(c for c, _ in answered), "kept", len(good), tally(c for c, _ in good), f"verdict disagreement {differ}/{len(answered)}")
    print("  dropped", dict(Counter(problem(c, a) for c, a in answered if problem(c, a))))
    print("  mismatches", [(c["id"], f"{c['verdict']}->{a['verdict']}", problem(c, a), a.get("note", "")) for c, a in answered if problem(c, a)])
    print("  natural", sorted(Counter(a["natural"] for _, a in answered).items()))
    ids += [(c["id"], c["verdict"], a["natural"], len(c["chat"])) for c, a in good]
a, b, k = facts(old), facts(new), facts(kept)
print(f"{'':36}{'old train':>12}{'new written':>14}{'new kept':>12}")
for name in a:
    print(f"{name:36}{str(a[name]):>12}{str(b[name]):>14}{str(k[name]):>12}")
print("kept", ids)
