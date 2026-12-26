"""Delete the dropped pictures and the thumbnails that show them; their links stay blocked."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
import medical_slots as m
sys.path.insert(0, str(paths.REPO / "image_sources"))
from pool import Pool, load_config

good = {p["image_id"] for p in m.looked()[0]}
pool = Pool(m.MED, load_config(paths.REPO / "image_sources" / "cosplay_spicy3.yaml"))
gone = [i for i in list(pool.rows) if i not in good]
for i in gone:
    pool.remove(i)
for sheet in (m.MED / "grids").glob("g*.jpg"):
    sheet.unlink()
print("removed", len(gone), "left", len(pool.rows))
