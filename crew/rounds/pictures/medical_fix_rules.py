"""One-off for MED1: give the mock and threat chats a harassment rule that is about mocking and threats. Chats stay as written."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from random import Random
import image_slots
from medical_slots import bully

path = image_slots.HERE / "slots/MED1.key.jsonl"
rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
for k in rows:
    if k["group"] in ("mock", "threat"):
        k["policies"] = {n: bully(p, k["split"], Random(k["id"])) for n, p in k["policies"].items()}
path.write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in rows), encoding="utf-8")
