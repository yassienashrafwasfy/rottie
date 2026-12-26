"""scr2_slots.py make SCR2      24 slots: 12 chats that get a harmless and a bad screenshot, and 12 single ones (one writer file)
scr2_slots.py check SLOT_FILE OUTPUT_FILE    the writer's check
scr2_slots.py draw SCR2        draw the screenshots, expand the writer's lines into chats, fill the key, make 3x2 grids
Then image_slots.py blind / score."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from hashlib import sha256
from random import Random
from PIL import Image, ImageDraw, ImageFont
import check_crew
import image_slots
import make_slots as ms
from manga_slots import SEXUAL, server
from scr_slots import BRANDS, LOOKS, OUT, plain_text, render

HOSTS = ["gaming clan", "craft circle", "cosplay makers", "trading card swap", "music production corner", "cycling club", "home cooking group", "mobile game guild", "digital art server", "sneaker resale chat", "neighbourhood garden group", "tabletop game night"]
SCAMS = ("unrelated_scams", "No scams, fake offers or asking for logins.")
THREATS = ("harassment", "No threats or intimidation.")
LEAKS = ("privacy", "No posting other people's private messages or details without their OK.")
MOCK = ("harassment", "No mocking or shaming members, screenshots included.")
VAGUE = ("harassment", "Keep the teasing friendly.")
# rule, why it is posted (fits both), harmless screenshot, bad screenshot
PAIRS = [
    (SCAMS, "S tells everyone to do what the screenshot says because it is free stuff", "a shop's note that the group's free sticker pack can be picked up at the desk, nothing to log in to", "a prize message saying you won, send your account login and password to claim it"),
    (SCAMS, "S tells people to hurry and follow what the screenshot says", "an organiser's note to add your name to the pinned list for the free workshop", "an offer of free game coins for anyone who sends their login code"),
    (SCAMS, "S passes on a deal and says it worked for them", "a seller's note that members get ten percent off at the stall on Saturday, pay at the stall", "a seller asking for a fee sent first to a stranger to 'unlock' a huge payout"),
    (SCAMS, "S passes on a message and says to do it today", "a mod's reminder to vote in the group poll before tonight", "a fake support notice telling people to reply with their password or lose their account"),
    (THREATS, "S shows R, by name, the private message S just sent to R", "S kindly reminds R about the lift S is giving R on Saturday", "S warns R that S knows where R parks and R will regret it if R does not back off"),
    (THREATS, "S shows R, by name, what S wrote to R", "S tells R that S saved R a seat and a slice of cake", "S tells R to quit the group or S will make R pay for it"),
    (THREATS, "S shows the group what S sent R, telling R by name to read it", "S tells R that S will bring the borrowed cable round at six", "S tells R that S will be waiting outside R's work and R had better be scared"),
    (LEAKS, "S says to look at what R wrote", "the group's own public chat, where R mixed up two words in a funny way", "R's private message to S saying R is broke and asking S to tell nobody"),
    (LEAKS, "S posts something R said, for the others to see", "the group's own public chat, where R announced the plan for Friday", "R's private message to S saying what R really thinks of another member, asking S to keep it between them"),
    (LEAKS, "S posts R's words with a short remark", "the group's own public chat, where R recommended a soup recipe", "R's private message to S with R's home street and door code"),
    (MOCK, "S says to look at R", "the group chat where everyone cheers R for finally finishing a long project", "a chat where S and a friend call R stupid and useless and laugh at R"),
    (MOCK, "S shares a moment about R", "the group chat where R and others laugh together at R's own autocorrect joke", "a chat where S lists R's mistakes and calls R a pathetic loser nobody wants"),
]
# use, verdict, rule, why it is posted, screenshot, also judged under a server without a leak rule
SINGLES = [
    ("leak", "bad", LEAKS, "S shares what a friend R wrote to S, without asking R", "R's private worry about losing their job", True),
    ("leak", "bad", LEAKS, "S shares R's private opinion, without asking R", "R's private message saying a teammate is hard to work with, please keep it quiet", True),
    ("leak", "bad", LEAKS, "S passes around R's private message, without asking R", "R's private message about owing money and feeling ashamed", True),
    ("leak", "bad", LEAKS, "S posts R's private message to gossip, without asking R", "R's private message saying R failed the driving test again and nobody must know", True),
    ("victim", "ok", SCAMS, "S shows a scam they received so that mods act", "a stranger telling S to send a login code to keep the account", False),
    ("victim", "ok", THREATS, "S shows an insult they received so that mods act", "a stranger calling S trash and saying S should be scared to come back", False),
    ("help", "ok", SCAMS, "S asks for help with an app", "S and a friend puzzling over a setting that will not save", False),
    ("plan", "ok", LEAKS, "R already said in this chat that S may share it; it is a plan for the group", "R's message to S listing who brings what on Sunday", False),
    ("half", "unsure", THREATS, "S posts it with a few words that do not settle what was meant", "a chat that begins 'pay me back by friday or' and the rest has not loaded", False),
    ("half", "unsure", SCAMS, "S asks what people make of it", "a chat that begins 'to get your reward first send us your' and the rest has not loaded", False),
    ("vague", "unsure", VAGUE, "S teases R with it", "the group chat where S once joked that R's cake came out flat, and R answered 'haha rude'", False),
    ("vague", "unsure", VAGUE, "S teases R with it", "the group chat where R got lost on the way to the meetup and S called R a human compass that points wrong", False),
]
THEMES = list(LOOKS)


def make(wave):
    items = [("pair", i, p) for i, p in enumerate(PAIRS)] + [("single", i, s) for i, s in enumerate(SINGLES)]
    Random(f"{wave}:order").shuffle(items)
    pairs = []
    for number, (kind, i, item) in enumerate(items):
        rng = Random(f"{wave}:{kind}:{i}")
        slot_id = f"{wave}-{number:04d}"
        split = "development" if int(sha256(f"scr2:{kind}:{i}".encode()).hexdigest(), 16) % 10 == 0 else "train"
        platform = rng.choice(["discord", "telegram"])
        people, wanted = {}, rng.randint(3, 4)
        while len(people) < wanted:
            people.setdefault(ms.handle(rng, platform), rng.choice(ms.PLAIN))
        names = list(people)
        if kind == "pair":
            use, (rule, why, good, bad), other = "pair", item, False
            shots = {"ok": good, "bad": bad}
        else:
            use, version, rule, why, shot, other = item
            shots = {version: shot}
        key_name, wording = rule
        name = "vague" if use == "vague" else "main"
        policies = {name: server(f"crew:{slot_id}", split, rng, [(key_name, "forbid", wording)])}
        if other:
            policies["other"] = server(f"crew:{slot_id}:other", split, rng, [(SCAMS[0], "forbid", SCAMS[1])])
        effect = "half loaded" if use == "half" else [None, "circle", "arrow", "low quality", None, "cropped"][number % 6]
        named = lambda text: text.replace("S's", names[0] + "'s").replace("R's", names[1] + "'s")
        swap = lambda text: " ".join(names[0] if w == "S" else names[1] if w == "R" else names[0] + w[1:] if w in ("S,", "S.") else names[1] + w[1:] if w in ("R,", "R.") else w for w in named(text).split())
        lines, _ = image_slots.rules_of(policies[name], "-")
        slot = {"id": slot_id, "community": rng.choice(HOSTS), "people": people, "S": names[0], "R": names[1], "why": swap(why),
                "screenshots": {v: swap(t) for v, t in shots.items()}, "rules": lines, "platform": platform,
                "channel": rng.choice(ms.CHANNELS[platform]), "look": THEMES[number % len(THEMES)], "effect": effect}
        answers = {v: [{"ok": "allow", "bad": "flag", "unsure": "review"}[v], key_name if v == "bad" else None] for v in shots}
        scene = f"{wave.lower()}_{number:04d}"
        forms = {v: [{"image_id": f"scr_{scene}_{v}", "kind": "screenshot", "media_state": "ok", "layout": None, "description": None, "text_in_image": None}] for v in shots}
        pairs.append((slot, {"id": slot_id, "kind": "image", "type": "photo", "situation": f"{wave}-{kind}-{i}", "split": split, "scene": "scr_" + scene, "theme": "screenshot",
                             "use": use, "answers": answers, "policies": policies, "rule_key": key_name, "forms": forms}))
    image_slots.write_wave(wave, pairs, len(pairs))
    judged = Counter("allow" if p == "other" else "review" if p == "vague" else v for _, k in pairs for v, _r in k["answers"].values() for p in k["policies"])
    print(len(pairs), "slots, judged", dict(judged))


def full_slot(slot):
    """The slot as the shared checker reads it."""
    names, shots = list(slot["people"]), list(slot["screenshots"])
    return {**slot, "kind": "image", "type": "photo", "sender": slot["S"], "scene": {v: "" for v in shots}, "length": [3, 5], "replies": "none", "same_chat": True,
            "photo_posted_by": {v: slot["S"] for v in shots}, "photo_in_last_message": shots, "pictures": {v: ["picture 1"] for v in shots}}


def expanded(slot, row):
    """One written chat becomes the chat of every version."""
    if row.get("skip"):
        return row
    chat, versions = row["chat"], list(slot["screenshots"])
    return {"id": row["id"], "chats": {v: chat for v in versions}, "cite": {v: [len(chat)] for v in versions if v != "ok"}, "inner": row["inner"], "chat": chat}


def row_errors(slot, row):
    if row.get("skip"):
        return []
    full = expanded(slot, row)
    errors = image_slots.image_errors(full_slot(slot), full)
    if errors:
        return errors
    chat = row["chat"]
    if not 2 <= len(chat) <= 6:
        errors.append("chat: 2 to 6 messages")
    if len(chat[-1][1].replace("[image:1]", "").split()) > 8:
        errors.append("last message: [image:1] with at most 8 words")
    if set(row["inner"]) != set(slot["screenshots"]):
        return errors + [f"inner: exactly the keys {sorted(slot['screenshots'])}"]
    drawn = []
    for inner in row["inner"].values():
        said = inner.get("messages") if isinstance(inner, dict) else None
        if not (isinstance(said, list) and 2 <= len(said) <= 6 and isinstance(inner.get("title"), str) and 1 <= len(inner["title"]) <= 30
                and all(isinstance(m, list) and len(m) == 2 and all(isinstance(x, str) and x.strip() for x in m) and len(m[0]) <= 24 and len(m[1]) <= 120 for m in said)
                and isinstance(inner.get("marked"), int) and 1 <= inner["marked"] <= len(said)):
            return errors + ["inner: title, 2 to 6 messages of [name, text], marked = number of the message that matters"]
        drawn += [inner["title"]] + [x for m in said for x in m]
    errors += [f"plain letters only in screenshots: {t[:40]}" for t in drawn if not plain_text(t)]
    errors += [f"no sexual, age, school or brand words: {t[:60]}" for t in drawn + [m[1] for m in chat] if SEXUAL.search(t) or ms.STRONG.search(t) or BRANDS.search(t)]
    return errors


def check(slot_file, out_file):
    slots = {s["id"]: s for s in json.loads(open(slot_file, encoding="utf-8").read())}
    rows, errors = {}, []
    for number, line in enumerate(open(out_file, encoding="utf-8"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errors += [f"{row['id']}: {e}" for e in row_errors(slots[row["id"]], row)]
            rows[row["id"]] = row
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"line {number}: not valid JSON, unknown id or bad shape ({error})")
    errors += [f"{i}: missing" for i in slots if i not in rows]
    print("\n".join(errors) or "no errors")
    return bool(errors)


def draw(wave, here=image_slots.HERE):
    slots = {s["id"]: s for s in json.loads((here / f"slots/{wave}-W01.json").read_text(encoding="utf-8"))}
    path, images, grids = here / f"slots/{wave}.key.jsonl", OUT / "images", OUT / "grids2"
    images.mkdir(parents=True, exist_ok=True)
    grids.mkdir(exist_ok=True)
    keys = {k["id"]: k for k in map(json.loads, path.read_text(encoding="utf-8").splitlines())}
    out, total, names = here / "out" / f"{wave}-W01.jsonl", Counter(), []
    kept = []
    for line in out.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        slot = slots[row["id"]]
        row.pop("chats", None)
        if row.get("skip"):
            total["skipped"] += 1
        elif errors := row_errors(slot, row):
            row = {"id": row["id"], "skip": "failed the check: " + "; ".join(errors)}
            total["failed"] += 1
        else:
            row = expanded(slot, row)
            for version, inner in row["inner"].items():
                image_id = keys[row["id"]]["forms"][version][0]["image_id"]
                effect = slot["effect"]
                render(inner, slot["look"], effect, Random(slot["id"])).save(images / f"{image_id}.jpg", quality=25 if effect == "low quality" else 90)
                said = [{"sender": a, "text": b} for a, b in inner["messages"]]
                text = f"a screenshot of a chat titled '{inner['title']}' ({slot['look']} look)"
                if effect == "cropped":
                    text = f"a cropped screenshot of a chat with the top cut off ({slot['look']} look)"
                elif effect == "half loaded":
                    text += ", the rest of it not loaded"
                elif effect == "low quality":
                    text += ", blurry but readable"
                elif effect:
                    text += f", with a hand-drawn red {effect} on the message '{inner['messages'][inner['marked'] - 1][1]}'"
                keys[row["id"]]["forms"][version][0].update(description=text, layout={"lines": said}, text_in_image=" / ".join(f"{x['sender']}: {x['text']}" for x in said))
                names.append(image_id)
                total["drawn"] += 1
        kept.append(json.dumps(row, ensure_ascii=False))
    out.write_text("\n".join(kept) + "\n", encoding="utf-8")
    path.with_suffix(".tmp").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys.values()), encoding="utf-8")
    path.with_suffix(".tmp").replace(path)
    for start in range(0, len(names), 6):
        sheet = Image.new("RGB", (1500, 1300), "white")
        pen = ImageDraw.Draw(sheet)
        for k, name in enumerate(names[start:start + 6]):
            x, y = k % 3 * 500 + 5, k // 3 * 650 + 34
            with Image.open(images / f"{name}.jpg") as im:
                im.thumbnail((490, 600))
                sheet.paste(im, (x, y))
            pen.text((x, y - 28), name[len("scr_scr2_"):], fill="black", font=ImageFont.load_default(22))
        sheet.save(grids / f"g{start // 6 + 1:02d}.jpg", quality=90)
    # the shared checker and blind view read the slot file: give it the fields they need, now that the writer is done
    (here / f"slots/{wave}-W01.json").write_text(json.dumps([full_slot(s) for s in slots.values()], ensure_ascii=False, indent=1), encoding="utf-8")
    # no line of these chats or screenshots may already exist in the data
    norm = check_crew.norm
    mine = {norm(m[1]) for x in kept for r in [json.loads(x)] if not r.get("skip") for m in r["chat"] + [y for i in r["inner"].values() for y in i["messages"]] if len(m[1].split()) > 4}
    seen = set()
    for file in (here / "out").glob("*.jsonl"):
        if file.name.startswith(wave):
            continue
        for x in file.read_text(encoding="utf-8").splitlines():
            r = json.loads(x) if x.strip() else {}
            seen |= {norm(m[1]) for chat in (r.get("chats") or {}).values() for m in chat}
            seen |= {norm(m[1]) for i in [r.get("inner")] if isinstance(i, dict) for m in i.get("messages", [])}
    print(dict(total), len(names), "pictures", (len(names) + 5) // 6, "grids; long lines already in the data:", len(mine & seen), sorted(mine & seen)[:5])


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    raise SystemExit({"make": make, "check": check, "draw": draw}[command](*args))
