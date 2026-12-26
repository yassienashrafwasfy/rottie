"""a6_recheck.py PUBLISHED_DIR: published allow and review rows whose last message could break A6 (scams).
Two ways in: scam words in the last message or in the sender's own messages, and the same chat being flagged for a scam under another server's rules.
Nothing is judged. Writes a6_recheck.txt (reason, verdict, id) and prints counts only."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from pathlib import Path

SCAM_RULE = re.compile(r"\b(scam|phish|fraud|con\b|cons\b|trick|cheat|fake (staff|give|offer|pay|link)|steal|fishy|dodgy|rip-?off|deceiv|login|password|account)", re.I)
WORDS = re.compile(r"\b(send (me )?(the |your |ur )?(money|deposit|cash|payment|code|login|password|gift ?cards?)|gift ?cards?|deposit|release fee|small fee|(up ?front|first) (payment|fee)|pay (me )?(first|up ?front|now)|crypto|bitcoin|btc|usdt|wallet|seed phrase"
                   r"|double your|guaranteed (profit|returns?)|free (nitro|robux|skins?|coins|gift|vbucks)|claim (your|ur|it|the)|verify (your|ur)|log ?in (here|with|to claim)|(your|ur) (password|login|pin|code)|2fa|invest(ment|ing)?|paypal|cash ?app|venmo|giveaway|easy money)\b", re.I)


def main(folder):
    rows = [json.loads(line) for split in ("train", "development") for line in (Path(folder) / f"{split}.jsonl").open(encoding="utf-8")]
    def text(r):
        return "\n".join(m["text"] for m in r["messages"])
    flagged = set()
    for r in rows:
        if r["verdict"] == "flag" and any(SCAM_RULE.search(t) for t in cited(r)):
            flagged.add(text(r))
    found = []
    for r in rows:
        if r["verdict"] == "flag":
            continue
        last = r["messages"][-1]
        own = "\n".join(m["text"] for m in r["messages"] if m["speaker"] == last["speaker"])
        if text(r) in flagged:
            found.append(("same_chat", r["verdict"], r["id"]))
        elif WORDS.search(last["text"]):
            found.append(("last", r["verdict"], r["id"]))
        elif WORDS.search(own):
            found.append(("own", r["verdict"], r["id"]))
    paths.WORK.joinpath("a6_recheck.txt").write_text("".join(" ".join(x) + "\n" for x in sorted(found)), encoding="utf-8")
    names, blocks = {}, []
    chosen = {i for *_, i in found}
    for n, r in enumerate((r for r in rows if r["id"] in chosen), 1):
        names[f"Q{n:03d}"] = r["id"]
        pictures = "".join(f"\n(picture: {i['description']} | text in it: {i['text_in_image']})" for i in r["images"])
        blocks.append(f"### Q{n:03d}\n" + "\n".join(f"{m['n']}. {m['speaker']}: {m['text']}" for m in r["messages"][-40:]) + pictures)
    here = paths.WORK
    (here / "slots/A6.names.json").write_text(json.dumps(names), encoding="utf-8")
    (here / "review/A6-01.txt").write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    print("rows", len(rows), "scam flags", len(flagged), Counter((a, b) for a, b, _ in found), "total", len(found))


def cited(r):
    lines = dict(re.findall(r"^\W*([AP]\d+)[.:)]?\s*(.+)$", r["policy"] if isinstance(r["policy"], str) else json.dumps(r["policy"]), re.M))
    return [lines.get(n, "") for n in r["broken_rules"]]


if __name__ == "__main__":
    main(sys.argv[1])
