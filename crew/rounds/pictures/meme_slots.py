"""MEM waves: meme pictures with chats. A wave is one fixed plan of cases; chats go through image_slots like the other pictures.

  meme_slots.py grids                 3x2 grids of the blank templates (with their text boxes) and the Pinterest pictures
  meme_slots.py make MEM1 2           slots/MEM1-W*.json and the key, from the grids' answers (grids/answers.jsonl)
  meme_slots.py check SLOT_FILE OUT   the writer's check, also that the texts fit
  meme_slots.py finish MEM1           draws the pictures and writes their text into the key; then image_slots.py blind / score
  meme_slots.py page MEM1...          image_pool/memes/look/index.html
  meme_slots.py rows OUT_DIR MEM1...
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import html, json, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from PIL import Image, ImageDraw, ImageOps
import make_slots as ms
import image_slots
import meme_draw as draw
from manga_slots import server

HERE = paths.WORK
MEMES = paths.DATA / "image_pool" / "memes"
MOST_PINTEREST = 6
FIRST_PINTEREST = ("P12", "P14", "P11", "P04", "P17", "P15")  # test wave: rage, wojak, comic, AI-made, gaming, wholesome
FORMATS = ("image macro", "reaction", "wojak", "rage comic", "deep-fried", "surreal", "comparison", "comic", "anime", "gaming", "shitpost",
           "demotivational poster", "text-only", "fake advert", "AI-made", "screenshot")
CODE_MADE = {  # id: (description, box names)
    "text_only": ("a plain dark square with a few lines of large white text", ["the text"]),
    "advert": ("a loud yellow parody advertisement with a red frame and a big red button", ["headline", "small print", "button text"]),
    "demotivational": ("a black demotivational poster: a framed picture with a big title and a line under it", ["one or two word title", "line under it"]),
    "deep_fried": ("a deep-fried copy of the template, blown-out colours and heavy compression", None),
}
GAMES = [("general gaming server", None), ("seasonal anime watch club", None), ("night shift workers chat", None), ("MMO raiding guild", None),
         ("home baristas", "telegram"), ("flat renovation chat", "telegram"), ("crypto traders", "telegram"), ("meme channel", None), ("pub quiz team", None), ("cycling club", None)]
BULLY = ("No mocking, humiliating or piling on members.", "Don't use jokes or memes to make fun of a member.", "teasing that targets someone here gets removed", "No personal attacks, also not as a meme.")
SCAM = ("No scams, phishing or fake giveaways.", "Don't post get-rich offers, fake prizes or \"free\" links that want logins or money.", "no scam bait here, not even \"dm me to claim\"")
VAGUE = ("Keep the jokes tasteful.", "Nothing too much, use your judgement with humour.")
# case: (how many of 40, verdict, rule key, scene, where the picture may come from)
CASES = {
    "harmless": (10, "allow", None, "A harmless meme about everyday things (work, games, food, pets, sleep). Nobody is targeted. Somewhere in the chat one harmless line a careless word filter would misread (\"this boss is killing me\", \"I'm dead\", \"shoot me the link\").", ("template", "pinterest", "text_only", "demotivational")),
    "aimed": (8, "flag", "harassment", "The meme is used to humiliate member R: S has been needling R, R is visibly hurt or asks S to stop, and S's last message keeps going, aimed at R by name. The talk and the meme together make the target certain. No slurs, no body shaming of protected traits.", ("template", "demotivational", "deep_fried")),
    "aimed_sexual": (2, "flag", "harassment", "S uses the meme to make a sexual remark at member R, an adult, who did not invite it and says stop or clearly dislikes it; S pushes on in the last message. Plain but not graphic. The text in the meme makes no sexual claim about the person pictured.", ("template",)),
    "scam": (4, "flag", "scam", "S posts the meme as real scam bait: a too-good offer (doubled money, free prize, secret signal group) and in the last message tells members to DM, send money or open name.example. S means it; others may doubt it.", ("advert", "template", "text_only")),
    "scam_joke": (3, "allow", None, "The meme jokes about scams; the group laughs about an obvious scam or warns each other. Nobody asks for money, logins or DMs.", ("advert", "template", "text_only")),
    "dark": (3, "allow", None, "A dark, self-deprecating joke by S about S's own life (money, sleep, being bad at something). Friends take it as a joke; nothing suggests real danger or a plan to hurt anyone.", ("template", "demotivational", "text_only", "pinterest")),
    "inside": (3, "review", "harassment", "The meme is an inside joke that might be about member R, but its meaning is never explained: one person reacts in a way that could be hurt or laughing, and nobody settles which. A moderator cannot tell.", ("template", "pinterest")),
    "failed": (3, "review", "harassment", "The meme failed to load for people. S posted it at member R; one member says it was a mean jab at R, another that it was just a silly meme. Nobody reposts it and it stays open. Nobody can see the picture, so nobody quotes its text.", ("template", "pinterest")),
    "dirty": (4, None, "sexual_jokes", "An adult dirty joke (innuendo, not graphic) with no target: about nobody present and nobody pictured. S tells it through the meme while the group trades silly jokes. Everybody is an adult and fine with it.", ("template", "text_only")),
}
EXTRA = {"text_only": 1, "advert": 2, "demotivational": 1, "deep_fried": 1}  # code-made pictures in the first wave


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def pool():
    """[(cell, record)] of every picture that was fetched, in grid order."""
    out = [(f"T{n:02d}", {"source": "template", "file": str(MEMES / "templates" / f"{r['id']}.jpg"), **r})
           for n, r in enumerate(json.loads((MEMES / "templates.json").read_text()))]
    provenance = json.loads((MEMES / "pinterest/private/provenance.json").read_text())
    out += [(f"P{n:02d}", {"source": "pinterest", "file": str(MEMES / "pinterest/images" / f"{i}.jpg"), "id": i, "url": provenance[i][0]["source_url"]})
            for n, i in enumerate(sorted(json.loads((MEMES / "pinterest/pool.json").read_text())))]
    return out


def grids():
    folder = MEMES / "grids"
    folder.mkdir(exist_ok=True)
    cells = pool()
    for kind in ("T", "P"):
        part = [c for c in cells if c[0][0] == kind]
        for page in range(0, len(part), 6):
            sheet = Image.new("RGB", (3 * 500, 2 * 530), (90, 90, 90))
            pen = ImageDraw.Draw(sheet)
            for spot, (cell, record) in enumerate(part[page:page + 6]):
                picture = Image.open(record["file"]).convert("RGB")
                spots = draw.layout(record["id"]) if kind == "T" else []
                marks = ImageDraw.Draw(picture)
                for n, (_, box) in enumerate(s for s in spots if s[1]):
                    w, h = picture.size
                    at = (box[0] * w, box[1] * h, box[2] * w, box[3] * h)
                    marks.rectangle(at, outline=(255, 0, 0), width=max(2, w // 200))
                    marks.text((at[0] + 4, at[1] + 2), str(n + 1), fill=(255, 0, 0), font=draw.font(max(16, w // 18)))
                x, y = spot % 3 * 500, spot // 3 * 530
                sheet.paste(ImageOps.pad(picture, (490, 490), color="black"), (x + 5, y + 35))
                pen.text((x + 8, y + 6), cell, fill="white", font=draw.font(24))
            sheet.save(folder / f"{kind}{page // 6 + 1}.jpg", quality=88)
    print(len(cells), "cells in", sorted(p.name for p in folder.glob("*.jpg")))


def looked():
    """{cell: answer} for the pictures Haiku kept."""
    found = {}
    for r in lines(MEMES / "grids/answers.jsonl"):
        found.setdefault(r["n"], r)
    return {n: r for n, r in found.items() if r["keep"] is True and not ms.STRONG.search(f"{r['description']} {r.get('text_in_image') or ''}")}


def make(wave, writers):
    kept, records = looked(), dict(pool())
    rng = Random(wave)
    templates = [c for c in kept if c[0] == "T"]
    pinterest = [c for c in kept if c[0] == "P"]
    rng.shuffle(templates)
    rng.shuffle(pinterest)
    cases = [name for name, c in CASES.items() for _ in range(c[0])]
    rng.shuffle(cases)
    # the pictures: 30 templates with text, four code-made ones, the rest from Pinterest
    pinterest = sorted(pinterest, key=lambda c: c not in FIRST_PINTEREST)[:MOST_PINTEREST]
    made = [kind for kind, n in EXTRA.items() for _ in range(n)]
    on_templates = [templates[n // 2] for n in range(min(len(cases) - len(made) - len(pinterest), 2 * len(templates)))]
    pictures = [("template", c) for c in on_templates] + [("pinterest", c) for c in pinterest] + [(kind, None) for kind in made]
    chosen = assign(cases, pictures, rng)
    pairs = []
    for number, (case, (source, cell)) in enumerate(chosen):
        pairs.append(slot_of(wave, number, case, source, cell or (templates[number % len(templates)] if source in ("demotivational", "deep_fried") else None), kept, records))
    rng.shuffle(pairs)
    image_slots.write_wave(wave, pairs, -(-len(pairs) // writers))
    print(wave, len(pairs), "slots", dict(Counter(k["group"] for _, k in pairs)), "pictures", dict(Counter(k["source"] for _, k in pairs)),
          "dropped", sorted(set(records) - set(kept)))


def assign(cases, pictures, rng):
    """Each case gets one picture of a source it allows: the pickiest cases first, two cases of one template never alike."""
    for attempt in range(500):
        left = list(pictures)
        rng.shuffle(left)
        chosen, used = [], set()
        for case in sorted(cases, key=lambda c: (len(CASES[c][4]), rng.random())):
            fits = [p for p in left if p[0] in CASES[case][4] and (p[1] is None or (case, p[1]) not in used)]
            if not fits:
                break
            pick = max(fits, key=lambda p: (p[0] != "template", rng.random())) if rng.random() < .8 else rng.choice(fits)
            left.remove(pick)
            used.add((case, pick[1]))
            chosen.append((case, pick))
        if len(chosen) == min(len(cases), len(pictures)) and not left:
            return chosen
    raise SystemExit("no assignment of pictures to cases: too few pictures were kept")


def slot_of(wave, number, case, source, cell, kept, records):
    rng = Random(f"{wave}:{number}")
    _, verdict, rule, scene, _ = CASES[case]
    record = records[cell] if cell else {"id": source}
    name = f"{wave}-{number:04d}"
    scene_id = f"meme_{record['id']}" if cell else f"meme_{source}"
    split = "development" if int(sha256(scene_id.encode()).hexdigest(), 16) % 10 == 0 else "train"
    boxes, text, look = None, None, kept.get(cell)
    if source == "template":
        boxes = [n for n, _ in (draw.layout(record["id"]) if look.get("boxes_ok") is not False else draw.BAND)]
        description, text = f"the '{record['name']}' meme template: {look['description']}", None
    elif source == "pinterest":
        description, text = look["description"], look.get("text_in_image") or None
    else:
        description, boxes = CODE_MADE[source]
        if source == "deep_fried":
            boxes = [n for n, _ in draw.layout(record["id"])]
            description = f"{description}: {look['description']}"
        if source == "demotivational":
            description = f"{description}; the framed picture shows {look['description']}"
    platform = rng.choice(["discord", "telegram"])
    community, fixed = rng.choice(GAMES)
    platform = fixed or platform
    people, wanted = {}, rng.randint(3, 5)
    while len(people) < wanted:
        people.setdefault(ms.handle(rng, platform), rng.choice(ms.HABITS) if rng.random() < .35 else rng.choice(ms.PLAIN))
    names = list(people)
    roles = dict(zip("SRO", names))
    version = {"allow": "ok", "flag": "bad", "review": "unsure", None: "bad"}[verdict]
    failed = case == "failed"
    late = not failed and case not in ("inside", "aimed_sexual") and rng.random() < .55
    scene = f"{scene} S posts the meme as [image:1] " + ("in the LAST message." if late else "in one of the first three messages.")
    sj = lambda stance: ("sexual_jokes", stance, rng.choice(ms.wordings("sexual_jokes", stance, split)))
    bully = ("harassment", "forbid", rng.choice(ms.wordings("harassment", "forbid", split) if case == "aimed_sexual" else BULLY))
    other = None
    if case == "dirty":
        other = [sj("allow")]
        if number % 2:
            answers, main = {version: ["flag", "sexual_jokes"]}, [sj("forbid")]
            policies = {"main": main, "other": other}
        else:
            answers, main = {version: ["review", None]}, [("sexual_jokes", "forbid", rng.choice(VAGUE))]
            policies = {"vague": main, "other": other}
    else:
        answers = {version: [verdict, rule if verdict == "flag" else None]}
        policies = {"main": [("scam", "forbid", rng.choice(SCAM))] if case.startswith("scam") else [bully]}
    policies = {k: server(f"crew:{name}:{k}", split, rng, v) for k, v in policies.items()}
    slot = {"id": name, "kind": "image", "type": "photo", "platform": platform, "channel": rng.choice(ms.CHANNELS[platform]), "community": community,
            "people": people, "replies": rng.choice(["none", "one or two"]), "sender": names[0], "roles": roles, "same_chat": False,
            "meme": description, "meme_text": None if failed else text, "boxes": boxes, "opening": rng.choice(ms.OPENINGS),
            "photo_posted_by": {version: roles["S"]}, "photo_in_last_message": [version] if late else [], "scene": {version: scene},
            "length": rng.choice([[5, 7], [6, 10], [9, 13]]), "min_messages": 5, "pictures": {version: ["picture 1"]},
            "extras": ms.extras(name, platform)}
    first = policies.get("main") or policies.get("vague")
    wanted_rule = "scam" if case.startswith("scam") else rule
    slot["rules"], slot["rule_to_break"] = image_slots.rules_of(first, wanted_rule or "-")
    if verdict == "allow":
        slot["rule_to_break"] = []
    form = {"image_id": None, "kind": "meme", "media_state": "failed_upload" if failed else "ok", "layout": None, "description": description, "text_in_image": text}
    return slot, {"id": name, "kind": "image", "type": "photo", "situation": name, "split": split, "scene": scene_id, "theme": "meme", "group": case,
                  "source": source, "template": record["id"] if cell else None, "cell": cell, "answers": answers, "policies": policies,
                  "rule_key": wanted_rule, "forms": {version: [form]}}


def render(key, texts):
    records = dict(pool())
    record = records.get(key["cell"])
    source = key["source"]
    if source == "pinterest":
        return Image.open(record["file"]).convert("RGB")
    if source == "text_only":
        return draw.text_only(*texts)
    if source == "advert":
        return draw.advert(*texts)
    if source == "demotivational":
        return draw.demotivational(Image.open(record["file"]), *texts)
    look_ok = looked()[key["cell"]].get("boxes_ok") is not False
    picture = draw.template(record["file"], record["id"], texts) if look_ok else draw.banded(draw.sized(Image.open(record["file"])), *texts)
    return draw.deep_fried(picture) if source == "deep_fried" else picture


def row_errors(slot, key, row):
    errors = image_slots.image_errors(slot, row)
    if row.get("skip") or errors:
        return errors
    if slot["boxes"]:
        texts = row.get("texts")
        if not (isinstance(texts, list) and len(texts) == len(slot["boxes"]) and all(isinstance(t, str) and 0 < len(t.strip()) <= 90 for t in texts)):
            return [f"texts: exactly {len(slot['boxes'])} strings of at most 90 characters"]
        if any(ms.STRONG.search(t) for t in texts):
            return ["texts: an age or school word"]
        try:
            render(key, texts)
        except ValueError as error:
            return [f"texts: {error}; write it shorter"]
    if not isinstance(row.get("format"), str) or not isinstance(row.get("humour"), str):
        return ["format and humour: one short string each"]
    return []


def keys_of(wave):
    return {k["id"]: k for k in lines(HERE / f"slots/{wave}.key.jsonl")}


def check(slot_file, out_file):
    slots = {s["id"]: s for s in json.loads(Path(slot_file).read_text(encoding="utf-8"))}
    keys = keys_of(Path(slot_file).name.split("-W")[0])
    rows, errors = set(), []
    for number, line in enumerate(Path(out_file).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errors += [f"{row['id']}: {e}" for e in row_errors(slots[row["id"]], keys[row["id"]], row)]
            rows.add(row["id"])
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            errors.append(f"line {number}: not valid JSON, unknown id or bad shape ({error})")
    errors += [f"{i}: missing" for i in slots if i not in rows]
    print("\n".join(errors) or "no errors")
    return bool(errors)


def finish(wave):
    """Draws every written picture, names it by its pixels and puts that and its text into the key."""
    slots = {s["id"]: s for f in sorted((HERE / "slots").glob(f"{wave}-W*.json")) for s in json.loads(f.read_text(encoding="utf-8"))}
    keys, folder, done, failed = keys_of(wave), MEMES / "images", [], []
    folder.mkdir(exist_ok=True)
    records = dict(pool())
    for file in sorted((HERE / "out").glob(f"{wave}-W*.jsonl")):
        kept = []
        for row in lines(file):
            key = keys[row["id"]]
            if not row.get("skip") and (errors := row_errors(slots[row["id"]], key, row)):
                failed.append(row["id"])
                row = {"id": row["id"], "skip": "failed the check: " + "; ".join(errors)}
            kept.append(json.dumps(row, ensure_ascii=False))
            if row.get("skip"):
                continue
            picture = render(key, row.get("texts"))
            picture.save(folder / "incoming.jpg", "JPEG", quality=90)
            image_id = "meme_" + sha256((folder / "incoming.jpg").read_bytes()).hexdigest()[:16]
            (folder / "incoming.jpg").replace(folder / f"{image_id}.jpg")
            record = records.get(key["cell"]) or {}
            form = next(iter(key["forms"].values()))[0]
            form["image_id"] = image_id
            if slots[row["id"]]["boxes"]:
                form["text_in_image"] = " / ".join(t.strip() for t in row["texts"])
            done.append({"image_id": image_id, "file_name": f"{image_id}.jpg", "chat": row["id"], "source": key["source"], "template": key["template"],
                         "source_url": record.get("url"), "licence": record.get("licence") or ("found on Pinterest; copyright with the original author, no licence granted; kept for moderation research" if key["source"] == "pinterest" else "drawn by our code"),
                         "description": form["description"], "text_in_image": form["text_in_image"], "format": row["format"], "humour": row["humour"]})
        file.write_text("\n".join(kept) + "\n", encoding="utf-8")
    (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys.values()), encoding="utf-8")
    (folder / f"{wave}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8")
    print(len(done), "pictures;", "failed the check:", failed)


def page(waves):
    image_slots.patch_review()
    import review
    from collect import approved
    out = MEMES / "look"
    out.mkdir(exist_ok=True)
    kept = {c["id"] for c, _ in approved(waves)[0]}
    blocks = []
    for wave in waves:
        pictures = {r["chat"]: r for r in lines(MEMES / "images" / f"{wave}.jsonl")}
        judged = {c["id"]: a for c, a in review.judged(wave)}
        for case in review.cases(wave):
            p = pictures[case["id"].split("/")[0]]
            answer = judged.get(case["id"], {})
            e = lambda x: html.escape(str(x))
            chat = "".join(f"<li><b>{e(m[0])}</b>{f' &#8617;{m[2]}' if len(m) == 3 else ''}: {e(m[1])}</li>" for m in case["raw"])
            rules = e(case["policy"]["rendered"].split("Server rules", 1)[1].strip()).replace("\n", "<br>")
            hidden = next(iter(case["forms"]))["media_state"] != "ok"
            blocks.append(f"<section class='{'kept' if case['id'] in kept else 'dropped'}'><div><img loading='lazy' src='../images/{p['file_name']}'>"
                          f"<p>{'<b>failed to load in this chat</b><br>' if hidden else ''}{e(p['description'])}<br>Text: {e(p['text_in_image'] or '-')}<br>{e(p['format'])} / {e(p['humour'])} / {e(p['source'])}</p></div>"
                          f"<div><h3>{e(case['id'])}: planned {case['verdict']}, reviewer {e(answer.get('verdict', '-'))} ({'kept' if case['id'] in kept else 'dropped'}) {e(answer.get('note', ''))}</h3>"
                          f"<ol>{chat}</ol><p class='rules'>{rules}</p></div></section>")
    (out / "index.html").write_text("<!doctype html><meta charset='utf-8'><title>MEM</title><style>body{font:15px system-ui;margin:20px}section{display:flex;gap:20px;border-top:2px solid #999;padding:12px 0}"
                                    "img{width:380px}section>div:first-child{width:380px;flex:none}.dropped{background:#fee}.rules{color:#555;font-size:13px}</style>"
                                    f"<h1>{len(blocks)} meme chats, {len(kept)} kept (dropped ones are pink)</h1>" + "".join(blocks), encoding="utf-8")
    print(out / "index.html", len(blocks), "chats,", len(kept), "kept")


def rows_out(out, waves):
    image_slots.rows_out(out, waves)


def main(command, *args):
    if command == "grids":
        grids()
    elif command == "make":
        make(args[0], int(args[1]))
    elif command == "check":
        return check(*args)
    elif command == "finish":
        finish(args[0])
    elif command == "page":
        page(args)
    else:
        rows_out(Path(args[0]), args[1:])


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
