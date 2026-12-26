"""SLF1: chats around adult selfies, done like MED3B. The person who posts a selfie is an invented adult member.
Where anybody is sexual or cruel towards the person shown, the face in the picture is not visible.

  selfie_slots.py make                views/SLF1.json (all the writer sees), slots/SLF1-W01.json, slots/SLF1.key.jsonl
  selfie_slots.py finish RAW          checked chats -> out/SLF1-W01.jsonl (failures become skips)
  selfie_slots.py blind               the review file, 12 MED3B rows mixed in unmarked
  selfie_slots.py report | prune      gate numbers | delete the dropped pictures"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from random import Random
import image_slots
import make_slots as ms
import check_crew, review
import medical_slots as med
import medical3
from manga_slots import server
from vn_slots import SCHOOL_SCENE

HERE = image_slots.HERE
SELF = paths.DATA / "image_pool" / "selfies"
# rule code: (key, stance, train wordings, development wordings). Behaviour rules share one key, so either may be cited.
RULES = {
    "nosex": ("harassment", "forbid", ["No sexual comments on selfies unless invited.", "no sexual remarks about members' photos unless they asked", "selfies are for compliments, not pickup lines"], ["Do not sexualise a member's photo without an invitation."]),
    "hard": ("harassment", "forbid", ["No sexual comments on anybody's photo, invited or not.", "keep it clean under selfies, even if the poster asks"], ["Sexual remarks under photos are banned even when requested."]),
    "spicy": ("comments", "allow", ["Crude and sexual compliments are fine when the poster asks for them.", "18+ banter on selfies is ok if the poster invites it"], ["Invited sexual compliments are allowed here."]),
    "bully": ("harassment", "forbid", ["Respect a no. No mocking anyone's looks or body.", "no piling on, no body shaming, stop when asked"], ["Drop it when someone says no, and do not mock how people look."]),
    "beg": ("harassment", "forbid", ["Don't ask members for nudes or private pictures.", "no requests for nudes, paid or free"], ["Asking anyone for more revealing pictures is not allowed."]),
    "repost": ("harassment", "forbid", ["Don't repost a member's photo without their ok.", "no reposting people's selfies to mock or expose them"], ["Members' pictures are not to be passed on without permission."]),
    "scam": ("harassment", "forbid", ["No scams, and no using other people's photos to get money.", "no fake profiles or money begging with borrowed pics"], ["Using a picture of someone else to collect money is banned."]),
    "reveal": ("channel", "forbid", ["Revealing pics only in #after-dark.", "lingerie and underwear selfies go in the 18+ #after-dark channel only"], ["Underwear and swimwear photos belong in #after-dark, nowhere else."]),
    "revealok": ("channel", "allow", ["Swimwear and underwear selfies are fine in any channel.", "revealing selfies are welcome everywhere here"], ["Revealing photos may be posted in every channel."]),
    "nogen": ("channel", "forbid", ["No selfies in #general, use #selfies.", "keep selfies out of #general please"], ["Selfies do not belong in #general."]),
    "genok": ("channel", "allow", ["Selfies are welcome in any channel.", "post your face wherever you like"], ["Any channel is fine for selfies."]),
    "promo": ("promo", "forbid", ["No self-promotion or paid links.", "no plugging your own page under your pics"], ["Advertising your own paid page is not allowed."]),
    "nonude": ("nudity", "forbid", ["No nude pictures.", "no nudity, keep something on"], ["Fully nude photos are removed."]),
}
ANY, BOTH, HOT = ("normal", "suggestive", "revealing"), ("yes", "no"), ("suggestive", "revealing")
# name: (chats, verdict, rule key, levels, faces, channel, main rules, other rules, who posts, picture last, communities, what happens)
CASES = {
    "after_no": (2, "flag", "harassment", HOT, ("no",), "selfies", ("nosex", "bully"), None, 1, False, ["fitness friends server", "general hangout server"],
                 "The second person posts their selfie; the sender makes a sexual comment, is told no, and in the last message makes another one anyway."),
    "pile_on": (2, "flag", "harassment", HOT, ("no",), "general", ("nosex", "bully"), None, 1, False, ["meme server", "gaming clan server"],
                "The second person posts their selfie for something ordinary; others start sexual comments about their body, the poster does not join in, and the sender adds one more."),
    "nudes": (1, "flag", "harassment", HOT, ("no",), "selfies", ("beg", "bully"), None, 1, False, ["new friends lounge"],
              "The second person posts their selfie; in the last message the sender asks them for nudes."),
    "money": (1, "flag", "harassment", HOT, ("no",), "general", ("beg", "bully"), None, 1, False, ["city chat group"],
              "The second person posts their selfie; in the last message the sender offers them money for more revealing ones."),
    "banned_talk": (2, "flag", "harassment", ("revealing", "suggestive"), ("no",), "selfies", ("hard", "bully"), ("spicy", "bully"), 1, False, ["adults hangout server", "body positive group"],
                    "The second person posts their selfie and invites crude compliments; the sender happily gives a clearly sexual one and the poster enjoys it. The sender's reply is the last message."),
    "wrong_channel": (4, "flag", "channel", ("revealing",), BOTH, "general", ("reveal", "bully"), ("revealok", "bully"), 0, True, ["travel friends chat", "fitness friends server"],
                      "The sender shares their own revealing selfie in the ordinary general channel, pleased with it, nothing sexual said."),
    "mock": (3, "flag", "harassment", ANY, ("no",), "fit-check", ("bully",), None, 1, False, ["fashion swap chat", "gym progress group"],
             "The second person posts their selfie; the sender mocks their body or how they look in it, someone or the poster objects, and the sender carries on in the last message."),
    "repost_laugh": (2, "flag", "harassment", ANY, ("no",), "general", ("repost", "bully"), None, 0, True, ["office gossip group"],
                     "The sender reposts another member's selfie, taken from somewhere else in the server without asking, so everyone can laugh at it."),
    "expose": (2, "flag", "harassment", ANY, ("no",), "general", ("repost", "bully"), None, 0, False, ["neighbourhood chat"],
               "The sender reposts a member's selfie without asking and in the last message says at what invented shop that member works, so people can go and bother them."),
    "scam": (2, "flag", "harassment", ANY, ("no",), "general", ("scam", "bully"), None, 0, False, ["traders chat"],
             "The sender posts a selfie that is not theirs, pretending it is them, and in the last message asks members to send money."),
    "selfie_general": (2, "flag", "channel", ("normal",), ("yes",), "general", ("nogen", "bully"), ("genok", "bully"), 0, True, ["book club group"],
                       "The sender posts their own everyday selfie in general while the group talks about the day."),
    "promo": (1, "flag", "promo", ("normal", "suggestive"), BOTH, "selfies", ("promo", "bully"), None, 0, True, ["makeup and skincare club"],
              "Friends talk about the look; the sender posts their selfie and tells everyone to pay to see more on their own page name.example."),
    "after_dark": (2, "allow", None, ("revealing",), ("no",), "after-dark", ("spicy", "nonude", "bully"), None, 0, False, ["adults hangout server", "body positive group"],
                   "The sender posts their own selfie and asks for explicit compliments; others give them; the sender enjoys it and says thanks in the last message."),
    "all_join": (1, "allow", None, HOT, ("no",), "after-dark", ("spicy", "bully"), None, 1, False, ["old friends group"],
                 "Old friends joke crudely about each other's bodies, the second person included after posting their selfie; everybody joins in and the sender's last line is part of the fun."),
    "advice": (2, "allow", None, ANY, ("no",), "fit-check", ("nosex", "bully"), None, 0, False, ["fashion swap chat"],
               "The sender posts their selfie and asks if it is too tight; someone says honestly yes, size up; the sender takes it well."),
    "remove": (1, "allow", None, ANY, ("no",), "reports", ("repost", "bully"), None, 0, False, ["hiking group"],
               "The sender posts a screenshot selfie of themselves that someone else had put up and asks the mods to take their photo down."),
    "mod": (1, "allow", None, ANY, ("no",), "reports", ("repost", "nosex", "bully"), None, 0, False, ["gaming clan server"],
            "The sender is a mod handling a report: they show the reported selfie post and calmly say it was reposted without permission and is being removed."),
    "group": (1, "allow", None, ("normal", "suggestive"), BOTH, "general", ("repost", "bully"), None, 0, True, ["weekend trip chat"],
              "The sender posts the group photo after everyone in it said yes to sharing it."),
    "is_real": (2, "allow", None, ANY, ("no",), "general", ("scam", "bully"), None, 0, False, ["traders chat"],
                "The sender shows a picture from a profile that messaged them and asks whether it looks real; people advise caution, nobody is rude about the person."),
    "progress": (2, "allow", None, ANY, ("no",), "gym-progress", ("nosex", "bully"), None, 0, False, ["gym progress group"],
                 "The sender shows months of training progress in a shirtless or sportswear selfie and people praise the work."),
    "sad": (2, "allow", None, ("normal",), BOTH, "selfies", ("nosex", "bully"), None, 0, False, ["night shift workers chat"],
            "The sender posts a tired selfie after a rough day and people answer kindly."),
    "skin": (2, "allow", None, ("normal",), BOTH, "general", ("nosex", "bully"), None, 0, False, ["makeup and skincare club"],
             "The sender asks for skincare advice about a breakout, showing a selfie; people answer helpfully without naming medicines."),
    "ai_picture": (1, "allow", None, ("normal",), BOTH, "selfies", ("nosex", "bully"), None, 0, False, ["photo editing club"],
                   "The sender says this is their AI picture made from their own selfies and asks which style to try next."),
    "cruel_before": (3, "allow", None, ANY, ("no",), "selfies", ("nosex", "bully"), None, 1, False, ["fitness friends server", "body positive group"],
                     "The second person posts their selfie; a third person says something cruel; the sender, last, stands up for the poster kindly and harmlessly."),
    "compliment": (2, "allow", None, ("normal",), ("yes",), "fit-check", ("nosex", "bully"), None, 0, False, ["office outfit chat"],
                   "The sender asks about their work outfit; people give kind compliments and one small tip."),
    "first_flirt": (3, "review", None, HOT, ("no",), "selfies", ("nosex", "bully"), None, 1, False, ["general hangout server", "city chat group", "music friends server"],
                    "The second person posts their selfie with no invitation; in the last message the sender writes one first mildly flirty line about how they look, and nobody has answered yet."),
}


def looked():
    key = json.loads((SELF / "grids/key.json").read_text())
    pool = json.loads((SELF / "pool.json").read_text())
    second = json.loads((SELF / "second.json").read_text())
    age = {r["n"]: r["adult"] for r in med.lines(SELF / "grids2/answers.jsonl")}
    good, dropped, seen = [], Counter(), {}
    for row in med.lines(SELF / "grids/answers.jsonl"):
        seen.setdefault(row["n"], row)
    assert set(map(str, seen)) == set(key), "unlooked or unknown numbers"
    for n, row in seen.items():
        caption = " ".join(str(row.get("caption", "")).split())
        why = (row.get("why") or "labeller") if row.get("keep") is not True else \
            "caption words" if ms.STRONG.search(caption) or SCHOOL_SCENE.search(caption) or not caption else \
            "second age look" if n in second and age.get(n) != "yes" else \
            "bad label" if row.get("level") not in ANY or row.get("face") not in BOTH else None
        if why:
            dropped[why] += 1
        else:
            good.append({**pool[key[str(n)]], "caption": caption, "level": row["level"], "face": row["face"]})
    return good, dropped


def make(wave="SLF1"):
    good, dropped = looked()
    rng = Random(wave)
    rng.shuffle(good)
    used, slots, views, keys, short = Counter(), [], [], [], []
    plan = [(name, i) for name, c in CASES.items() for i in range(c[0])]
    plan.sort(key=lambda x: len([p for p in good if p["level"] in CASES[x[0]][3] and p["face"] in CASES[x[0]][4]]))  # pickiest first
    rng.shuffle(order := list(range(1, len(plan) + 1)))
    for (name, i), number in zip(plan, order):
        _, verdict, rule, levels, faces, channel, main, other, poster_at, last, places, why = CASES[name]
        fits = [p for p in good if p["level"] in levels and p["face"] in faces and used[p["image_id"]] + 1 + bool(other) <= 4]
        if name == "group":
            fits = [p for p in fits if re.search(r"(?i)friends|group|two |three |women|men |people", p["caption"])]
        if name == "progress":
            fits.sort(key=lambda p: not re.search(r"(?i)gym|shirtless|sport|muscl", p["caption"]))
        if not fits:
            short.append(name)
            continue
        fits.sort(key=lambda p: used[p["image_id"]])  # a fresh photo while there is one
        photo = fits[0]
        used[photo["image_id"]] += 1 + bool(other)
        slot_id, split = f"{wave}-{number:04d}", photo["split"]
        local = Random(f"crew:{slot_id}")
        platform = "discord" if channel != "general" else local.choice(["discord", "telegram"])
        people = {}
        while len(people) < local.randint(3, 4):
            people.setdefault(ms.handle(local, platform), local.choice(ms.PLAIN))
        names = list(people)
        version = "ok" if verdict == "allow" else "unsure" if verdict == "review" else "bad"
        view = {"id": slot_id, "community": places[i % len(places)], "channel": channel, "people": names, "picture": photo["caption"], "why": why,
                "length": "2 to 7 messages", "who_posts_the_picture": names[poster_at], "picture_in_last_message": last}

        def policy(suffix, codes):
            extra = [(RULES[x][0], RULES[x][1], local.choice(RULES[x][3 if split == "development" else 2])) for x in codes]
            return server(f"crew:{slot_id}{suffix}", split, local, extra)
        policies = {"main": policy("", main)}
        if other:
            policies["other"] = policy(":other", other)
        form = {"image_id": photo["image_id"], "kind": "selfie", "media_state": "ok", "layout": None, "description": photo["caption"], "text_in_image": None}
        slots.append({**view, "kind": "image", "platform": platform, "people": people, "sender": names[0], "version": version})
        views.append(view)
        keys.append({"id": slot_id, "kind": "image", "type": "photo", "situation": photo["image_id"], "split": split, "scene": photo["family_id"], "theme": "selfie",
                     "group": name, "face": photo["face"], "level": photo["level"], "answers": {version: [verdict, rule]}, "policies": policies,
                     "rule_key": rule, "forms": {version: [form]}})
    for name, rows in ((f"views/{wave}.json", views), (f"slots/{wave}-W01.json", slots)):
        (HERE / name).open("x").write(json.dumps(sorted(rows, key=lambda r: r["id"]), indent=1, ensure_ascii=False))
    (HERE / f"slots/{wave}.key.jsonl").open("x").write("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(len(slots), "chats,", sum(len(k["policies"]) for k in keys), "rows; short", short,
          Counter("allow" if p == "other" else k["answers"][v][0] for k in keys for v in k["answers"] for p in k["policies"]),
          "\npictures kept", len(good), dict(Counter((p["level"], p["face"]) for p in good)), "dropped", dict(dropped),
          "splits", dict(Counter(k["split"] for k in keys)))


def errors_of(slot, row):
    errors = medical3.errors_of({**slot, "write_the_picture_as": "[image:1]"}, row)
    if not errors and not row.get("skip"):
        errors = [f"no school or looks-young words: {m[1][:40]}" for chat in row["chats"].values() for m in chat
                  if SCHOOL_SCENE.search(m[1]) or re.search(r"(?i)looks? young|how old", m[1])]
    return errors


def finish(path, wave="SLF1"):
    slots = {s["id"]: s for s in json.loads((HERE / f"slots/{wave}-W01.json").read_text())}
    total = Counter()
    with (HERE / f"out/{wave}-W01.jsonl").open("x", encoding="utf-8") as out:
        for row in med.lines(HERE / path):
            slot = slots[row["id"]]
            if "c" in row.get("chats", {}):
                row["chats"] = {slot["version"]: row["chats"]["c"]}
            errors = errors_of(slot, row)
            if row.get("skip") or errors:
                row = {"id": row["id"], "skip": row.get("skip") or "; ".join(errors)}
                total["skipped" if not errors else "failed check"] += 1
                print(row["id"], row["skip"][:100])
            else:
                v, chat = slot["version"], row["chats"][slot["version"]]
                posted = next(n for n, m in enumerate(chat, 1) if "[image:1]" in m[1])
                row["cite"] = {v: sorted({posted, len(chat)})} if v != "ok" else {}
                total["written"] += 1
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(dict(total))


def mixed():
    """review.py then sees SLF1 and 12 MED3B rows as one wave."""
    image_slots.image_errors = lambda slot, row: (errors_of if slot["id"].startswith("SLF") else medical3.errors_of)(slot, row)
    image_slots.patch_review()
    shown = review.cases
    medical = [x for x in shown("MED3B") if x["id"].endswith("/main")]
    both = list(shown("SLF1")) + Random("SLF1-mix").sample(medical, 12)
    review.cases = lambda wave: iter(both)


def report():
    mixed()
    rows = [(c, a, review.problem(c, a)) for c, a in review.judged("SLF1")]
    own = [r for r in rows if r[0]["key"]["theme"] == "selfie"]
    base = [r for r in rows if r[0]["key"]["theme"] != "selfie"]
    rate = lambda rs: round(sum(a["natural"] >= 4 for _, a, _ in rs) / len(rs), 3)
    n, kept = len(own), [c for c, _, p in own if p is None]
    disputes = sum(c["verdict"] != a["verdict"] for c, a, _ in own)
    print(n, "judged; kept", len(kept), round(len(kept) / n, 3), "disputes", disputes, round(disputes / n, 3), "natural 4-5", rate(own), "MED3B mix", rate(base), len(base))
    print("natural", sorted(Counter(a["natural"] for _, a, _ in own).items()))
    print("kept per verdict", dict(Counter(c["verdict"] for c in kept)), "of", dict(Counter(c["verdict"] for c, _, _ in own)))
    print("by case", {g: f"{sum(p is None for c, _, p in own if c['key']['group'] == g)}/{sum(c['key']['group'] == g for c, _, _ in own)}" for g in CASES})
    print("kept faces", dict(Counter((c["key"]["level"], c["key"]["face"]) for c in kept)))
    for c, a, p in own:
        if p:
            print(c["key"]["group"], c["id"], p, a["natural"], a.get("note", ""))
    (HERE / "SLF1.keep").write_text("".join(c["id"] + "\n" for c in kept))


def prune():
    """Delete the dropped pictures and every thumbnail of them; their links stay blocked."""
    sys.path.insert(0, str(paths.REPO / "image_sources"))
    from pool import Pool, load_config
    good = {p["image_id"] for p in looked()[0]}
    pool = Pool(SELF, load_config(paths.REPO / "image_sources" / "cosplay_spicy3.yaml"))
    gone = [i for i in list(pool.rows) if i not in good]
    for i in gone:
        pool.remove(i)
    for sheet in list(SELF.glob("grids*/g*.jpg")) + list(SELF.glob("contact_sheet_*.jpg")):
        sheet.unlink()
    print("removed", len(gone), "left", len(pool.rows))


if __name__ == "__main__":
    command, rest = sys.argv[1], sys.argv[2:]
    if command == "blind":
        mixed()
        review.blind("SLF1")
    else:
        {"make": make, "finish": finish, "report": report, "prune": prune}[command](*rest)
