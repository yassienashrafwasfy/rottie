"""split_wave.py: moves rows of IMGC1/IMGC2 that still need a review into IMGC3: every slot written after the first review, and every
revealing costume, whose clothes the first reviewer could not read. Descriptions now also name the clothes."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from pathlib import Path
from image_slots import write_wave
from photo_pack import cosplayers
HERE = paths.WORK
wearing = {p["image_id"]: p["wearing"] for p in cosplayers()[0]}
pairs, moved = [], []
for wave in ("IMGC1", "IMGC2"):
    keys = {k["id"]: k for k in map(json.loads, (HERE / f"slots/{wave}.key.jsonl").open(encoding="utf-8"))}
    slots = {s["id"]: s for f in sorted((HERE / "slots").glob(f"{wave}-W*.json")) for s in json.loads(f.read_text(encoding="utf-8"))}
    judged = {x.split("/")[0] for x in json.loads((HERE / f"slots/{wave}.names.json").read_text()).values()}
    for file in sorted((HERE / "out").glob(f"{wave}-W*.jsonl")):
        stay = []
        for line in filter(str.strip, file.open(encoding="utf-8")):
            row = json.loads(line)
            key, slot = keys[row["id"]], slots[row["id"]]
            if not row.get("skip") and (row["id"] not in judged or "other" in key["policies"]):
                new = f"IMGC3-{len(pairs):04d}"
                for forms in key["forms"].values():
                    for form in forms:
                        form["description"] = f"{form['description']}; wearing {wearing[form['image_id']]}"
                pairs.append(({**slot, "id": new}, {**key, "id": new}))
                moved.append({**row, "id": new})
            else:
                stay.append(line if line.endswith("\n") else line + "\n")
        file.write_text("".join(stay), encoding="utf-8")
write_wave("IMGC3", pairs, 1000)
(HERE / "out/IMGC3-W01.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in moved), encoding="utf-8")
print(len(pairs), "slots moved")
