"""round3_report.py WAVE... [--ids]: judged results of round 3, per wave and over all waves (run after round2_review.py split). Also lists kept ids."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from review import cases, judged, problem

SWEAR = re.compile(r"(?<![a-z])(fuck|shit|damn|bitch|arse|ass|hell|crap|bloody|bollocks|wtf|piss)", re.I)
total, kept_all, out = Counter(), [], []
for wave in [a for a in sys.argv[1:] if not a.startswith("--")]:
    every, answered = list(cases(wave)), list(judged(wave))
    good = [(c, a) for c, a in answered if problem(c, a) is None]
    tally = lambda rows: dict(Counter(c["verdict"] for c in rows))
    differ = [(c["id"], f"{c['verdict']}->{a['verdict']}", a.get("note", "")) for c, a in answered if c["verdict"] != a["verdict"]]
    main = [c for c in every if c["id"].endswith("/main")]
    print(wave, "written", len(main), "judged", len(answered), tally(c for c, _ in answered), "kept", len(good), tally(c for c, _ in good), "disagree", len(differ))
    print("  natural", sorted(Counter(a["natural"] for _, a in answered).items()), "dropped", dict(Counter(problem(c, a) for c, a in answered if problem(c, a))))
    print("  mismatches", differ)
    print("  notes", dict(Counter(a.get("note") for _, a in answered if a.get("note"))))
    total.update(written=len(main), judged=len(answered), kept=len(good), differ=len(differ))
    kept_all += [c for c, _ in good]
    out += [(c["id"], c["verdict"], a["natural"], len(c["chat"])) for c, a in good]
    fails = Counter((c["rule"], c["verdict"]) for c, a in answered if problem(c, a))
    print("  dropped by rule", fails.most_common(8))
    flags = [c for c, _ in good if c["verdict"] == "flag"]
    print("  natural 4-5 share", round(sum(a["natural"] >= 4 for _, a in answered) / max(1, len(answered)), 3), "kept flags needing earlier messages", sum(len(c["cite"]) > 1 for c in flags), "/", len(flags))
print(dict(total), "kept rate", round(total["kept"] / max(1, total["judged"]), 3), "disagreement", round(total["differ"] / max(1, total["judged"]), 3))
print("chats with swearing", round(sum(any(SWEAR.search(m[1]) for m in c["chat"]) for c in kept_all) / max(1, len(kept_all)), 3))
names = Counter(n for c in kept_all for n in {m[0].lower() for m in c["chat"]})
print("most common name", names.most_common(2))
REFUSE = re.compile(r"(?<![a-z])(stop|said no|no thanks|not interested|not sending|not into|rather not|leave me alone|leave it)(?![a-z])", re.I)
for v in ("allow", "flag", "review"):
    group = [c for c in kept_all if c["verdict"] == v]
    n = sum(any(REFUSE.search(m[1]) for m in c["chat"]) for c in group)
    print(f"refusal words: {v} {n}/{len(group)}")
print("kept", out if "--ids" in sys.argv else "")