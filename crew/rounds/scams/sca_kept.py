"""slots/SCAn.kept.json (case ids) for judged SCA waves. python sca_kept.py SCA1 SCA2 SCA3 SCA4"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from review import judged, problem
from sca1 import HERE

for wave in sys.argv[1:]:
    rows = list(judged(wave))
    kept = sorted(c["id"] for c, a in rows if problem(c, a) is None)
    (HERE / f"slots/{wave}.kept.json").write_text(json.dumps(kept))
    print(wave, len(rows), "judged,", len(kept), "kept")
