"""Delete the SLF2 pictures the checks dropped and every thumbnail of them; their links stay blocked."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from selfie2_looked import looked, SELF

sys.path.insert(0, str(paths.REPO / "image_sources"))
from pool import Pool, load_config

good = {p["image_id"] for p in looked()[0]} | set(json.loads((SELF / "before_slf2.json").read_text()))
pool = Pool(SELF, load_config(paths.REPO / "image_sources" / "cosplay_spicy3.yaml"))
gone = [i for i in list(pool.rows) if i not in good]
for i in gone:
    pool.remove(i)
for sheet in list(SELF.glob("grids*/g*.jpg")) + list(SELF.glob("contact_sheet_*.jpg")):
    sheet.unlink()
print("removed", len(gone), "left", len(pool.rows), "files", len(list((SELF / "images").glob("*.jpg"))))
