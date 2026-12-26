"""Reasons for rows that have none. python omicae/rs/make_in.py -> rs/in/R001.txt .. (blocks the writers read), rs/key.json. Rows are not changed; reasons go to rs/out/*.jsonl (sidecar)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
import json, sys, random
from pathlib import Path
import pyarrow.parquet as pq
H = paths.WORK / "omicae/rs"; C = H.parents[1]
from rule_styles import read_rules
P = paths.PUBLISHED
rows = []
for cfg in ("text", "multimodal"):
    for s in ("train", "development"):
        rows += pq.read_table(P + f"{cfg}/{s}.parquet", columns=["id", "split", "platform", "channel", "policy", "messages", "target", "verdict", "broken_rules", "evidence", "images", "reason"]).to_pylist()
rows = [r for r in rows if not r["reason"]]
rnd = random.Random(5)
need = [r for r in rows if r["verdict"] != "allow"]
allow = [r for r in rows if r["verdict"] == "allow"]
rnd.shuffle(allow); sel = need + allow[:1800]; rnd.shuffle(sel)
HEAD = "Always: " + "; ".join(l for l in sel[0]["policy"].split("\n") if l[:1] == "A" and l[1:2].isdigit())
def block(r):
    rules = " ".join(f"{n}. {t}" for n, t in read_rules(r["policy"]).items())
    msgs = "\n".join(f"{m['n']}. {m['speaker']}" + (f" (reply to {m['reply_to']})" if m["reply_to"] else "") + ": " + m["text"].replace("\n", " / ") for m in r["messages"])
    pics = "".join(f"\nPicture {i}: {im['description']}" for i, im in enumerate(r["images"] or [], 1) if im.get("description"))
    lab = {"flag": f"flag, breaks {', '.join(r['broken_rules']) or 'a rule'}; key messages {', '.join(map(str, r['evidence'] or [r['target']]))}", "review": "review (a moderator should decide)", "allow": "allow (no rule broken)"}[r["verdict"]]
    return f"### {r['id']} [{r['platform']}, {r['channel']}]\nServer rules: {rules or '(none)'}\n{msgs}{pics}\nVerdict: {lab}\n"
(H / "key.json").write_text(json.dumps({r["id"]: {"verdict": r["verdict"], "broken": r["broken_rules"]} for r in sel}), encoding="utf-8")
head = HEAD + "\n\n"
n = 0
for f in range(0, len(sel), 100):
    n += 1; (H / "in" / f"R{n:03d}.txt").write_text(head + "\n".join(block(r) for r in sel[f:f + 100]), encoding="utf-8")
print(len(sel), n, sum(r["verdict"] != "allow" for r in sel), sum(r["verdict"] == "allow" for r in sel))
