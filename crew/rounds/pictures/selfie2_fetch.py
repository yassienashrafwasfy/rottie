"""selfie2_fetch.py: more adult selfies for wave SLF2, mostly without a face, into the same pool (blocked links stay blocked)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
import selfie_fetch
f = selfie_fetch.f

FACELESS = ["bearded man hairy chest selfie neck down", "silver hair man shirtless mirror selfie head cropped", "grey hair woman long silver hair from behind mirror selfie",
            "heavily tattooed man mirror selfie phone covering face", "tattooed woman over 30 mirror selfie phone over face", "bodybuilder back double biceps mirror selfie",
            "female bodybuilder back pose selfie over 30", "over 50 woman swimsuit posing back view", "mature woman swimsuit mirror selfie phone covering face",
            "silver fox shirtless torso selfie", "hairy chest dad bod mirror selfie no face", "mature woman silhouette window self portrait",
            "man silhouette self portrait beard adult", "over 40 woman little black dress mirror selfie phone over face", "plus size mature woman shapewear mirror selfie face hidden",
            "muscular man back tattoo mirror selfie", "over 40 man swim trunks selfie head out of frame", "woman full sleeve tattoos sports bra mirror selfie phone face",
            "bearded powerlifter shirtless mirror selfie", "mature curvy woman robe mirror selfie phone over face", "postpartum mum mirror selfie face covered by phone",
            "over 50 fitness woman bikini mirror selfie"]
FACES = ["man over 40 before and after haircut beard selfie", "woman over 30 before and after hair colour selfie", "man over 30 before and after weight loss selfie",
         "man over 50 suit outfit mirror selfie", "woman over 40 summer dress selfie holiday", "woman over 30 face mask skincare selfie", "man over 40 hiking selfie",
         "chef over 40 selfie kitchen", "grey haired woman selfie glasses new haircut"]


def main():
    sys.path.insert(0, str(f.SOURCES))
    import fetch_colab
    from pool import load_config
    config = load_config(f.SOURCES / "cosplay_spicy3.yaml")
    config["domain"] = "selfies"
    config["validation"]["min_side"] = 400
    config["fetch"].update(preview_cap=600, preview_per_query=6, pause_seconds=[3, 7])
    before = f.MED / "before_slf2.json"
    if not before.exists():
        before.write_text(json.dumps(sorted(json.loads((f.MED / "pool.json").read_text()))))
    state = json.loads((f.MED / "state.json").read_text())
    state["preview_done"] = False
    (f.MED / "state.json").write_text(json.dumps(state))
    queries = f.MED / "queries_slf2.json"
    queries.write_text(json.dumps({"domain": "selfies", "categories": {"slf2": {"title": "slf2", "pinterest": FACELESS + FACES}}}))
    fetch_colab.run(config, f.MED, False, queries_path=queries)
    print(len(json.loads((f.MED / "pool.json").read_text())) - len(json.loads(before.read_text())), "new pictures")


main()
