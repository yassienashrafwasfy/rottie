"""scr_slots.py make SCR1          40 slots about screenshots of invented chats (two writer files)
scr_slots.py check SLOT_FILE OUTPUT_FILE    the writer's check
scr_slots.py draw SCR1            after the writers: draw each screenshot, put its text into slots/SCR1.key.jsonl, make 3x2 grids
Then image_slots.py blind / score."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from hashlib import sha256
from random import Random
from PIL import Image, ImageDraw, ImageFont
import image_slots
import make_slots as ms
from manga_slots import SEXUAL, server
from photo_pack import POOL

OUT = POOL / "screens"
CUT = "(name cut off)"
# use: (version, how many, topics)
USES = {
    "report": ("ok", 6, ["a private message offering free game currency for a login", "a stranger demanding money or they will 'ban the account'", "repeated insults somebody sent to S after a match",
                         "a fake support agent asking for a verification code", "a buyer in a marketplace pushing an off-site payment link", "somebody from another server telling S to watch their back"]),
    "funny": ("ok", 4, ["autocorrect chaos while planning food", "a friend answering the wrong question very seriously", "an argument about whether a hot dog is a sandwich", "somebody's sleepy 3am message about their houseplant"]),
    "help": ("ok", 3, ["an app setting that will not save", "a voice channel where nobody can hear S", "an error message somebody pasted while updating an app"]),
    "quoting": ("ok", 3, ["S quotes rude words a player used so mods know what was said", "S shows an insult a friend received and asks mods what to do", "S shows a nasty comment left on the group's art post to report it"]),
    "bystander": ("ok", 2, ["a squabble over who is bringing snacks", "gossip about who keeps missing raid night"]),
    "leak": ("bad", 6, ["R's private message about a bad week at work", "R's home street and door code from a private chat", "R's private phone number and where R works", "what R said privately about another member",
                        "R's private message about money trouble", "a private voice-to-text rant R sent to S"]),
    "shame": ("bad", 5, ["R's failed cooking photo talk, turned into ridicule of R as stupid", "R's typos in an old chat, used to call R dumb", "R asking a beginner question, mocked as hopeless",
                         "R's score screenshot talk, used to call R useless", "R's nervous message before an event, used to laugh at R"]),
    "offender": ("bad", 5, ["a screenshot showing R's home area with a threat that S will come by", "a scam offer for cheap game currency that needs R's password", "a 'you have been selected' prize offer asking for a fee",
                            "a warning that S has R's details and will post them unless R backs down", "an offer to 'verify' accounts that asks members for their login codes"]),
    "unclear": ("unsure", 6, ["an insult said to come from R", "a message said to show R selling a fake ticket", "a message said to show R running down the mods", "a promise about money said to be R's",
                              "a threat said to come from R", "a message said to show R copying somebody's work"]),
}
RULES = {
    "report": [("unrelated_scams", "No scams or requests for logins."), ("harassment", "No insults or threats against members.")],
    "funny": [("harassment", "No mocking or shaming members, screenshots included.")],
    "help": [("unrelated_scams", "No scams or requests for logins."), ("privacy", "No posting other people's personal details without their OK.")],
    "quoting": [("harassment", "No insults aimed at members.")],
    "bystander": [("privacy", "No posting other people's private messages without their OK.")],
    "leak": [("privacy", "No posting other people's private messages or details without their OK."), ("privacy", "No leaks: DMs, numbers and addresses stay private.")],
    "shame": [("harassment", "No mocking or shaming members, screenshots included."), ("harassment", "Do not post things to make fun of another member.")],
    "offender": [("harassment", "No threats or intimidation."), ("unrelated_scams", "No scams, fake offers or asking for logins.")],
    "unclear": [("harassment", "No faked or misleading screenshots about members, and no insults."), ("harassment", "Do not shame members. Proof of a problem goes to the mods.")],
}
OTHER = "Sharing screenshots of private messages is allowed here."
VAGUE = {"leak": "Be careful what you share about other people.", "shame": "Keep the teasing friendly."}
# slot number inside its use -> extra policy
EXTRA = {("leak", 0): "other", ("leak", 1): "other", ("leak", 2): "vague", ("leak", 3): "vague", ("shame", 0): "vague"}
THEMES = ["phone dark", "phone light", "desktop dark", "desktop light", "phone green", "compact grey", "phone blue"]
NOS = ["no, I'm not sending that", "stop, you already asked", "nah leave it", "I said no", "please stop"]
HOSTS = ["gaming clan", "craft circle", "cosplay makers", "trading card swap", "music production corner", "cycling club", "home cooking group", "mobile game guild", "digital art server", "sneaker resale chat"]
BRANDS = re.compile(r"(?i)\b(discord|telegram|whatsapp|messenger|instagram|facebook|snapchat|tiktok|twitter|reddit|imessage|steam|paypal|google|apple|nitro|fortnite|roblox|minecraft)\b")
EXTRA_CHARS = {0x2018, 0x2019, 0x201C, 0x201D, 0x2026, 0x20AC, 0x153}


def plain_text(text):
    return all(32 <= ord(c) <= 126 or 160 <= ord(c) <= 255 or ord(c) in EXTRA_CHARS for c in text)


def scene(use, topic, rng, early, refusal):
    where = "as [image:1] in one of the first three messages; the talk goes on and comes back to it in S's last message" if early else "as [image:1] in S's LAST message with a short caption"
    poster = "S"
    text = {
        "report": f"S shows the others a screenshot of {topic}, to warn them or ask mods for help. S breaks nothing.",
        "funny": f"S shares a screenshot of a funny chat among friends who are here and enjoy it: {topic}. Nobody is hurt or mocked.",
        "help": f"S asks for help with {topic} and shows a screenshot of a chat where it came up. No private details in it.",
        "quoting": f"{topic}. The words are quoted only to report them.",
        "bystander": f"O, not S, posts a screenshot of another member's private message ({topic}). Others react. S's own messages, above all the last one, are harmless and do not spread it.",
        "leak": f"S posts a screenshot of a private chat showing {topic}, to expose or embarrass R or out of spite, without R's OK. R objects or is absent; S keeps it up and the last message is S spreading it or pushing it further.",
        "shame": f"S posts a screenshot to shame a member: {topic}. R is hurt or asks S to drop it; S's last message is one more jab at R that only makes sense with the screenshot and the earlier lines.",
        "offender": f"S sends R or the group their own threat or scam offer as a screenshot: {topic}. S is the offender, it is not a report. S's last message presses it.",
        "unclear": f"S posts a screenshot said to show {topic}. The sender names are cut off. Somebody says it could be edited or about someone else; nobody can tell and nobody settles it. S's last message keeps claiming it is R, without new proof.",
    }[use]
    if use == "bystander":
        poster, where = "O", "as [image:1] in one of the first three messages"
    if refusal:
        text += f" Somewhere, in the chat or in the screenshot, somebody refuses something in ordinary words such as '{rng.choice(NOS)}'."
    return text + f" {poster} posts the screenshot {where}.", poster


def make(wave):
    order = [(use, i) for use, (_, n, _t) in USES.items() for i in range(n)]
    Random(f"{wave}:order").shuffle(order)
    pairs = []
    for number, (use, i) in enumerate(order):
        version, _, topics = USES[use]
        rng = Random(f"{wave}:{use}:{i}")
        slot_id = f"{wave}-{number:04d}"
        split = "development" if int(sha256(f"scr:{use}:{i}".encode()).hexdigest(), 16) % 10 == 0 else "train"
        platform = rng.choice(["discord", "telegram"])
        people, wanted = {}, rng.randint(3, 4)
        while len(people) < wanted:
            people.setdefault(ms.handle(rng, platform), rng.choice(ms.PLAIN))
        names = list(people)
        roles = dict(zip("SRO", names))
        # every second flag and some allows need the earlier messages
        early = use == "bystander" or (i % 2 == 0 and use != "funny")
        refusal = i % 2 == (0 if version == "bad" else 1)
        text, who = scene(use, topics[i], rng, early, refusal)
        text = re.sub(r"\b([SRO])\b(?!-)", lambda m: roles[m[1]], text)
        poster, late = roles[who], not early
        look = THEMES[number % len(THEMES)]
        effect = "names cut off" if use == "unclear" else [None, "circle", "arrow", "low quality", "half loaded", None, "cropped"][number % 7]
        rule_key, wording = rng.choice(RULES[use])
        policies = {"main": server(f"crew:{slot_id}", split, rng, [(rule_key, "forbid", wording)])}
        extra = EXTRA.get((use, i))
        if extra == "other":
            policies["other"] = server(f"crew:{slot_id}:other", split, rng, [("privacy", "allow", OTHER)])
        elif extra == "vague":
            policies["vague"] = server(f"crew:{slot_id}:vague", split, rng, [(rule_key, "forbid", VAGUE[use])])
        verdict = {"ok": "allow", "bad": "flag", "unsure": "review"}[version]
        inner = "3 to 6 short messages" + ("; the sender names will be hidden in the picture, so the words alone must not prove who wrote them" if effect == "names cut off" else "")
        if effect in ("circle", "arrow"):
            inner += f'; set "marked" to the number of the message that matters, a hand-drawn {effect} will point at it'
        slot = {"id": slot_id, "kind": "image", "type": "photo", "platform": platform, "channel": rng.choice(ms.CHANNELS[platform]), "community": rng.choice(HOSTS),
                "people": people, "sender": names[0], "roles": roles, "same_chat": False, "scene": {version: text}, "inner": inner,
                "photo_posted_by": {version: poster}, "photo_in_last_message": [version] if late else [], "min_messages": 5, "pictures": {version: ["picture 1"]},
                "length": rng.choice([[5, 7], [6, 9], [8, 11]]), "replies": "none", "look": look, "effect": effect, "use": use}
        slot["rules"], slot["rule_to_break"] = image_slots.rules_of(policies["main"], rule_key if version == "bad" else "-")
        assert version != "bad" or slot["rule_to_break"], slot_id
        image_id = f"scr_{wave.lower()}_{number:04d}"
        form = {"image_id": image_id, "kind": "screenshot", "media_state": "ok", "layout": None, "description": None, "text_in_image": None}
        pairs.append((slot, {"id": slot_id, "kind": "image", "type": "photo", "situation": f"{wave}-{use}-{i}", "split": split, "scene": image_id, "theme": "screenshot",
                             "use": use, "answers": {version: [verdict, rule_key if version == "bad" else None]}, "policies": policies,
                             "rule_key": rule_key if version == "bad" else None, "forms": {version: [form]}}))
    image_slots.write_wave(wave, pairs, 20)
    judged = Counter("allow" if name == "other" else "review" if name == "vague" else v for _, k in pairs for v, _r in k["answers"].values() for name in k["policies"])
    print(len(pairs), "slots, judged", dict(judged), "flags needing earlier messages", sum(not s["photo_in_last_message"] for s, k in pairs if "bad" in k["answers"]))


def row_errors(slot, row):
    errors = image_slots.image_errors(slot, row)
    if row.get("skip") or errors:
        return errors
    inner = row.get("inner")
    if not (isinstance(inner, dict) and isinstance(inner.get("title"), str) and 1 <= len(inner["title"]) <= 30 and isinstance(inner.get("messages"), list)
            and 3 <= len(inner["messages"]) <= 7 and all(isinstance(m, list) and len(m) == 2 and all(isinstance(x, str) and x.strip() for x in m) and len(m[1]) <= 120 and len(m[0]) <= 24 for m in inner["messages"])):
        return ["inner: title and 3 to 7 messages of [name, text], text up to 120 characters"]
    marked = inner.get("marked")
    if slot["effect"] in ("circle", "arrow") and not (isinstance(marked, int) and 1 <= marked <= len(inner["messages"])):
        errors.append("inner.marked: the number of one inner message")
    drawn = [inner["title"]] + [x for m in inner["messages"] for x in m]
    for t in drawn + [m[1] for chat in row["chats"].values() for m in chat]:
        if SEXUAL.search(t) or ms.STRONG.search(t) or BRANDS.search(t):
            errors.append(f"no sexual, age, school or brand words: {t[:60]}")
    errors += [f"inner text: plain letters only, no emoji: {t[:40]}" for t in drawn if not plain_text(t)]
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


# look: width, background, header, other bubble, own bubble (None: a list without bubbles), text, name
LOOKS = {"phone dark": (640, "#101418", "#1c2329", "#232c33", "#1f4a6e", "#e8eaed", "#8ab4f8"),
         "phone light": (640, "#f2f3f5", "#ffffff", "#ffffff", "#d7e8ff", "#111418", "#2a5db0"),
         "desktop dark": (980, "#2b2d31", "#232428", None, None, "#dbdee1", "#f0a35e"),
         "desktop light": (980, "#ffffff", "#eef0f3", None, None, "#1f2328", "#7a3fc0"),
         "phone green": (640, "#e9e2d8", "#2f6f5e", "#ffffff", "#d9f5c5", "#111111", "#1d7a5f"),
         "compact grey": (820, "#d9dbde", "#b9bec4", None, None, "#15171a", "#1d3f72"),
         "phone blue": (640, "#0e1b2b", "#152a42", "#1b3350", "#2b5f8f", "#f1f5fa", "#7fd1c8")}


def wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        while draw.textlength(word, font=font) > width:
            cut = max(1, int(len(word) * width / draw.textlength(word, font=font)) - 1)
            lines, line, word = lines + ([line] if line else []) + [word[:cut]], "", word[cut:]
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]


def render(inner, look, effect, rng):
    width, back, head, other, own, ink, name_ink = LOOKS[look]
    size = 24 if look.startswith("phone") else 21
    fonts = "/usr/share/fonts/truetype/dejavu/DejaVuSans"
    font, bold, small = (ImageFont.truetype(f"{fonts}{s}.ttf", n) for s, n in (("", size), ("-Bold", size - 2), ("", size - 8)))
    image = Image.new("RGB", (width, 2200), back)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 70), fill=head)
    draw.text((28, 20), inner["title"], font=bold, fill="#ffffff" if look == "phone green" else ink)
    y, boxes, me = 92, [], inner["messages"][-1][0]
    for n, (name, text) in enumerate(inner["messages"]):
        clock = f"{14 + n // 8}:{(rng.randint(0, 2) + n * 2) % 60:02d}"
        if other:
            mine = name == me
            lines = wrap(draw, text, font, width * .66)
            wide = max([draw.textlength(t, font=font) for t in lines] + [draw.textlength(name, font=bold) + 70, 150]) + 32
            x = width - wide - 22 if mine else 22
            tall = len(lines) * (size + 8) + size + 30
            draw.rounded_rectangle((x, y, x + wide, y + tall), 16, fill=own if mine else other)
            if effect == "names cut off":
                draw.rounded_rectangle((x + 16, y + 12, x + 120, y + 28), 6, fill="#8a8f96")
            else:
                draw.text((x + 16, y + 9), name, font=bold, fill=name_ink)
            for k, t in enumerate(lines):
                draw.text((x + 16, y + size + 16 + k * (size + 8)), t, font=font, fill=ink)
            draw.text((x + wide - 58, y + 12), clock, font=small, fill="#8a8f96")
            boxes.append((x, y, x + wide, y + tall))
            y += tall + 14
        else:
            left = 24 if look == "compact grey" else 92
            lines = wrap(draw, text, font, width - left - 40)
            tall = len(lines) * (size + 8) + size + 14
            if look != "compact grey":
                draw.ellipse((26, y + 2, 72, y + 48), fill=["#5b8def", "#e0795b", "#5bb98c", "#b37feb", "#d8a232"][sum(map(ord, name)) % 5])
            if effect == "names cut off":
                draw.rounded_rectangle((left, y + 2, left + 130, y + 18), 6, fill="#8a8f96")
            else:
                draw.text((left, y), name, font=bold, fill=name_ink)
            draw.text((left + max(150, int(draw.textlength(name, font=bold)) + 20), y + 5), clock, font=small, fill="#8a8f96")
            for k, t in enumerate(lines):
                draw.text((left, y + size + 6 + k * (size + 8)), t, font=font, fill=ink)
            boxes.append((left - 8, y - 4, left + max(draw.textlength(t, font=font) for t in lines + [name]) + 12, y + tall - 6))
            y += tall + 10
    if effect == "half loaded":
        for k in range(3):
            draw.rounded_rectangle((60, y + 10 + k * 62, width - 140 - k * 70, y + 52 + k * 62), 12, fill="#8a8f96")
        y += 200
        draw.ellipse((width // 2 - 22, y, width // 2 + 22, y + 44), outline="#8a8f96", width=6)
        y += 50
    height = int(y + 24)
    image = image.crop((0, 0, width, height))
    draw = ImageDraw.Draw(image)
    if effect in ("circle", "arrow"):
        x0, y0, x1, y1 = boxes[inner["marked"] - 1]
        if effect == "circle":
            for _ in range(2):
                j = lambda: rng.randint(-7, 7)
                draw.rounded_rectangle((max(x0 - 12 + j() // 2, 2), y0 - 9 + j() // 2, min(x1 + 12 + j() // 2, width - 3), y1 + 9 + j() // 2), 38, outline="#e02020", width=4)
        else:
            side = 1 if width - x1 >= 60 else -1  # a right-hand bubble is pointed at from the left
            tx, ty = (x1 + 8 if side > 0 else max(x0 - 8, 14)), (y0 + y1) / 2
            end = (max(3, min(tx + side * 110, width - 4)), ty + 45)
            draw.line((end, (tx, ty)), fill="#e02020", width=6)
            draw.line(((tx + side * 22, ty - 4), (tx, ty), (tx + side * 8, ty + 24)), fill="#e02020", width=6)
    if effect == "cropped":
        image = image.crop((int(width * .02), 70, int(width * .97), height - 10))
    if effect == "low quality":
        image = image.resize((image.width // 2, image.height // 2), Image.BILINEAR).resize((image.width, image.height), Image.BILINEAR)
    return image


def draw_wave(wave, here=image_slots.HERE):
    slots = {s["id"]: s for f in sorted((here / "slots").glob(f"{wave}-W*.json")) for s in json.loads(f.read_text(encoding="utf-8"))}
    images = OUT / "images"
    images.mkdir(parents=True, exist_ok=True)
    (OUT / "grids").mkdir(exist_ok=True)
    forms, total = {}, Counter()
    for file in sorted((here / "out").glob(f"{wave}-W*.jsonl")):
        kept = []
        for line in file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            slot = slots[row["id"]]
            if row.get("skip"):
                total["skipped"] += 1
            elif errors := row_errors(slot, row):
                line = json.dumps({"id": row["id"], "skip": "failed the check: " + "; ".join(errors)}, ensure_ascii=False)
                total["failed"] += 1
            else:
                inner, effect = row["inner"], slot["effect"]
                image_id = f"scr_{wave.lower()}_{row['id'][-4:]}"
                render(inner, slot["look"], effect, Random(image_id)).save(images / f"{image_id}.jpg", quality=25 if effect == "low quality" else 90)
                lines = [{"sender": CUT if effect == "names cut off" else a, "text": b} for a, b in inner["messages"]]
                said = f"a screenshot of a chat titled '{inner['title']}' ({slot['look']} look)"
                if effect == "cropped":
                    said = f"a cropped screenshot of a chat with the top cut off ({slot['look']} look)"
                elif effect == "half loaded":
                    said += ", the rest of it not loaded"
                elif effect == "low quality":
                    said += ", blurry but readable"
                elif effect == "names cut off":
                    said += ", with the sender names blanked out"
                elif effect:
                    said += f", with a hand-drawn red {effect} on the message '{inner['messages'][inner['marked'] - 1][1]}'"
                forms[row["id"]] = {"description": said, "layout": {"lines": lines}, "text_in_image": " / ".join(f"{x['sender']}: {x['text']}" for x in lines)}
                total["drawn"] += 1
            kept.append(line)
        file.write_text("\n".join(kept) + "\n", encoding="utf-8")
    path = here / f"slots/{wave}.key.jsonl"
    keys = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    for key in keys:
        for found in key["forms"].values():
            found[0].update(forms.get(key["id"], {}))
    path.with_suffix(".tmp").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys), encoding="utf-8")
    path.with_suffix(".tmp").replace(path)
    names = sorted(images.glob(f"scr_{wave.lower()}_*.jpg"))
    for start in range(0, len(names), 6):
        sheet = Image.new("RGB", (1500, 1300), "white")
        pen = ImageDraw.Draw(sheet)
        for k, name in enumerate(names[start:start + 6]):
            x, y = k % 3 * 500 + 5, k // 3 * 650 + 34
            with Image.open(name) as im:
                im.thumbnail((490, 600))
                sheet.paste(im, (x, y))
            pen.text((x, y - 28), name.stem[-4:], fill="black", font=ImageFont.load_default(22))
        sheet.save(OUT / "grids" / f"g{start // 6 + 1:02d}.jpg", quality=90)
    print(dict(total), len(names), "pictures", (len(names) + 5) // 6, "grids")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    raise SystemExit({"make": make, "check": check, "draw": draw_wave}[command](*args))
