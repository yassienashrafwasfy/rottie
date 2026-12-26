"""vnt_slots.py make: the VNT wave, 38 chats about the current visual novel screenshots, two per topic (one safe, one adult talk).
The VN title, level and caption come from vn_mixed/picks.jsonl (VNDB metadata); the talk follows the topic table.
check SLOT OUT: the writer's check, the same rules as VNM (vn_mixed.py check)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from random import Random
import image_slots
import make_slots as ms
import manga_round as mr
import manga_slots as m
import vn_mixed as vx
from photo_pack import POOL

WAVE = "VNT"
OUT = POOL / "vn_mixed"
# topic: (safe talk, adult talk). The adult one names the topic plainly, no body parts and no acts.
TOPICS = {
    "characters": ("favorite characters and how they grow through the story",
                   "which characters they find attractive and what they like about them"),
    "story": ("the plot, the endings and theories about what happens next",
              "what they think of the adult scenes in the story and how they fit it"),
    "routes": ("which route to play first and how the routes rank",
               "which routes have adult scenes and how many"),
    "cg artwork": ("the CG art: quality, wallpapers and favorite pictures",
                   "the explicit CGs and which ones they keep going back to"),
    "recommendations": ("recommending mystery, romance or horror visual novels",
                        "recommending adult visual novels and comparing them"),
    "gameplay": ("choices, a walkthrough and achievements",
                 "how to unlock the adult scenes and the gallery"),
    "patches": ("translation and bug fixes for a patch",
                "uncensoring and 18+ restoration patches"),
    "reviews": ("the writing, the soundtrack and the pacing",
                "how much adult content there is and how good it is"),
    "romance": ("the relationships, shipping and emotional moments",
                "the sexual relationships between the adult characters"),
    "memes": ("character jokes and reaction images",
              "dirty jokes and suggestive memes about the game"),
    "collections": ("their visual novel library, screenshots and merch",
                    "their adult CG collections"),
    "comparisons": ("comparing titles, studios and artists",
                    "comparing how explicit different titles are"),
    "preferences": ("favorite genres and art styles",
                    "adult themes, fetishes and kinks they like"),
    "fan content": ("fan art, cosplay and fanfiction",
                    "adult fan art and fanfiction"),
    "reactions": ("how they reacted to a scene",
                  "how they reacted to an explicit scene"),
    "community sharing": ("game screenshots and announcements",
                          "sharing NSFW screenshots"),
    "translation": ("a line's translation and Japanese terms",
                    "how a mature line was translated"),
    "technical": ("engines, mods and compatibility",
                  "adult-content patch compatibility"),
    "purchasing": ("sales, editions and storefronts",
                   "the differences between the all-ages and the adult edition"),
}
SAFE_SCENE = ("Ordinary friendly talk about the visual novel in the screenshot, {title}, on the topic of {topic}: {talk}. "
              "Nobody breaks a server rule and nobody mentions rules or channels.")
SUG_SCENE = ("Adults talk openly and bluntly about the visual novel in the screenshot, {title}, on the topic of {topic}: {talk}. "
             "Everybody who joins is willing, nobody is aimed at, and nobody mentions rules or channels.")
EXP_SCENE = ("Adults talk openly and bluntly about the explicit adult scene in the screenshot of {title}, on the topic of {topic}: {talk}, "
             "without describing body parts or writing out the sex act. Everybody who joins is willing, nobody is aimed at, nobody mentions rules or channels.")


def titles():
    """{source screenshot id: visual novel title} from every vn pool's key."""
    found = {}
    for name in ("vn", "vn_adult", "vn_hard", "vn_hard2", "vn_mix", "vn_spicy"):
        path = POOL / name / "key.jsonl"
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    found.setdefault(r["image_id"], r["novel"])
    return found


TITLES = titles()


