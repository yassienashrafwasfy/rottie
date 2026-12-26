"""sca2_review_rows.py: the three SCA2 chats rewritten as review rows (SCA2.review.json) become a small wave of their own, SCAR."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from pathlib import Path
HERE = paths.WORK
found = {r["id"]: r for r in json.loads((HERE / "SCA2.review.json").read_text())}
keys = [json.loads(l) for l in (HERE / "slots/SCA2.key.jsonl").read_text().splitlines()]
slots = {s["id"]: s for s in json.loads((HERE / "slots/SCA2-W01.json").read_text())}
back = json.loads((HERE / "slots/SCA2X.back.json").read_text())
answers = [json.loads(l) for l in (HERE / "review/SCA2XR.jsonl").read_text().splitlines()]
name = lambda x: x if isinstance(x, str) else x[0]
judge = {}
for a in answers:
    i = name(back.get(a["id"], a["id"])).split("/")[0]
    if i in found and a["verdict"] == "review":
        judge[i] = a
assert set(judge) == set(found), (set(found) - set(judge))
k = [{**x, "answers": {"unsure": ["review", None]}} for x in keys if x["id"] in found]
(HERE / "slots/SCAR.key.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in k))
(HERE / "slots/SCAR-W01.json").write_text(json.dumps([{**slots[i], "length": [2, 40], "scene": {"unsure": next(iter(slots[i]["scene"].values()))}} for i in found], ensure_ascii=False))
for r in found.values():  # the checker wants the last message and at most three earlier ones
    cite = sorted(r["cite"] if isinstance(r["cite"], list) else r["cite"]["unsure"])
    r["cite"] = sorted({*cite[-3:], len(r["chats"]["unsure"])})
(HERE / "out/SCAR-W01.jsonl").write_text("".join(json.dumps({"id": i, "chats": r["chats"], "cite": {"unsure": r["cite"] if isinstance(r["cite"], list) else r["cite"]["unsure"]}}, ensure_ascii=False) + "\n" for i, r in found.items()))
(HERE / "slots/SCAR.names.json").write_text(json.dumps({f"SCARc{n:05d}": f"{i}/unsure/main" for n, i in enumerate(found)}))
(HERE / "review/SCAR-01.jsonl").write_text("".join(json.dumps({**judge[i], "id": f"SCARc{n:05d}"}) + "\n" for n, i in enumerate(found)))
