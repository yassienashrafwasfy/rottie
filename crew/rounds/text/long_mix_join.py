"""long_mix_join.py show SID | join NN: put together the message files a writer saved in parts.

Parts: out/LNG1-parts/SID/part01.jsonl ... one message per line ["name","text"] or ["name","text",N]; meta.json {"story": {...}, "cite": {...}}.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from pathlib import Path
HERE = paths.WORK
PARTS = HERE / "out/LNG1-parts"


def messages(sid):
    out = []
    for f in sorted((PARTS / sid).glob("part*.jsonl")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                try:
                    out.append(json.loads(line.strip().rstrip(",")))
                except ValueError:
                    print(f"BAD LINE, fix it: {f}:{n}")
    return out


if __name__ == "__main__":
    what, arg = sys.argv[1], sys.argv[2]
    if what == "show":
        for i, m in enumerate(messages(arg), 1):
            print(f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}")
    else:
        rows = []
        for slot in json.loads((HERE / f"slots/LNG1-W{arg}.json").read_text(encoding="utf-8")):
            sid = slot["id"]
            meta = PARTS / sid / "meta.json"
            if meta.exists():
                data = json.loads(meta.read_text(encoding="utf-8"))
                if data.get("skip"):
                    rows.append({"id": sid, "skip": data["skip"]})
                    continue
                chat = messages(sid)
                rows.append({"id": sid, "story": data["story"], "chats": {next(iter(slot["scene"])): chat}, "cite": data.get("cite", {})})
                print(sid, len(chat), "messages, wanted", slot["length"])
        (HERE / f"out/LNG1-W{arg}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
