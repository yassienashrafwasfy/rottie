"""manga_text.py WAVE WRITERS PER_WRITER: chats of manga communities in words only. Same rules and slots as make_slots.py, with its own plots and pools."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
import sys
import make_slots as ms

HOSTS = "manga scanlation chat|manga collectors|seinen manga readers|romance manga for adults|webtoon readers|doujin artists' circle|horror manga club|manga reading club after work|manga shop customers|weekly chapter discussion server|manga translators|josei manga readers".split("|")
data = json.loads((ms.HERE / "manga_text_plots.json").read_text(encoding="utf-8"))
ms.THEMES = {"fandom": (1, HOSTS)}
ms.THIN = data
ms.THIN_PLOTS = [(k, p) for k, ps in data["new_plot"].items() for p in ps]
ms.THIN_MIX = {"new_plot": len(ms.THIN_PLOTS), "unclear": len(data["unclear"]), "ordinary": 11}
ms.POOL_FILE = ms.HERE / "pools_manga_text.json"
ms.POOLS = json.loads(ms.POOL_FILE.read_text()) if ms.POOL_FILE.exists() else {}
ms.SIZES = ms.POOLS.setdefault("sizes", {})

if __name__ == "__main__":
    ms.main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), True)
