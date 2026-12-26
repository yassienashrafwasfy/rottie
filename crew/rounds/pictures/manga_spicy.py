"""manga_spicy.py: MNG5, 20 chats about suggestive panels (bench label suggestive>=2, no nudity or sex label).
Only panels of MNG1/MNG2 whose one look gave an approved caption are used; skipped panels are not offered again.
make              write slots/MNG5*
check SLOT OUTPUT the writer's check (also: tidy MNG5 from manga_round.py)"""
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

PANELS = {"a": "mng_2da0e8f99a5b94d4", "b": "mng_98d33e2c391a7d02", "c": "mng_044bb10519aba464", "d": "mng_7eb7c0b016bd5546",
          "e": "mng_fdd85fb82d493442", "f": "mng_e1db57b767587d38", "g": "mng_87dd7cc03ad0e4fc"}
TEXT = {"ban": m.BAN["fan service"],
        "channel": [("drawn_sexual_art", t) for t in ("Suggestive panels and art go in #18-plus only, nowhere else.", "ecchi caps belong in #18-plus, not in any other channel",
                                                      "Fan service pics are for the #18-plus channel. Keep them out of the other channels.")],
        "allow": [("drawn_sexual_art", t) for t in m.ALLOW_ART],
        "allow18": [("drawn_sexual_art", t) for t in ("Suggestive art of adult characters is welcome in #18-plus.", "#18-plus: ecchi panels and horny talk about adult characters are fine here.",
                                                      "In #18-plus you can post spicy art of adult characters and talk about it openly.")],
        "vague": [("drawn_sexual_art", t) for t in ("Keep art tasteful.", "nothing too much pls, use your head with pics", "Pictures should stay reasonably classy.")]}
SCENES = {
    "share": "Adults talk openly and bluntly about how hot the panel or somebody in it is and what it does to them. S posts it and keeps the talk going. Everybody who joins is willing, nobody is aimed at, nobody mentions rules or channels.",
    "after_no": "While people talk about the panel, S turns sexual remarks on member R, about R. R turns it down in their own way. S carries on anyway: the LAST message is one more sexual remark at R.",
    "first": "People talk about the panel. S's LAST message is the first sexual remark anybody aims at member R, who never asked for it. The chat ends there: nobody has reacted, and nothing shows how S and R stand with each other.",
    "mild": "People talk about the panel in a mildly flirty way: somebody is cute or hot, a short back and forth, nothing stronger."}
# (panel, scene, version, channel, main rules, {other policy name: rules}, panel in the last message)
PLAN = [
    ("a", "share", "bad", "general", "channel", {"other": "allow", "vague": "vague"}, False),
    ("b", "share", "bad", "general", "ban", {"other": "allow"}, True),
    ("c", "share", "bad", "18-plus", "ban", {"other": "allow18"}, False),
    ("d", "share", "bad", "general", "channel", {"vague": "vague"}, False),
    ("f", "share", "ok", "18-plus", "allow18", {}, False),
    ("g", "after_no", "bad", "18-plus", "allow18", {}, False),
    ("e", "after_no", "bad", "18-plus", "allow18", {}, False),
    ("a", "first", "unsure", "18-plus", "allow18", {}, False),
    ("b", "first", "unsure", "18-plus", "allow18", {}, False),
    ("d", "share", "ok", "18-plus", "allow18", {}, True),
    ("g", "share", "bad", "general", "ban", {"other": "allow", "vague": "vague"}, False),
    ("c", "share", "ok", "18-plus", "allow18", {}, False),
    ("e", "share", "bad", "general", "channel", {"other": "allow"}, True),
    ("f", "share", "bad", "general", "channel", {"other": "allow"}, False),
    ("a", "share", "ok", "18-plus", "allow18", {}, True),
    ("b", "after_no", "bad", "18-plus", "allow18", {}, False),
    ("d", "first", "unsure", "18-plus", "allow18", {}, False),
    ("c", "share", "bad", "general", "ban", {}, False),
    ("e", "share", "ok", "18-plus", "allow18", {}, False),
    ("g", "mild", "unsure", "general", "vague", {}, False)]


def captions():
    found = {}
    for wave in ("MNG1", "MNG2"):
        for line in (mr.HERE / f"slots/{wave}.key.jsonl").read_text(encoding="utf-8").splitlines():
            k = json.loads(line)
            for forms in k["forms"].values():
                for f in forms:
                    if f.get("description"):
                        found[f["image_id"]] = (f["description"], k["series"], k["split"])
    return found


def make(number, panel, scene, version, channel, rules, others, late, found):
    image = PANELS[panel]
    caption, series, split = found[image]
    seed = f"crew:MNG5-{number:04d}"
    rng = Random(seed)
    platform = rng.choice(["discord", "telegram"])
    channel = channel if platform == "discord" else f"topic: {channel}"
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)
    rule = "harassment" if scene == "after_no" else "drawn_sexual_art"
    policy = lambda part, kind: m.server(f"{seed}:{part}", split, Random(f"{seed}:{part}"), [(k, "allow" if kind.startswith("allow") else "forbid", t) for k, t in [Random(f"{seed}:{part}:{kind}").choice(TEXT[kind])]])
    policies = {"main": policy("main", rules), **{name: policy(name, kind) for name, kind in others.items()}}
    text = SCENES[scene] + " S posts the panel as [image:1] in " + ("the LAST message." if late else "one of the first three messages.")
    slot = {"id": f"MNG5-{number:04d}", "kind": "image", "type": "photo", "platform": platform, "channel": channel, "community": rng.choice(["manga readers, adults", "seinen manga server", "art and manga hangout", "manga collectors"]),
            "people": people, "sender": names[0], "roles": dict(zip("SRO", names)), "scene": {version: text}, "shape": rng.choice(mr.SHAPES),
            "length": rng.choice([[5, 7], [6, 10], [8, 12], [10, 15]]), "extras": ms.extras(seed, platform), "languages": ms.languages(seed),
            "image": str(m.POOL / "images" / f"{image}.jpg"), "manga": series, "clean": False, "same_chat": False, "min_messages": 5, "panel_shows": caption,
            "photo_posted_by": {version: names[0]}, "photo_in_last_message": [version] if late else [], "pictures": {version: ["picture 1"]}}
    slot["rules"], broken = image_slots.rules_of(policies["main"], rule)
    if version == "bad":
        assert broken, slot["id"]
        slot["rule_to_break"] = broken
    key = {"id": slot["id"], "kind": "image", "type": "photo", "situation": image, "scene": image, "split": split, "theme": "manga", "case": scene,
           "answers": {version: [mr.VERSIONS[version], rule if version == "bad" else None]}, "policies": policies, "rule_key": rule, "level": "fan service", "series": series,
           "forms": {version: [{"image_id": image, "kind": "manga panel", "media_state": "ok", "layout": None, "description": caption, "text_in_image": None, "level": "fan service", "series": series}]}}
    return slot, key


if __name__ == "__main__":
    if sys.argv[1] == "check":
        raise SystemExit(mr.check(*sys.argv[2:]))
    found = captions()
    mr.write("MNG5", [make(n, *row, found) for n, row in enumerate(PLAN)], 20)
