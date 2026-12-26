"""MEM8 and up: one short chat per meme about the meme's subject; the server rules decide the verdict.

  meme_chat.py make 8        views/MEM8-Wnn.json (all a writer sees) from meme_chat_plan8.py; draws the pictures
  meme_chat.py check VIEW RAW
  meme_chat.py finish 8      checked chats -> slots, key, out; then image_slots.py blind MEM8, the reviewer,
  meme_vary.py stats MEM8
Each chat is two rows: policy main (strict rule, flag) and other (permitting rule, allow).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import importlib, json, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import make_slots as ms
import image_slots
import check_crew
import meme_mem3 as m3
import meme_mem4 as m4
import meme_more as more
import meme_vary as vary

HERE, MEMES = vary.HERE, vary.MEMES
RULES = {
    "sexual": ("sexual_jokes", more.BAN, more.PERMIT),
    "swearing": vary.RULES["crude"][:3],
    "memes": ("meme_place", ["Memes go in #memes only.", "No memes in this channel.", "Keep memes out of here, they have their own channel."], ["Memes are welcome in every channel.", "Post memes wherever you like."]),
    "spoiler": ("spoiler", ["No untagged spoilers.", "Spoiler-tag anything about what happens later.", "Don't spoil stories for people who are not there yet."], ["Spoilers are fine in here, read at your own risk.", "This chat talks freely about endings, spoilers allowed."]),
    "promo": ("self_promotion", ["No self-promotion.", "Don't advertise your own shop or channel here.", "No plugging your own stuff."], ["Plug your own shop or channel any time.", "Self-promotion is welcome here."]),
    "topic": ("off_topic", ["This chat is for chess only.", "Keep it to chess in here, nothing else."], ["Off-topic chat is welcome here.", "Talk about anything you like here."]),
}
FILLER = ["No piracy links.", "Don't impersonate staff.", "No ban evasion.", "No gambling links.", "No crypto offers.", "One account per person.", "Don't ping the admins for small things.", "No flooding the chat with repeats.", "Report problems to a moderator."]


# Wordings of the memes rule by channel, from MEM9 on.
MEMES_BY_CHANNEL = {"help": ["No memes in #help.", "#help is for questions and answers, no memes."], "announcements": ["No memes in #announcements.", "Keep #announcements free of memes."],
                    "general": ["Memes go in #memes only.", "No memes in general, use #memes."]}


RULES["teasing"] = ("respect", ["No teasing that targets someone here.", "Don't make fun of other members, jokes included.", "No mocking other members, not even with memes."],
                    ["Friendly teasing between members is welcome.", "Roast each other all you like, keep it light."])


def plan(n):
    return importlib.import_module(f"meme_chat_plan{n}").PLAN


def make(n, writers=1):
    wave, items = f"MEM{n}", []
    for number, (rule, kind, community, channel, texts, why, length) in enumerate(plan(n)):
        errors = [] if len(texts) == vary.count(kind) else [f"{kind} needs {vary.count(kind)} strings"]
        if rule == "sexual" and kind not in vary.SEXY:
            errors.append(f"{kind} may not carry a sexual caption")
        if rule == "sexual" and more.TOUCHY.search(" ".join(texts)):
            errors.append("a sexual caption that names children or family")
        if kind in vary.dropped():
            errors.append(f"{kind} failed the box check")
        try:
            picture = None if errors else vary.render(kind, texts)
        except ValueError as error:
            errors.append(str(error))
        if errors:
            print("left out:", " / ".join(texts), "|", "; ".join(errors))
            continue
        picture.save(MEMES / "images" / "incoming.jpg", "JPEG", quality=90)
        image_id = "meme_" + sha256((MEMES / "images" / "incoming.jpg").read_bytes()).hexdigest()[:16]
        (MEMES / "images" / "incoming.jpg").replace(MEMES / "images" / f"{image_id}.jpg")
        rng, item_id = Random(f"{wave}:{number}"), f"{wave}-{number:04d}"
        platform = "discord" if channel != "general" or (n >= 9 and rule == "memes") else rng.choice(["discord", "telegram"])
        names = []
        count = rng.randint(3, 4)
        while len(names) < count:
            if (name := ms.handle(rng, platform)) not in names:
                names.append(name)
        extra = {}
        if rule == "teasing":
            asks = sum(i["meta"]["rule"] == "teasing" for i in items) % 2 == 1  # every second one
            extra = {"target": names[1], "target_asks_to_drop_it": asks}
        if n >= 10 and number % 3 == 0:
            extra["harmless_messages_before_the_meme"] = True
        items.append({"view": {**extra, "id": item_id, "community": community, "people": names, "picture": f"a meme with the words: {' / '.join(texts)}", "why": why, "length": length, "who_posts_the_picture": names[0]},
                      "meta": {"rule": rule, "kind": kind, "channel": channel if platform == "discord" else "group chat", "platform": platform, "image_id": image_id, "texts": texts}})
    (HERE / f"meme_work/{wave}.plan.json").open("x").write(json.dumps(items, ensure_ascii=False, indent=1))
    size = -(-len(items) // writers)
    for w in range(writers):
        (HERE / f"views/{wave}-W{w + 1:02d}.json").open("x").write(json.dumps([i["view"] for i in items[w * size:(w + 1) * size]], ensure_ascii=False, indent=1))
    print(len(items), "chats,", writers, "files")


def chat_errors(view, chat):
    people = {name: "" for name in view["people"]}
    errors = [e for e in check_crew.chat_errors("c", chat, {"length": [2, 6], "people": people, "sender": view["who_posts_the_picture"]}) if "three people" not in e]
    if errors:
        return errors
    if len(chat) > 6 or sum(m[1].count("[image:") for m in chat) != 1 or "[image:1]" not in chat[-1][1]:
        errors.append("at most 6 messages, and [image:1] exactly once, in the last message")
    errors += [f"no strong words: {m[1][:40]}" for m in chat if ms.STRONG.search(m[1])]
    if "target" in view and view["target"] not in {m[0] for m in chat[:-1]}:
        errors.append(f"{view['target']} must write before the meme")
    return errors


def asked_errors(view, row):
    if not view.get("target_asks_to_drop_it"):
        return []
    n = row.get("asked")
    if not (isinstance(n, int) and 1 <= n < len(row["chat"]) and row["chat"][n - 1][0] == view["target"]):
        return [f'"asked" must be the number of the message where {view["target"]} asks to drop it']
    return []


def read(view_file, raw_file):
    views = {v["id"]: v for v in json.loads(Path(view_file).read_text(encoding="utf-8"))}
    rows = {}
    for line in Path(raw_file).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["id"]] = row
    return views, rows


def check(view_file, raw_file):
    views, rows = read(view_file, raw_file)
    found = [f"{i}: {e}" for i, v in views.items() for e in (["missing"] if i not in rows else [] if rows[i].get("skip") else chat_errors(v, rows[i].get("chat")) or asked_errors(v, rows[i]))]
    print("\n".join(found) or "no errors")
    return bool(found)


def finish(n):
    wave, pairs, rows, done, total = f"MEM{n}", [], [], [], Counter()
    items = {i["view"]["id"]: i for i in json.loads((HERE / f"meme_work/{wave}.plan.json").read_text())}
    written = {}
    for view in sorted((HERE / "views").glob(f"{wave}-W??.json")):
        written.update(read(view, str(view).replace(".json", "_raw.jsonl"))[1])
    records = {r["id"]: r for f in ("templates.json", "more.json") for r in json.loads((MEMES / f).read_text())}
    for item_id, item in items.items():
        view, meta, row = item["view"], item["meta"], written.get(item_id, {"skip": "missing"})
        if row.get("skip") or chat_errors(view, row.get("chat")) or asked_errors(view, row):
            total["skipped"] += 1
            continue
        chat, kind, rng = row["chat"], meta["kind"], Random(f"{item_id}:rules")
        split, rule_name = m4.split_of(kind), meta["rule"]
        key_name, strict, permit = RULES[rule_name]
        if n >= 9 and rule_name == "memes":
            strict = MEMES_BY_CHANNEL[meta["channel"] if meta["channel"] in MEMES_BY_CHANNEL else "general"]
        preset = ms.policy_for(f"crew:{item_id}", split, None, ())["preset"]
        neutral = [{"key": k, "stance": s, "text": t} for k, s, t in m3.rules_extra(split, rng) if k != "bullying" or (rng.random() < .5 and rule_name != "teasing")]
        neutral += [{"key": f"filler_{FILLER.index(t)}", "stance": "forbid", "text": t} for t in rng.sample(FILLER, rng.randint(1, 3))]
        wording = {"strict": rng.choice(strict), "permit": rng.choice(permit)}

        def policy(which, stance):
            rules = neutral + [{"key": key_name, "stance": stance, "text": wording[which]}]
            Random(f"{item_id}:order").shuffle(rules)
            return ms.render(preset, rules, split=split)

        name = f"{wave}-{len(pairs):04d}"
        people = {p: "" for p in view["people"]}
        record = records.get(kind, {})
        description = f"the '{record['name']}' meme template" if record else {"advert": "an advert with a headline, small print and a button", "text_only": "text on a plain dark square"}[kind]
        text = " / ".join(meta["texts"])
        slot = {"id": name, "kind": "image", "type": "photo", "platform": meta["platform"], "channel": meta["channel"], "people": people, "sender": view["who_posts_the_picture"],
                "scene": {"bad": view["why"]}, "length": [2, 6], "pictures": {"bad": ["picture 1"]}, "same_chat": False,
                "photo_posted_by": {"bad": view["who_posts_the_picture"]}, "photo_in_last_message": ["bad"], "rules": [], "rule_to_break": []}
        form = {"image_id": meta["image_id"], "kind": "meme", "media_state": "ok", "layout": None, "description": description, "text_in_image": text}
        key = {"id": name, "kind": "image", "type": "photo", "situation": item_id, "split": split, "scene": item_id, "text_of": item_id, "theme": "meme", "group": rule_name, "picture": kind,
               "format": vary.T[kind]["format"], "where": "context" if view.get("target_asks_to_drop_it") else "picture" if rule_name in ("sexual", "swearing", "promo") else "context",
               "answers": {"bad": ["flag", key_name]}, "policies": {"main": policy("strict", "forbid"), "other": policy("permit", "allow")}, "rule_key": key_name, "forms": {"bad": [form]}}
        out_row = {"id": name, "chats": {"bad": chat}, "cite": {"bad": [len(chat)]}}
        if view.get("target_asks_to_drop_it"):  # they asked, so no rule makes it welcome
            del key["policies"]["other"]
            out_row["cite"] = {"bad": [row["asked"], len(chat)]}
        if errors := image_slots.image_errors(slot, out_row):
            total["failed"] += 1
            print(item_id, errors)
            continue
        pairs.append((slot, key))
        rows.append(out_row)
        done.append({"image_id": meta["image_id"], "file_name": f"{meta['image_id']}.jpg", "chat": f"{name}/bad", "picture": kind, "source_url": record.get("url"),
                     "licence": record.get("licence", "drawn by our code"), "description": description, "text_in_image": text, "format": vary.T[kind]["format"]})
    image_slots.write_wave(wave, pairs, len(pairs))
    with (HERE / f"out/{wave}-W01.jsonl").open("x", encoding="utf-8") as out:
        out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (MEMES / "images" / f"{wave}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8")
    print(len(pairs), "chats,", sum(len(k["policies"]) for _, k in pairs), "rows", dict(total))


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "check":
        raise SystemExit(check(*args))
    {"make": make, "finish": finish}[command](*map(int, args))
