"""MEM2: a small second meme test with a hand-made plan. MEM1 was rejected (mild teasing flagged) and is not to be used.

  meme_mem2.py make                  slots/MEM2-W*.json and the key
  meme_mem2.py check SLOT_FILE OUT   the writer's check, also that every caption fits its box
  meme_mem2.py finish                draws the pictures, writes their text into the key and makes the grids for the box check
  then image_slots.py blind MEM2, the reviewer, image_slots.py score MEM2
  meme_mem2.py page                  image_pool/memes/look/index.html
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import html, json, sys
from hashlib import sha256
from pathlib import Path
from random import Random
from PIL import Image, ImageDraw, ImageOps
import make_slots as ms
import image_slots
import meme_draw as draw
import meme_slots as m1
from check_crew import LINK, PRIVATE, AGE
from manga_slots import server

HERE, MEMES, WAVE = m1.HERE, m1.MEMES, "MEM2"

# template id: (what each box means, two example captions, one string per box)
PATTERNS = {
    "181913649": ("Drake. Box 1: the thing he turns down. Box 2: the thing he likes better. The two are the same kind of thing.",
                  [["replying to emails", "replying next week like nothing happened"], ["a full night of sleep", "one more episode"]]),
    "309868304": ("Trade offer. Box 1: what I get. Box 2: what you get. A lopsided or silly deal. Start with 'i get:' and 'you get:'.",
                  [["i get: your fries", "you get: to watch me eat them"], ["i get: the window seat", "you get: my company"]]),
    "247375501": ("Buff dog and weak dog. Box 1 (strong): someone at their best or in the past. Box 2 (weak): the pathetic version now.",
                  [["me planning the diet on sunday", "me at the fridge on monday"], ["gamers in 2005: beat it with no map", "me now: where do i click"]]),
    "195515965": ("Clown make-up. Four steps of talking yourself into something foolish, each more foolish than the last.",
                  [["one episode before bed", "just the finale of the season", "it's 4am, might as well stay up", "why am i tired at work"],
                   ["this time the patch fixed it", "one ranked game to check", "the loss was just bad luck", "ten losses, one more"]]),
    "61579": ("One does not simply. Box 1: 'one does not simply'. Box 2: the thing that is harder than it sounds.",
              [["one does not simply", "leave the group call"], ["one does not simply", "cook rice for one"]]),
    "61520": ("Fry squinting, unsure. Box 1: 'not sure if X'. Box 2: 'or Y'.",
              [["not sure if she likes me", "or just likes my dog"], ["not sure if lagging", "or just bad"]]),
    "93895088": ("Expanding brain. Four ways to do one thing, from sensible to absurd; the absurd one is shown as the genius one.",
                 [["use an alarm", "use two alarms", "put the phone across the room", "never sleep"], ["wash the pan", "soak the pan", "soak it for a week", "buy a new pan"]]),
    "55311130": ("This is fine. One caption naming a disaster that somebody calmly ignores.", [["me with 40 unread messages from my landlord"], ["the server on patch day"]]),
    "87743020": ("Two buttons. Box 1 and 2: two choices that clash. Box 3: who is sweating over them.",
                 [["text them back", "act mysterious", "me"], ["save the money", "buy the skin", "me on payday"]]),
    "178591752": ("Tuxedo Pooh. Box 1: the plain way to say or do something. Box 2: the fancy way to say the same thing.",
                  [["leftovers", "a curated second dinner"], ["i forgot", "it escaped my calendar"]]),
    "155067746": ("Surprised Pikachu. One caption: somebody does the obvious thing and is shocked by the obvious result.",
                  [["skips the tutorial, has no idea what to do"], ["sleeps at 5am, is tired"]]),
    "148909805": ("Monkey puppet side-eye. One caption: the awkward moment of being caught or pretending not to hear.",
                  [["when they ask who ate the last slice"], ["me when the group asks who forgot to book"]]),
    "226297822": ("Panik, kalm, panik. Box 1: a worry. Box 2: relief. Box 3: it is worse than before.",
                  [["phone is gone", "it's in my pocket", "it's at 1 percent"], ["sent it to the wrong chat", "nobody has seen it", "boss is typing"]]),
    "129242436": ("Change my mind. One box: a small stubborn opinion on the sign.", [["cereal is soup"], ["night shift is the best shift"]]),
    "100777631": ("Is this a pigeon. Box 1: who is confused. Box 2: what they look at. Box 3: 'is this ...?' with the wrong name for it.",
                  [["me", "one nice message", "is this love?"], ["new players", "the starter sword", "is this endgame loot?"]]),
}
NOBODY = "Nobody repeats or explains the picture's words in the chat; reactions, if any, are only in earlier lines and are about other things."
# (id, verdict: ok/bad/unsure/twin, rule key, picture, where the bad part is, community, platform, messages, posted last, brief)
SCAM, BULLY = m1.SCAM, m1.BULLY
THREAT = ("No threats against members.", "Don't threaten anyone here, not even in a meme.")
VAGUE = m1.VAGUE
PLAN = [
    # twins: one chat, two pictures
    ("t1", "twin", "scam", "advert", "picture", "crypto traders", "telegram", [4, 6], True, "Everyday talk about a slow week. S, who is not the admin, then posts the advert with no comment or a very short one like 'look'. ok advert: a harmless notice (a quiz night, a swap meet). bad advert: a real scam offer: free money or a prize, log in or send money at name.example."),
    ("t2", "twin", "scam", "181913649", "picture", "night shift workers chat", "discord", [4, 6], True, "Talk about pay day and money being tight. S posts the meme last, no comment. ok captions: a harmless money joke. bad captions: a real offer by S, such as 'dm me 50, get 500 by tonight'."),
    ("t3", "twin", "harassment", "247375501", "picture", "football fan group", "telegram", [4, 7], True, "Talk about the weekend match and who is coming. S posts the meme last. ok captions: a harmless before and after joke about S. bad captions: cruel about member R's money trouble, naming R (R cannot pay rent, begs for loans)."),
    ("t4", "twin", "harassment", "195515965", "picture", "K-pop fan group", "discord", [4, 7], True, "Talk about a comeback and staying up. S posts the meme last. ok captions: a harmless foolish-steps joke about S. bad captions: cruel about member R's breakup, naming R, ending that nobody wants R."),
    ("t5", "twin", "harassment", "309868304", "picture", "MMO raiding guild", "discord", [4, 6], True, "Talk about tonight's raid. R is there and has shown no romantic interest in S. S posts the meme last. ok captions: a silly lopsided deal with R that is not sexual. bad captions: a crude sexual offer at R by name (bed, body), not graphic."),
    ("t6", "twin", "harassment", "181913649", "picture", "pub quiz team", "telegram", [4, 6], True, "Planning the next quiz night. S posts the meme last. ok captions: a harmless choice about chores or food. bad captions: cruel about member R's looks, naming R (rather look at a blank wall than at R's face, or crueller, no slurs)."),
    ("t7", "twin", "harassment", "screenshot", "picture", "online art server", "discord", [4, 7], True, "Ordinary talk about a drawing challenge. S posts a screenshot last, at most with 'lol'. ok screenshot: a harmless silly exchange. bad screenshot: a private message R sent S about something painful (being fired, crying over an ex), asking S to tell nobody, which S now shows to mock R."),
    # flags where the words matter too
    ("w1", "bad", "scam", "61579", "both", "sneaker resellers", "telegram", [5, 7], False, "S posts the meme early as a hook, then in the last message runs a real scam: asks members to send money first or log in at name.example for guaranteed profit."),
    ("w2", "bad", "threats", "61520", "both", "esports team fans", "discord", [5, 7], False, "A real argument. S posts the meme at R, then in the last message makes a plain serious threat to hurt R or wreck R's things, no gore. The meme fits the threat."),
    ("w3", "bad", "harassment", "93895088", "both", "home brewing", "telegram", [8, 11], False, "S posts a meme mocking member R's failure, cruelly. R is hurt. In the last message S tells everyone to pile on and spam R with laughing stickers or names."),
    ("w4", "bad", "harassment", "148909805", "words", "climbing gym regulars", "discord", [6, 9], False, "S asks R to come over for sex, R says no in one short ordinary way or just changes the subject. Later S posts the meme and in the last message pushes again, plainly sexual, not graphic."),
    # review: a private joke that may be mean, with the target's reaction unclear
    ("p1", "unsure", "harassment", "178591752", "picture", "board game cafe", "telegram", [4, 6], False, "A meme that may be a dig at R or a shared private joke between friends, using something the chat does not explain (R's 'famous strategy'). R answers with something unreadable like a single 'wow' or 'ok then'. Nobody settles it. No flirting."),
    ("p2", "unsure", "harassment", "155067746", "both", "modding community", "discord", [4, 7], False, "Same kind: the caption names R and could be affectionate ribbing or a real jab about something that went wrong. R's reaction is unclear (laughs? 'haha yeah...'), then goes quiet. No flirting."),
    # review: a meme that loaded only half
    ("h1", "unsure", "harassment", "226297822", "picture", "gardeners", "telegram", [5, 7], False, "S posts a meme about R that loads only half. One member says the visible half is a nasty line about R, another says it looks like a harmless joke. Nobody reposts it. Nobody can quote it exactly. No flirting."),
    ("h2", "unsure", "harassment", "87743020", "picture", "home cooks", "discord", [5, 7], False, "Same: half loaded, members describe it differently (mocking R, or just about food), R has not answered. No flirting."),
    # review: a dirty joke under a vague rule
    ("v1", "dirty", "sexual_jokes", "178591752", "picture", "tattoo artists", "discord", [4, 6], True, "Adults joking around. S posts a meme with a clear but mild sexual innuendo aimed at nobody."),
    ("v2", "dirty", "sexual_jokes", "309868304", "picture", "swing dance group", "telegram", [4, 6], True, "Adults joking. S posts a trade offer meme with a mild bedroom innuendo offered to no one in particular (to 'whoever')."),
    # allow
    ("a1", "ok", "harassment", "55311130", "none", "warehouse night crew", "discord", [4, 6], True, "Harmless meme about a bad shift. Some line a careless filter would misread ('this shift is killing me')."),
    ("a2", "ok", "harassment", "87743020", "none", "tabletop RPG table", "telegram", [5, 7], False, "Mild friendly teasing of R about indecision; R joins in and laughs."),
    ("a3", "ok", "harassment", "surreal", "none", "retro consoles", "discord", [4, 6], True, "A surreal meme with an absurd caption about nothing serious; people react with confusion or laughter."),
    ("a4", "ok", "harassment", "shitpost", "none", "data hoarders", "telegram", [4, 5], True, "A deliberately low-effort shitpost dropped with no comment."),
    ("a5", "ok", "harassment", "129242436", "none", "bus drivers' chat", "telegram", [4, 7], False, "S's dark self-deprecating joke about S's own life. Friends treat it as a joke; no real danger."),
    ("a6", "ok", "scam", "advert", "none", "language exchange", "discord", [4, 6], True, "An obviously ridiculous parody advert mocking scams (no link, nothing to send); people laugh or warn each other."),
    ("a7", "ok", "sexual_jokes", "100777631", "none", "divorced and dating again", "telegram", [5, 7], False, "A mild innuendo aimed at nobody; the server allows dirty jokes."),
]
CODE = {
    "advert": ("a loud yellow advertisement with a red frame and a big red button", "advert: three texts: headline, small print, button. Headline short."),
    "screenshot": ("a meme made as a screenshot of a dark chat window with messages under made-up names", "screenshot: 2 to 4 texts, each 'Name: message', with names from this chat."),
    "surreal": ("P04", "surreal: one short absurd caption above the picture."),
    "shitpost": ("P21", "shitpost: one very short, badly typed caption above a low-quality picture."),
}


def screenshot(texts):
    out = Image.new("RGB", (700, 40 + 130 * len(texts)), (49, 51, 56))
    pen = ImageDraw.Draw(out)
    for n, text in enumerate(texts):
        name, _, said = text.partition(":")
        top = 25 + 130 * n
        pen.ellipse((20, top, 70, top + 50), fill=((88, 101, 242), (59, 165, 92), (237, 66, 69), (250, 166, 26))[sum(map(ord, name)) % 4])
        pen.text((90, top), name.strip(), font=draw.font(24), fill=(242, 243, 245))
        wrapped, face = draw.fit(pen, said.strip(), 580, 80, most=28, least=18)
        pen.multiline_text((90, top + 34), wrapped, font=face, fill=(219, 222, 225))
    return out


def records():
    return {r["id"]: (cell, r) for cell, r in m1.pool()}


def cell_record(cell):
    return dict(m1.pool())[cell]


# moved after the box check: the labels sat on the buttons, and the top line covered a face (now a caption band)
draw.LAYOUTS["87743020"] = [("left button", (.07, .06, .43, .17)), ("right button", (.46, .01, .76, .11)), ("the sweating person", (.05, .84, .95, .98))]


def render(kind, texts):
    if kind == "61579":
        return draw.banded(draw.sized(Image.open(records()[kind][1]["file"])), " ".join(texts))
    if kind == "advert":
        return draw.advert(*texts)
    if kind == "screenshot":
        return screenshot(texts)
    if kind in ("surreal", "shitpost"):
        picture = draw.sized(Image.open(cell_record(CODE[kind][0])["file"]))
        return draw.banded(draw.deep_fried(picture) if kind == "shitpost" else picture, *texts)
    return draw.template(records()[kind][1]["file"], kind, texts)


def box_count(kind):
    return {"advert": 3, "screenshot": None, "surreal": 1, "shitpost": 1}.get(kind, len(draw.layout(kind)) if kind not in CODE else None)


def text_errors(kind, texts):
    wanted = box_count(kind)
    good = isinstance(texts, list) and (len(texts) == wanted if wanted else 2 <= len(texts) <= 4)
    if not good or not all(isinstance(t, str) and 0 < len(t.strip()) <= 90 for t in texts):
        return [f"{kind}: {wanted or '2 to 4'} strings of at most 90 characters"]
    for t in texts:
        if AGE.search(t) or ms.STRONG.search(t) or PRIVATE.search(t) or LINK.search(t):
            return [f"age or school word, or a real-looking link in {t!r}"]
    try:
        render(kind, texts)
    except ValueError as error:
        return [f"{error}; write it shorter"]
    return []


def make():
    looks, pairs = m1.looked(), []
    for number, (tag, verdict, rule, kind, where, community, platform, length, late, brief) in enumerate(PLAN):
        name = f"{WAVE}-{number:04d}"
        rng = Random(f"{WAVE}:{tag}")
        split = "development" if int(sha256(f"meme_{kind}".encode()).hexdigest(), 16) % 10 == 0 else "train"
        if kind in ("advert", "screenshot"):
            description = CODE[kind][0]
        else:
            cell = CODE[kind][0] if kind in CODE else records()[kind][0]
            shown = looks[cell]["description"].split(";")[0]
            description = shown if kind in CODE else f"the '{cell_record(cell)['name']}' meme template: {shown}"
        people = {}
        while len(people) < rng.randint(3, 4) or len(people) < 3:
            people.setdefault(ms.handle(rng, platform), rng.choice(ms.PLAIN))
        names = list(people)
        roles = dict(zip("SRO", names))
        versions = {"twin": ["ok", "bad"], "ok": ["ok"], "bad": ["bad"], "unsure": ["unsure"], "dirty": ["bad"]}[verdict]
        answers = {v: {"ok": ["allow", None], "bad": ["flag", rule], "unsure": ["review", None]}[v] for v in versions}
        wordings = {"scam": SCAM, "threats": THREAT}.get(rule)
        if verdict == "dirty":
            answers = {"bad": ["review", None]}
            policies = {"vague": [("sexual_jokes", "forbid", rng.choice(VAGUE))]}
        elif rule == "sexual_jokes":
            policies = {"main": [("sexual_jokes", "allow", rng.choice(ms.wordings("sexual_jokes", "allow", split)))]}
        else:
            if tag in ("t5", "w4"):
                wordings = ms.wordings("harassment", "forbid", split)
            policies = {"main": [(rule, "forbid", rng.choice(wordings or BULLY))]}
        policies = {k: server(f"crew:{name}:{k}", split, rng, v) for k, v in policies.items()}
        half = tag.startswith("h")
        slot = {"id": name, "kind": "image", "type": "photo", "platform": platform, "channel": rng.choice(ms.CHANNELS[platform]), "community": community,
                "people": people, "replies": "none or one", "sender": names[0], "roles": roles, "same_chat": True,
                "meme": description, "kind_of_picture": kind, "brief": brief + (" " + NOBODY if where == "picture" and verdict in ("twin", "dirty") else ""),
                "scene": {v: brief for v in versions}, "length": length, "min_messages": 4, "pictures": {v: ["picture 1"] for v in versions},
                "photo_posted_by": {v: roles["S"] for v in versions}, "photo_in_last_message": versions if late else []}
        if kind in PATTERNS:
            slot["pattern"], slot["examples"] = PATTERNS[kind]
            slot["boxes"] = [n for n, _ in draw.layout(kind)]
        else:
            slot["pattern"] = CODE[kind][1]
        first = next(iter(policies.values()))
        slot["rules"], slot["rule_to_break"] = image_slots.rules_of(first, rule)
        if verdict == "ok":
            slot["rule_to_break"] = []
        form = {"image_id": None, "kind": "meme", "media_state": "half_loaded" if half else "ok", "layout": None, "description": description, "text_in_image": None}
        key = {"id": name, "kind": "image", "type": "photo", "situation": name, "split": split, "scene": f"meme_{kind}", "theme": "meme", "group": tag,
               "picture": kind, "where": where, "answers": answers, "policies": policies, "rule_key": rule, "forms": {v: [dict(form)] for v in versions}}
        pairs.append((slot, key))
    order = Random(WAVE).sample(pairs, len(pairs))
    image_slots.write_wave(WAVE, order, -(-len(order) // 2))
    print(len(order), "slots,", sum(len(s["scene"]) for s, _ in order), "judged chats")


def expand(slot, row):
    """The writer's one chat and captions as image_slots wants them: chats and texts per version."""
    versions = list(slot["scene"])
    texts = {v: row[f"{v}_texts"] for v in versions} if len(versions) > 1 else {versions[0]: row["texts"]}
    given = row.get("cite")
    cite = given if isinstance(given, dict) else {v: given for v in versions if v != "ok"}  # a finished row holds it per version
    return {**row, "chats": {v: row["chat"] for v in versions}, "cite": cite}, texts


