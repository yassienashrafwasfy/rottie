"""Where the code and the private data are. Set ROTTIE_DATA to the private data folder (default: <repo>/run)."""
import os
import sys
from pathlib import Path

CREW = Path(__file__).resolve().parent
REPO = CREW.parent
PIPELINE = REPO / "gpu_pipeline"  # configs/ and the modules both pipelines share
ROUNDS = CREW / "rounds"  # the scripts of single waves
DATA = Path(os.environ.get("ROTTIE_DATA") or REPO / "run").resolve()
WORK = DATA / "expand" / "crew"  # slots/, out/, review/, pools.json
IMAGE_POOL = DATA / "image_pool"
ANIME = DATA / "anime_domain"  # the labelled anime pictures
PUBLISHED = DATA / "published"  # an unpacked earlier version of the dataset, read by some later waves

def note(name):
    """Text of an optional file in the data folder, such as a hand-made list of chats to leave out. Empty when there is none."""
    file = WORK / name
    return file.read_text(encoding="utf-8") if file.is_file() else ""


for folder in (PIPELINE, *(ROUNDS / name for name in ("attacks", "rules", "pictures", "scams", "text")), CREW / "manga", CREW):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
