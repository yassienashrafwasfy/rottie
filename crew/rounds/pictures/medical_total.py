"""Gate numbers of MED3B and the kept rows of all MED waves; writes MED.keep."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from collections import Counter
import medical2 as two
import medical3 as three
import image_slots, review

def rows(wave):
    if wave.startswith("MED3"):
        image_slots.image_errors = three.errors_of
        image_slots.patch_review()
        return [(c, a, review.problem(c, a)) for c, a in review.judged(wave)]
    return two.judged_rows(wave)

keep1 = set((two.HERE / "MED1.keep").read_text().split())
# judged_rows patches review once per process, so the older waves are read in their own order first
waves = {}
for wave in ("MED1", "MED2", "MED3A", "MED3B"):
    real = review.slot_errors, review.cases
    waves[wave] = rows(wave)
    review.slot_errors, review.cases = real
kept = {w: [(c, a) for c, a, p in r if (c["id"] in keep1 if w == "MED1" else p is None)] for w, r in waves.items()}
(two.HERE / "MED.keep").write_text("".join(c["id"] + "\n" for r in kept.values() for c, _ in r))
both = [x for r in kept.values() for x in r]
for w, r in kept.items():
    print(w, "judged", len(waves[w]), "kept", len(r), dict(Counter(c["verdict"] for c, _ in r)))
print("total judged", sum(map(len, waves.values())), "kept", len(both), dict(Counter(c["verdict"] for c, _ in both)))
print("pictures", len({c["key"]["situation"] for c, _ in both}), "max rows per picture", max(Counter(c["key"]["situation"] for c, _ in both).values()))
print("natural kept", sorted(Counter(a["natural"] for _, a in both).items()), "all", sorted(Counter(a["natural"] for r in waves.values() for _, a, _ in r).items()))
print("splits", dict(Counter(c["key"]["split"] for c, _ in both)), "under 4 messages", sum(len(c["chat"]) < 4 for c, _ in both))