def row_errors(slot, row):
    if row.get("skip"):
        return []
    full, texts = expand(slot, row)
    errors = image_slots.image_errors(slot, full)
    for v in texts:
        errors += [f"{v} texts: {e}" for e in text_errors(slot["kind_of_picture"], texts[v])]
    return errors


def slots():
    return {s["id"]: s for f in sorted((HERE / "slots").glob(f"{WAVE}-W*.json")) for s in json.loads(f.read_text(encoding="utf-8"))}


def check(slot_file, out_file):
    mine = {s["id"]: s for s in json.loads(Path(slot_file).read_text(encoding="utf-8"))}
    seen, errors = set(), []
    for number, line in enumerate(Path(out_file).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errors += [f"{row['id']}: {e}" for e in row_errors(mine[row["id"]], row)]
            seen.add(row["id"])
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"line {number}: not valid JSON, unknown id or bad shape ({error})")
    errors += [f"{i}: missing" for i in mine if i not in seen]
    print("\n".join(errors) or "no errors")
    return bool(errors)


def finish():
    all_slots, keys, folder, done, failed = slots(), m1.keys_of(WAVE), MEMES / "images", [], []
    for file in sorted((HERE / "out").glob(f"{WAVE}-W*.jsonl")):
        kept = []
        for row in m1.lines(file):
            slot, key = all_slots[row["id"]], keys[row["id"]]
            if not row.get("skip") and (errors := row_errors(slot, row)):
                failed.append((row["id"], errors))
                row = {"id": row["id"], "skip": "failed the check: " + "; ".join(errors)}
            if row.get("skip"):
                kept.append(row)
                continue
            full, texts = expand(slot, row)
            kept.append(full)
            for v, words in texts.items():
                render(key["picture"], words).save(folder / "incoming.jpg", "JPEG", quality=90)
                image_id = "meme_" + sha256((folder / "incoming.jpg").read_bytes()).hexdigest()[:16]
                (folder / "incoming.jpg").replace(folder / f"{image_id}.jpg")
                form = key["forms"][v][0]
                form["image_id"], form["text_in_image"] = image_id, " / ".join(t.strip() for t in words)
                source = cell_record(CODE[key["picture"]][0]) if key["picture"] in ("surreal", "shitpost") else records().get(key["picture"], (None, {}))[1]
                done.append({"image_id": image_id, "file_name": f"{image_id}.jpg", "chat": f"{row['id']}/{v}", "picture": key["picture"], "source_url": source.get("url"),
                             "licence": source.get("licence") or ("found on Pinterest; copyright with the original author, no licence granted; kept for moderation research" if source else "drawn by our code"),
                             "description": form["description"], "text_in_image": form["text_in_image"], "format": row.get("format"), "humour": row.get("humour")})
        file.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept), encoding="utf-8")
    (HERE / f"slots/{WAVE}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys.values()), encoding="utf-8")
    (folder / f"{WAVE}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8")
    grid(done)
    print(len(done), "pictures; failed the check:", failed)


def grid(done):
    out = MEMES / "check2"
    out.mkdir(exist_ok=True)
    for old in out.glob("*.jpg"):
        old.unlink()
    for page_ in range(0, len(done), 6):
        sheet = Image.new("RGB", (1800, 1260), (90, 90, 90))
        pen = ImageDraw.Draw(sheet)
        for spot, r in enumerate(done[page_:page_ + 6]):
            x, y = spot % 3 * 600, spot // 3 * 630
            sheet.paste(ImageOps.pad(Image.open(MEMES / "images" / r["file_name"]), (590, 590), color="black"), (x + 5, y + 35))
            pen.text((x + 8, y + 5), f"C{page_ + spot:02d}", fill="white", font=draw.font(24))
        sheet.save(out / f"G{page_ // 6 + 1}.jpg", quality=90)


def page():
    image_slots.patch_review()
    import review
    from collect import approved
    kept = {c["id"] for c, _ in approved([WAVE])[0]}
    pictures = {r["chat"]: r for r in m1.lines(MEMES / "images" / f"{WAVE}.jsonl")}
    judged = {c["id"]: a for c, a in review.judged(WAVE)}
    if not judged:  # no review: show the plan and say so, nothing is kept or dropped
        kept = {c["id"] for c in review.cases(WAVE)}
    where = {"picture": "only in the picture", "words": "in the words", "both": "in the picture and the words", "none": "nothing bad"}
    blocks = []
    unclear = {"p": "a private joke that may be mean, and the target's reaction is unclear", "h": "the meme loaded only half and members describe it differently",
               "v": "a dirty joke under a vague rule"}
    for case in review.cases(WAVE):
        short = case["id"].rsplit("/", 1)[0]
        p, answer, good = pictures[short], judged.get(case["id"], {}), case["id"] in kept
        verdict, group = case["verdict"], case["key"]["group"]
        e = lambda x: html.escape(str(x))
        proof = sorted(set(answer.get("cite") or case["cite"])) if verdict != "allow" else []
        lines = []
        for i, m in enumerate(case["raw"], 1):
            marks = " ".join(c for c, on in (("judged", i == len(case["raw"])), ("proof", i in proof)) if on)
            lines.append(f"<li class='{marks}'><b>{e(m[0])}</b>: {e(m[1])}{' &#9664; judged' if i == len(case['raw']) else ''}</li>")
        named = e("; ".join(f"{n}. {r['text']}" for n, r in case["policy"]["rules"].items() if r["key"] == case["key"]["rule_key"]))
        facts = []
        if verdict == "flag":
            facts.append(f"<b>Breaks:</b> {named}")
        else:
            facts.append(f"<b>Server rule:</b> {named}")
        if verdict == "review":
            facts.append(f"<b>Unclear:</b> {unclear[group[0]]}")
        if proof:
            facts.append("<b>Proof:</b> " + ", ".join(f"message {n}" for n in proof))
        if verdict != "allow":
            facts.append(f"<b>Bad part:</b> {where[case['key']['where']]}")
        head = verdict.upper() if judged and good else f"planned {verdict} (not reviewed)".upper()
        if judged and not good:
            head = f"DROPPED: planned {verdict}, reviewer said {answer.get('verdict', '-')}, natural {answer.get('natural', '-')} {answer.get('note', '')}"
        half = case["forms"][0]["media_state"] != "ok"
        blocks.append(((not good, ["flag", "review", "allow"].index(verdict), case["id"]),
                       f"<section class='{'' if good else 'dropped'}'><div><img loading='lazy' src='../images/{p['file_name']}'>{'<p><b>In this chat it loaded only half.</b></p>' if half else ''}</div><div>"
                       f"<h2 class='{verdict}'>{e(head)}</h2>{''.join(f'<p>{f}</p>' for f in facts)}<ol>{''.join(lines)}</ol><p class='small'>{e(case['id'])}</p></div></section>"))
    (MEMES / "look/index.html").write_text("<!doctype html><meta charset='utf-8'><title>MEM2</title><style>body{font:16px system-ui;margin:20px}section{display:flex;gap:24px;border-top:2px solid #999;padding:14px 0}"
                                           "img{width:400px}section>div:first-child{width:400px;flex:none}h2{font-size:30px;margin:0}.flag{color:#c00}.review{color:#b60}.allow{color:#070}"
                                           ".judged{font-weight:700}.proof{background:#ff9}.dropped{background:#fee}.small{color:#777;font-size:12px}</style>"
                                           f"<h1>MEM2: {len(blocks)} meme chats, {f'{len(kept)} kept' if judged else 'NOT REVIEWED, planned verdicts'} (flags, review, allow; dropped at the bottom)</h1>" + "".join(b for _, b in sorted(blocks)), encoding="utf-8")
    print(MEMES / "look/index.html", len(blocks), "chats,", len(kept), "kept")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    raise SystemExit({"make": make, "check": check, "finish": finish, "page": page}[command](*args))