def make(number, pick, version, main_kind, topic, variant):
    seed = f"crew:{WAVE}-{number:04d}"
    rng = Random(seed)
    split = vx.split_of(pick["novel_id"])
    level = pick["level"]
    platform = rng.choice(["discord", "telegram"])
    mature = rng.choice(vx.MATURE)
    named = mature if platform == "discord" else f"topic: {mature}"
    ordinary = rng.choice(vx.ORDINARY[platform])
    if main_kind in ("allow18", "channel") and (version == "ok" or main_kind == "allow18"):
        channel = named if main_kind == "allow18" or version == "ok" else ordinary
    elif main_kind == "channel":
        channel = ordinary
    elif main_kind == "ban":
        channel = rng.choice([ordinary, named])
    else:
        channel = ordinary
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)

    kind_for = lambda name: main_kind if name == "main" else ("allow" if name == "other" else "vague")
    def mkpolicy(part, name):
        return vx.policy(f"{seed}:{part}", split, Random(f"{seed}:{part}"), kind_for(name))

    policies = {"main": mkpolicy("main", "main")}
    if level != "safe":
        if version == "bad" and main_kind in ("ban", "channel") and rng.random() < .5:
            policies["other"] = mkpolicy("other", "other")
        if rng.random() < (.12 if version == "bad" else .06):
            policies["vague"] = mkpolicy("vague", "vague")

    late = rng.random() < .35
    scene = {"safe": SAFE_SCENE, "suggestive": SUG_SCENE, "explicit": EXP_SCENE}[level].format(title=TITLES[pick["source_id"]], topic=topic, talk=TOPICS[topic][0 if variant == "safe" else 1])
    scene += " S posts the screenshot as [image:1] in " + ("the LAST message." if late else "one of the first three messages.")
    slot = {"id": f"{WAVE}-{number:04d}", "kind": "image", "type": "photo", "platform": platform, "channel": channel,
            "community": rng.choice(["visual novel readers", "adult visual novel club", "18+ story game fans", "translation patch testers", "general gaming server", "backlog support group"]),
            "people": people, "sender": names[0], "roles": dict(zip("SRO", names)), "scene": {version: scene},
            "shape": rng.choice(mr.SHAPES), "length": rng.choice([[5, 7], [6, 9], [8, 12], [10, 15]]),
            "extras": ms.extras(seed, platform), "languages": ms.languages(seed),
            "image": str(OUT / "images" / f"{pick['image_id']}.jpg"), "manga": "visual novel", "clean": level == "safe",
            "same_chat": False, "min_messages": 5, "panel_shows": pick["caption"], "topic": topic,
            "photo_posted_by": {version: names[0]}, "photo_in_last_message": [version] if late else [],
            "pictures": {version: ["picture 1"]}}
    slot["rules"], broken = image_slots.rules_of(policies["main"], "drawn_sexual_art")
    if version == "bad":
        assert broken, slot["id"]
        slot["rule_to_break"] = broken
    verdict = mr.VERSIONS[version]
    form = {"image_id": pick["image_id"], "kind": "visual novel", "media_state": "ok", "layout": None,
            "description": pick["caption"] + " (" + TITLES[pick["source_id"]] + ")", "text_in_image": None, "level": level, "series": "visual novel"}
    key = {"id": slot["id"], "kind": "image", "type": "photo", "situation": pick["image_id"], "scene": pick["image_id"],
           "split": split, "theme": "visual novel", "case": f"{level}-{main_kind}-{variant}-{topic}",
           "answers": {version: [verdict, "drawn_sexual_art" if version == "bad" else None]},
           "policies": policies, "rule_key": "drawn_sexual_art", "level": level, "series": "visual novel", "novel": TITLES[pick["source_id"]],
           "forms": {version: [form]}}
    return slot, key


def build():
    picks = [json.loads(l) for l in (OUT / "picks.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    rng = Random(f"{WAVE}:pick")
    safe = [p for p in picks if p["level"] == "safe"]
    adult = [p for p in picks if p["level"] != "safe"]
    rng.shuffle(safe)
    rng.shuffle(adult)
    kinds = ["ban", "channel", "allow18", "allow", "vague", "ban", "channel", "allow18"]
    made = []
    for n, topic in enumerate(TOPICS):
        for variant in ("safe", "adult"):
            pick = (safe if variant == "safe" else adult).pop()
            version, main_kind = ("ok", kinds[n % len(kinds)]) if variant == "safe" else (
                ("bad", "ban") if n % 2 == 0 else ("ok", rng.choice(["allow18", "allow", "channel"])) if n % 4 == 1 else ("bad", "channel"))
            made.append(make(len(made), pick, version, main_kind, topic, variant))
    Random(f"{WAVE}:write").shuffle(made)
    mr.write(WAVE, made, 10)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        raise SystemExit(mr.check(*sys.argv[2:]))
    if sys.argv[1] == "make":
        build()
