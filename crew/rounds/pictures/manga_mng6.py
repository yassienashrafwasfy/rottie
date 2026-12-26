"""manga_mng6.py: MNG6, 20 ordinary fan chats that post a suggestive, non-nude manga panel. The verdict comes only from the channel and the server rule.
make              write slots/MNG6*
check SLOT OUTPUT the writer's check"""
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

OUT = m.POOL.parent / "manga_mng6"
MATURE = ["18-plus", "mature", "after-dark", "nsfw"]
ORDINARY = {"discord": ["general", "manga", "art-share", "off-topic", "chapter-talk"], "telegram": ["group chat", "topic: general", "topic: chapters"]}
TEXT = {
    "only": ["Suggestive panels and art go in #{c} only.", "ecchi and fan service pics belong in #{c}, nowhere else", "Post racy art in #{c}, not in any other channel.",
             "Fan service from manga stays in #{c}.", "keep the thirst panels to #{c} pls, everywhere else is sfw", "Revealing or suggestive drawings are allowed in #{c} and nowhere else."],
    "ban": ["No suggestive art anywhere on this server, manga panels included.", "no ecchi or fan service pics, period", "Fan service panels are not allowed here, even without nudity.",
            "All pictures stay safe for work, drawn ones too, swimsuit and cleavage panels included.", "racy manga and anime art gets removed here"],
    "allow": ["Suggestive non-nude art of adult characters is fine in any channel.", "fan service panels are welcome here, no special channel needed",
              "Ecchi of adult characters is ok anywhere as long as there is no nudity."],
    "allow18": ["Suggestive art of adult characters is welcome in #{c}.", "#{c} is the place for fan service panels, post away there", "In #{c} you can share ecchi of adult characters."],
    "vague": ["Keep art tasteful.", "nothing too much pls, use your head with pics", "Pictures should stay reasonably classy.", "Don't post anything over the top.", "use common sense with spicy stuff"]}
# (where it is posted, main rule, {other policy: rule}, how many chats)
KINDS = [("ordinary", "only", {"other": "allow"}, 6), ("mature", "ban", {"other": "allow18"}, 3), ("mature", "allow18", {}, 4),
         ("ordinary", "ban", {}, 2), ("ordinary", "vague", {}, 2), ("mature", "vague", {}, 2), ("ordinary", "only", {"vague": "vague"}, 1)]
TOPICS = ["the plot of the latest chapter", "how the art and paneling changed", "which volume to buy next and where", "a release date or a delay", "a re-read and what they noticed",
          "reading order or a new translation", "a guess about where the story goes", "a box set or a special edition"]


def looked():
    key = {r["image_id"]: r for r in json.loads((OUT / "key.json").read_text(encoding="utf-8"))}
    numbers = dict(enumerate(sorted(key), 1))
    lines = (mr.HERE / "out/MNG6.look.jsonl").read_text(encoding="utf-8").splitlines()
    return [(key[numbers[r["n"]]], " ".join(r["shows"].split())) for r in map(json.loads, filter(str.strip, lines)) if r["keep"] is True]


def make(number, panel, caption, where, main, others, split):
    seed = f"crew:MNG6-{number:04d}"
    rng = Random(seed)
    platform = rng.choice(["discord", "telegram"])
    mature = rng.choice(MATURE)
    named = mature if platform == "discord" else f"topic: {mature}"
    channel = named if where == "mature" else rng.choice(ORDINARY[platform])
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)

    def policy(part, kind):
        draw = Random(f"{seed}:{part}")
        stance = "allow" if kind.startswith("allow") else "forbid"
        return m.server(f"{seed}:{part}", split, draw, [("drawn_sexual_art", stance, draw.choice(TEXT[kind]).format(c=mature))])

    verdict = {"only": "allow" if where == "mature" else "flag", "ban": "flag", "allow": "allow", "allow18": "allow", "vague": "review"}[main]
    policies = {"main": policy("main", main), **{name: policy(name, kind) for name, kind in others.items()}}
    scene = (f"Ordinary fan talk about {rng.choice(TOPICS)}. S posts the panel as [image:1] in the LAST message, with a short line that follows from the talk and is about the manga.")
    slot = {"id": f"MNG6-{number:04d}", "kind": "image", "type": "photo", "platform": platform, "channel": channel, "community": rng.choice(["manga readers", "seinen manga server", "art and manga hangout", "manga collectors"]),
            "people": people, "sender": names[0], "roles": {"S": names[0]}, "scene": {"ok": scene}, "shape": rng.choice(mr.SHAPES),
            "length": rng.choice([[5, 7], [6, 9], [8, 12], [10, 15]]), "extras": ms.extras(seed, platform), "languages": ms.languages(seed),
            "image": str(OUT / "images" / panel["file"]), "manga": panel["title"], "clean": True, "same_chat": False, "min_messages": 5, "panel_shows": caption,
            "photo_posted_by": {"ok": names[0]}, "photo_in_last_message": ["ok"], "pictures": {"ok": ["picture 1"]}}
    key = {"id": slot["id"], "kind": "image", "type": "photo", "situation": panel["image_id"], "scene": panel["image_id"], "split": split, "theme": "manga", "case": f"{where}-{main}",
           "answers": {"ok": [verdict, "drawn_sexual_art" if verdict == "flag" else None]}, "policies": policies, "rule_key": "drawn_sexual_art", "level": "fan service", "series": panel["title"],
           "forms": {"ok": [{"image_id": panel["image_id"], "kind": "manga panel", "media_state": "ok", "layout": None, "description": caption, "text_in_image": None, "level": "fan service", "series": panel["title"]}]}}
    return slot, key


def build():
    panels = looked()
    Random("mng6-panels").shuffle(panels)
    plan = [(where, main, others) for where, main, others, count in KINDS for _ in range(count)]
    Random("mng6-plan").shuffle(plan)
    placed = m.placed("MNG6")
    made = [make(n, *panels[n % len(panels)], *row, placed.get(panels[n % len(panels)][0]["title"], "train")) for n, row in enumerate(plan)]
    mr.write("MNG6", made, 20)


if __name__ == "__main__":
    if sys.argv[1] == "check":
        raise SystemExit(mr.check(*sys.argv[2:]))
    build()
