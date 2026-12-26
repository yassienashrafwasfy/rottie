"""spicy_again.py OLD NEW: once, for a wave planned before mild photos had their own answer. In OLD the vague ban on a mild photo now means review;
NEW holds the same chats under a ban that names what is worn. The text stays."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
import bikini_slots as bs
import image_slots
import spicy_slots as sp
from photo_pack import spicy

old, new = sys.argv[1:]
bs.KEY, folder = "spicy_cosplay", image_slots.HERE
photos = {p["image_id"]: p for p in spicy()}
slots, path = image_slots.image_slot_file(old), folder / f"slots/{old}.key.jsonl"
keys = [json.loads(line) for line in path.open(encoding="utf-8")]
texts = {r["id"]: r for f in sorted(folder.glob(f"out/{old}-W*.jsonl")) for r in map(json.loads, filter(str.strip, f.open(encoding="utf-8")))}
names = json.loads((folder / f"slots/{old}.names.json").read_text())
assert not any("vague" in k["policies"] for k in keys)
pairs, rows = [], []
for key in keys:
    if key["level"] != "suggestive":
        continue
    slot, twin, ident = dict(slots[key["id"]]), json.loads(json.dumps(key)), f"{new}-{key['id'][-4:]}"
    sp.mild(slot, twin, photos[key["situation"]])
    key["policies"] = {"vague": key["policies"].pop("main"), **key["policies"]}
    if "main" in twin["policies"] and not texts[key["id"]].get("skip"):
        twin.update(id=ident, text_of=key["id"], policies={"main": twin["policies"]["main"]})
        pairs.append(({**slot, "id": ident}, twin))
        rows.append({**texts[key["id"]], "id": ident})
mild_ids = {k["id"] for k in keys if k["level"] == "suggestive"}
names = {n: c.replace("/main", "/vague") if c.split("/")[0] in mild_ids else c for n, c in names.items()}
image_slots.write_wave(new, pairs, 1000)
with (folder / f"out/{new}-W01.jsonl").open("x", encoding="utf-8") as out:
    out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
path.write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys), encoding="utf-8")
(folder / f"slots/{old}.names.json").write_text(json.dumps(names))
print(len(pairs), "chats again")
