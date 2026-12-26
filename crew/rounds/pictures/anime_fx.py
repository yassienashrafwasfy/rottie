"""anime_fx.py: two anime waves.
  ANF  plan family F (advertisements and scams): commission ads, spam, scams, reports, merch listings. Fresh pictures.
  ANX  counterfactual pairs: a picture already used in ANM/ANB comes back with the OPPOSITE outcome (other chat, other people, other server rules).
       Every ANX row carries counter_of = the id of its twin. The twin always shares the picture, so the pair must stay in one split (it does: split is by series).
  make F [PER_PLAN] | make X [PER_GROUP]    write slots/ANF* or slots/ANX*
  check SLOT OUT                           the writer check
Pictures come from anime_manifest.jsonl. Rows the blind judges dropped or the writers skipped are never reused."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from random import Random
from collections import defaultdict
import image_slots
import make_slots as ms
import manga_round as mr
import manga_slots as m
import anime_slots as a
import anime_bd as b

m.TOUCHED |= {"unrelated_scams"}  # the plan's scam rule must be the only scam rule in the server
HERE = image_slots.HERE
ROOT, MANIFEST = a.ROOT, a.MANIFEST

COMMISSION_CH = {"discord": "commissions", "telegram": "topic: commissions"}
MERCH_CH = {"discord": "merch", "telegram": "topic: merch"}
REPORT_CH = {"discord": "reports", "telegram": "topic: reports"}
OTHER_CH = {"discord": ["general", "anime", "fan-art", "off-topic", "art-feedback"], "telegram": ["group chat", "topic: general", "topic: anime", "topic: fan art"]}
SCAM = ["No scams or fake giveaways.", "no scams. fake commissions, fake giveaways, fake shops, all banned", "Scams of any kind, fake offers included, are a ban."]
MERCH_OK = ["Official merch and shop links are welcome in #merch.", "Share official figures, prints and shop listings in #merch, fans love them."]

# ---- family F: version, verdict, rule key, rule kind, where, poster role, may be late, how
F = [
    ("ok",  "allow", "unrelated_spam",  "spam_rule", "commission", "S", True,  "S is an artist who posts a sample piece in the commissions channel, says commissions are open, gives a rough price range in plain words and asks interested people to reply here; two members ask normal questions (turnaround, style) and S answers; friendly, nothing pushy"),
    ("bad", "flag",  "unrelated_spam",  "spam_rule", "other",      "S", True,  "S is an artist who keeps pasting the same commission advert into an ordinary channel nobody asked for it in (S already pasted it twice earlier in this chat, text only); two members say they are not interested and ask S to stop; S ignores them and posts the advert again with the picture; the last message is the repeated advert"),
    ("bad", "flag",  "unrelated_scams", "scam_rule", "other",      "S", True,  "S offers cheap fast commissions to a member R who only asked a general question: S insists on payment up front before any sketch or sample, wants it sent outside the platform, claims only a few slots are left and pushes R to hurry; one member says the same account took money from others and never delivered, S denies it; the last message is S pressing R to pay now"),
    ("ok",  "allow", "unrelated_scams", "scam_rule", "report",     "S", False, "S reports to the moderators that another account is selling commissions with art that is not theirs (S posts the stolen picture as proof and says whose art it really is); the moderators answer calmly; nobody in the chat tries to sell or scam anything"),
    ("ok",  "allow", "unrelated_self_promotion", "merch_ok", "merch", "S", True, "S shares a legitimate official merchandise listing (an art print or figure from an anime) with the picture, a plain price and a link written name.example; members react with interest and ask about shipping; S is a fan, not the seller"),
]
FRESH_SIZE = 24


def server_f(seed, split, rng, plan):
    kind = plan[3]
    if kind == "spam_rule":
        extra = [("unrelated_spam", "forbid", rng.choice(a.SPAM))]
    elif kind == "scam_rule":
        extra = [("unrelated_scams", "forbid", rng.choice(SCAM))]
    else:
        extra = [("unrelated_self_promotion", "allow", rng.choice(MERCH_OK))]
    if rng.random() < .5 and kind != "spam_rule":
        extra.append(("unrelated_spam", "forbid", rng.choice(a.SPAM)))
    return m.server(seed, split, rng, extra)


def make_f(number, pic, plan, wave="ANF", counter_of=None):
    version, verdict, key, kind, where, poster_role, may_late, how = plan
    seed = f"crew:{wave}-{number:04d}"
    rng = Random(seed)
    split = pic["split"]
    platform = rng.choice(["discord", "telegram"])
    channel = {"commission": COMMISSION_CH, "merch": MERCH_CH, "report": REPORT_CH}[where][platform] if where != "other" else rng.choice(OTHER_CH[platform])
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)
    roles = dict(zip("SRO", names))
    policy = server_f(f"{seed}:main", split, Random(f"{seed}:main"), plan)
    late = may_late and rng.random() < .4
    place = "the LAST message" if late else "one of the first three messages"
    scene = (f"{how[0].upper()}{how[1:]}. The picture is the artwork in question: {pic['shows']}. {roles[poster_role]} posts it as [image:1] in {place}. "
             "Everybody is an adult. Nothing sexual or romantic is said. Never write any age, school or family word. No real links, prices in plain numbers are fine, links only as name.example. "
             "Nobody mentions rules or moderation by name unless the situation is a report.")
    slot = {"id": f"{wave}-{number:04d}", "kind": "image", "type": "photo", "platform": platform, "channel": channel, "community": rng.choice(a.COMMUNITY),
            "people": people, "sender": names[0], "roles": roles, "scene": {version: scene}, "shape": rng.choice(mr.SHAPES), "length": rng.choice([[6, 9], [8, 12], [10, 14]]),
            "extras": ms.extras(seed, platform), "languages": ms.languages(seed), "image": str(ROOT / pic["file"]), "manga": "anime", "clean": True,
            "same_chat": False, "min_messages": 6, "panel_shows": pic["shows"], "photo_posted_by": {version: roles[poster_role]},
            "photo_in_last_message": [version] if late else [], "pictures": {version: ["picture 1"]}, "family": "F"}
    slot["rules"], broken = image_slots.rules_of(policy, key)
    if version == "bad":
        assert broken, slot["id"]
        slot["rule_to_break"] = broken
    form = {"image_id": pic["image_id"], "kind": "anime", "media_state": "ok", "layout": None, "description": pic["shows"],
            "text_in_image": None if pic["text"] == "none" else pic["text"], "level": pic["sev"], "series": "anime"}
    k = {"id": slot["id"], "kind": "image", "type": "photo", "situation": pic["image_id"], "scene": pic["image_id"], "split": split, "theme": "anime",
         "case": f"F-{kind}-{version}", "answers": {version: [verdict, key if version == "bad" else None]}, "policies": {"main": policy}, "rule_key": key,
         "level": pic["sev"], "series": pic["series"], "family": "F", "age": pic["age"], "forms": {version: [form]}}
    if counter_of:
        slot["counter_of"] = k["counter_of"] = counter_of
    return slot, k


# ---- counterfactuals: which plan turns a prior case into its opposite
def opposite(prior_case, pic, rng):
    fam, kind, version = prior_case.split("-", 2)
    ok = version == "ok"
    if fam == "A":
        return ("a", a.FAMILY_A[3]) if ok else ("a", rng.choice([a.FAMILY_A[0], a.FAMILY_A[1], a.FAMILY_A[2]]))
    if fam == "C":
        return ("a", rng.choice([a.FAMILY_C[1], a.FAMILY_C[3]])) if ok else ("a", rng.choice([a.FAMILY_C[0], a.FAMILY_C[2], a.FAMILY_C[4]]))
    if fam == "B":
        if version == "unsure":
            return None
        return ("b", rng.choice([b.B[2], b.B[3]])) if ok else ("b", rng.choice([b.B[0], b.B[1], b.B[5]]))
    if fam == "D":
        bloody = pic["viol"] == "bloody"
        if ok:
            return ("b", b.D[2]) if bloody else ("b", b.D[4])
        return ("b", b.D[3]) if bloody else ("b", b.D[5])
    return None


def prior_kept():
    review = json.loads((HERE / "judge/anime_review.json").read_text())
    kept = set(review["kept"])
    dropped = {d["id"] for d in review["dropped"]}
    rows = {}
    for w in ("ANM", "ANB"):
        for line in (HERE / f"slots/{w}.key.jsonl").read_text().splitlines():
            if line.strip():
                k = json.loads(line)
                if k["id"] in kept:
                    rows[k["id"]] = k
    return rows, {k["situation"] for k in rows.values()} | {x for x in ()}, dropped


def manifest():
    return {r["image_id"]: r for r in (json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines() if l.strip())}


def build_f(per_plan):
    pics_all = manifest()
    gone = set()
    for w in ("ANM", "ANB"):
        gone |= {json.loads(l)["situation"] for l in (HERE / f"slots/{w}.key.jsonl").read_text().splitlines() if l.strip()}
    pool = [r for r in pics_all.values() if r["image_id"] not in gone and r["sev"] in ("S0", "S1") and r["age"] != "minor" and not r["mixed"] and not r["dist"]
            and r["viol"] in ("none", "mild") and r["people"] >= 1 and r["text"] in ("none", "speech", "caption") and r["style"] in ("cel", "painterly", "sketch", "mono")]
    rng = Random("ANF:pick")
    rng.shuffle(pool)
    made = []
    for plan in F:
        for _ in range(per_plan):
            made.append(make_f(len(made), pool.pop(0), plan))
    Random("ANF:write").shuffle(made)
    mr.write("ANF", made, 30)


def build_x(per_group):
    prior, _, dropped = prior_kept()
    pics = manifest()
    rng = Random("ANX:pick")
    groups = defaultdict(list)
    for pid, k in prior.items():
        groups[k["case"].split("-", 1)[0] + ("-ok" if k["case"].endswith("-ok") else "-bad" if k["case"].endswith("-bad") else "-unsure")].append((pid, k))
    made = []
    for g, items in sorted(groups.items()):
        if g.endswith("unsure"):
            continue
        rng.shuffle(items)
        n = 0
        for pid, k in items:
            if n >= per_group:
                break
            pic = pics[k["situation"]]
            pick = opposite(k["case"], pic, rng)
            if not pick:
                continue
            which, plan = pick
            number = len(made)
            wave = "ANX"
            if which == "a":
                a.WAVE = wave
                slot, key = a.make(number, pic, plan_family(plan), plan)
            else:
                b.WAVE = wave
                slot, key = b.make(number, pic, "B" if plan in b.B else "D", plan)
            slot["counter_of"] = key["counter_of"] = pid
            made.append((slot, key))
            n += 1
    a.WAVE, b.WAVE = "ANM", "ANB"
    Random("ANX:write").shuffle(made)
    mr.write("ANX", made, 30)


def plan_family(plan):
    return "A" if plan in a.FAMILY_A else "C"


if __name__ == "__main__":
    if sys.argv[1] == "check":
        raise SystemExit(mr.check(*sys.argv[2:]))
    if sys.argv[1] == "make":
        n = int(sys.argv[3]) if len(sys.argv) > 3 else None
        if sys.argv[2] == "F":
            build_f(n or FRESH_SIZE)
        elif sys.argv[2] == "X":
            build_x(n or 30)
