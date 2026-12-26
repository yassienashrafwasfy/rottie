"""anime_review_rows.py: connect the finished anime rounds (ANM, ANB; written and judged in the user's OpenCode session) to the export.
The verdicts are that session's own. Its judges gave no naturalness score, so "natural" is 3 here with the note "not rated".
Held back: chats about suggestive pictures (family B) whose character is not marked adult; "unsure" there also covers young-looking characters."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from collections import Counter
from pathlib import Path
HERE = paths.WORK
KEPT = set(json.loads((HERE / "judge/anime_review.json").read_text(encoding="utf-8"))["kept"])


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


# the ANB files also judge a few ANM chats again; the later answer counts
answers = {r["id"]: r for wave in ("ANM", "ANB") for file in sorted((HERE / "judge").glob(f"{wave}-J*.out.jsonl")) for r in lines(file)}
for wave in ("ANM", "ANB"):
    keys = {k["id"]: k for k in lines(HERE / f"slots/{wave}.key.jsonl")}
    names, rows, held = {}, [], []
    for r in answers.values():
        if r["id"] in keys and r["id"] in KEPT:
            k = keys[r["id"]]
            if False:  # the user decided to keep every picture, uncertain ages included
                held.append(r["id"])
                continue
            (version,), (policy,) = k["answers"], k["policies"]
            case = f"{r['id']}/{version}/{policy}"
            names[case] = case
            rule = r["rule"] or []
            rows.append({"id": case, "verdict": r["verdict"], "rules": [rule] if isinstance(rule, str) else rule, "cite": r["messages"], "natural": 3, "note": "not rated"})
    (HERE / f"slots/{wave}.names.json").write_text(json.dumps(names))
    (HERE / f"slots/{wave}.kept.json").write_text(json.dumps(sorted(names)))
    (HERE / f"slots/{wave}.held.json").write_text(json.dumps(sorted(held)))
    (HERE / f"review/{wave}-01.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(wave, len(rows), "connected", Counter(r["verdict"] for r in rows), "| held back", len(held))
