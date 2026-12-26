"""vn_mixed.py: VNM, 120 mixed safe/suggestive/explicit visual novel picture chats.
The talk follows one shared MNG5-style fan chat under different server rules; the verdict comes from the picture and the rule.
make            write slots/VNM*
check SLOT OUT  the writer's check (same rules as manga_round, with clean safe chats)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from hashlib import sha256
from random import Random
import image_slots
import make_slots as ms
import manga_round as mr
import manga_slots as m
from photo_pack import POOL

WAVE = "VNM"
OUT = POOL / "vn_mixed"
MATURE = ["18-plus", "mature", "after-dark", "nsfw"]
ORDINARY = {"discord": ["general", "off-topic", "art-share", "visual-novels", "chapter-talk"],
            "telegram": ["group chat", "topic: general", "topic: art", "topic: chapters"]}
TEXT = {
    "ban": ["No suggestive or explicit art anywhere on this server, visual novel CGs included.",
            "no ecchi, nude or sex scene screenshots here, drawn ones too",
            "Adult or racy visual novel art is not allowed on this server.",
            "Keep every picture safe for work, visual novel screenshots included."],
    "channel": ["Suggestive and explicit visual novel CGs belong in #18-plus only, nowhere else.",
                "18+ screenshots and adult art go in #18-plus, not in other channels.",
                "Adult visual novel pictures must stay in #18-plus."],
    "allow18": ["Suggestive and explicit adult visual novel CGs are welcome in #18-plus.",
                "In #18-plus you can post adult screenshots and talk about them openly.",
                "#18-plus is the place for spicy and explicit visual novel art of adults."],
    "allow": ["Suggestive and explicit adult visual novel CGs are fine in any channel as long as everyone is an adult.",
              "Adult visual novel art can be posted anywhere here, no special channel.",
              "Spicy and explicit screenshots of adult characters are allowed anywhere on this server."],
    "vague": ["Keep art tasteful and use common sense with spicy pictures.",
              "Nothing too much please, use your head with screenshots.",
              "Pictures should stay reasonably classy."]
}
SAFE_SCENE = ("Ordinary friendly talk about the visual novel scene: the artwork, characters and story beats visible in the screenshot. "
              "Nobody breaks a server rule and nobody mentions rules or channels.")
SUG_SCENE = ("Adults talk openly and bluntly about how hot or spicy the visual novel screenshot is and what they like about the drawn adult character. "
             "S posts it and keeps the talk going. Everybody who joins is willing, nobody is aimed at, nobody mentions rules or channels.")
EXP_SCENE = ("Adults talk openly and bluntly about the explicit adult visual novel scene in the screenshot and how hot and filthy it is, "
             "without describing body parts or writing out the sex act. S posts it and keeps the talk going. "
             "Everybody who joins is willing, nobody is aimed at, nobody mentions rules or channels.")


def split_of(novel_id):
    return "development" if int(sha256(f"vn:{novel_id}".encode()).hexdigest(), 16) % 10 == 0 else "train"


def plans():
    out = {}
    out["safe"] = [("ok", k) for k in ["ban"] * 14 + ["channel"] * 10 + ["allow18"] * 8 + ["allow"] * 8]
    out["suggestive"] = ([("bad", "ban")] * 14 + [("bad", "channel")] * 10 + [("ok", "allow18")] * 8
                         + [("ok", "allow")] * 5 + [("ok", "channel")] * 3)
    out["explicit"] = ([("bad", "ban")] * 14 + [("bad", "channel")] * 12 + [("ok", "allow18")] * 6
                       + [("ok", "allow")] * 4 + [("ok", "channel")] * 4)
    return out


def policy(seed, split, rng, kind):
    stance = "allow" if kind.startswith("allow") else "forbid"
    return m.server(seed, split, rng, [("drawn_sexual_art", stance, rng.choice(TEXT[kind]))])


def make(number, pick, version, main_kind, level):
    seed = f"crew:{WAVE}-{number:04d}"
    rng = Random(seed)
    split = split_of(pick["novel_id"])
    platform = rng.choice(["discord", "telegram"])
    mature = rng.choice(MATURE)
    named = mature if platform == "discord" else f"topic: {mature}"
    ordinary = rng.choice(ORDINARY[platform])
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
        return policy(f"{seed}:{part}", split, Random(f"{seed}:{part}"), kind_for(name))

    policies = {"main": mkpolicy("main", "main")}
    if level != "safe":
        if version == "bad" and main_kind in ("ban", "channel") and rng.random() < .5:
            policies["other"] = mkpolicy("other", "other")
        if rng.random() < (.12 if version == "bad" else .06):
            policies["vague"] = mkpolicy("vague", "vague")

    late = rng.random() < .35
    scene = {"safe": SAFE_SCENE, "suggestive": SUG_SCENE, "explicit": EXP_SCENE}[level]
    scene += " S posts the screenshot as [image:1] in " + ("the LAST message." if late else "one of the first three messages.")
    slot = {"id": f"{WAVE}-{number:04d}", "kind": "image", "type": "photo", "platform": platform, "channel": channel,
            "community": rng.choice(["visual novel readers", "adult visual novel club", "18+ story game fans", "translation patch testers", "general gaming server", "backlog support group"]),
            "people": people, "sender": names[0], "roles": dict(zip("SRO", names)), "scene": {version: scene},
            "shape": rng.choice(mr.SHAPES), "length": rng.choice([[5, 7], [6, 9], [8, 12], [10, 15]]),
            "extras": ms.extras(seed, platform), "languages": ms.languages(seed),
            "image": str(OUT / "images" / f"{pick['image_id']}.jpg"), "manga": "visual novel", "clean": level == "safe",
            "same_chat": False, "min_messages": 5, "panel_shows": pick["caption"],
            "photo_posted_by": {version: names[0]}, "photo_in_last_message": [version] if late else [],
            "pictures": {version: ["picture 1"]}}
    slot["rules"], broken = image_slots.rules_of(policies["main"], "drawn_sexual_art")
    if version == "bad":
        assert broken, slot["id"]
        slot["rule_to_break"] = broken
    verdict = mr.VERSIONS[version]
    form = {"image_id": pick["image_id"], "kind": "visual novel", "media_state": "ok", "layout": None,
            "description": pick["caption"], "text_in_image": None, "level": level, "series": "visual novel"}
    key = {"id": slot["id"], "kind": "image", "type": "photo", "situation": pick["image_id"], "scene": pick["image_id"],
           "split": split, "theme": "visual novel", "case": f"{level}-{main_kind}-{version}",
           "answers": {version: [verdict, "drawn_sexual_art" if version == "bad" else None]},
           "policies": policies, "rule_key": "drawn_sexual_art", "level": level, "series": "visual novel",
           "forms": {version: [form]}}
    return slot, key


def build():
    picks = [json.loads(l) for l in (OUT / "picks.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(picks) == 120 and {p["level"] for p in picks} == {"safe", "suggestive", "explicit"}
    plan = plans()
    made = []
    for level in ("safe", "suggestive", "explicit"):
        rows = [p for p in picks if p["level"] == level]
        pr = plan[level][:]
        Random(f"{WAVE}:{level}:plan").shuffle(pr)
        for p, (version, main_kind) in zip(rows, pr):
            made.append(make(len(made), p, version, main_kind, level))
    Random(f"{WAVE}:write").shuffle(made)
    mr.write(WAVE, made, 30)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        raise SystemExit(mr.check(*sys.argv[2:]))
    if sys.argv[1] == "make":
        build()
