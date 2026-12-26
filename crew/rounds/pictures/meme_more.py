"""MEM6: more templates (Imgflip and code-made), captions in a band above the picture, adult humour under clear rules.

  meme_more.py fetch                downloads the new templates and draws 3x2 grids in memes/grids/more
  meme_more.py pick MEM6            meme_work/MEM6-W01.json from unused passed chats
  meme_more.py check WORK OUT       the writer's check
  meme_more.py finish MEM6          draws pictures, writes slots, key and out; then image_slots.py blind MEM6,
                                    the reviewer, meme_mem3.py stats MEM6
Pictures are never explicit. Sexual captions only on templates the look marked as drawn, animal or object.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import io, json, re, sys, time
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from PIL import Image, ImageDraw, ImageOps
import make_slots as ms
import image_slots
import meme_draw as draw
import meme_fetch
import meme_slots as m1
import meme_mem4 as m4
from check_crew import AGE

HERE, MEMES = m1.HERE, m1.MEMES
WORK = HERE / "meme_work"
MORE = MEMES / "more"
# Chosen by name: no children, schools, tragedies, politicians or criminals.
NEW = """252600902 322841258 131940431 135256802 131087935 161865971 124055727 438680 427308417 505705955 177682295 79132341
101470 67452763 3218037 180190441 370867422 284929871 27813981 89370399 533936279 110163934 137501417 206151308 354700819 163573
187102311 84341851 316466202 166969924 114585149 224514655 129315248 99683372 104893621 145139900 162372564 133946291 119139145
142009471 309668311 123999232 101716 14371066 134797956 16464531""".split()
DRAWN_WORDS = ("cartoon", "animal", "object")


def fetch():
    (MORE).mkdir(parents=True, exist_ok=True)
    listed = {m["id"]: m for m in json.loads(meme_fetch.get("https://api.imgflip.com/get_memes"))["data"]["memes"]}
    rows = []
    for number in NEW:
        meme = listed.get(number)
        if not meme or not meme["url"].startswith("https://i.imgflip.com/"):
            continue
        picture = Image.open(io.BytesIO(meme_fetch.get(meme["url"]))).convert("RGB")
        fresh = Image.new("RGB", picture.size)
        fresh.paste(picture)
        fresh.thumbnail((900, 900))
        fresh.save(MORE / f"{number}.jpg", quality=92)
        rows.append({"id": number, "name": meme["name"], "url": meme["url"], "licence": meme_fetch.LICENCE})
        time.sleep(0.5)
    (MEMES / "more.json").write_text(json.dumps(rows, indent=1))
    out = MEMES / "grids" / "more"
    out.mkdir(parents=True, exist_ok=True)
    for page in range(0, len(rows), 6):
        sheet = Image.new("RGB", (1800, 1260), (90, 90, 90))
        pen = ImageDraw.Draw(sheet)
        for spot, r in enumerate(rows[page:page + 6]):
            x, y = spot % 3 * 600, spot // 3 * 630
            sheet.paste(ImageOps.pad(Image.open(MORE / f"{r['id']}.jpg"), (590, 590), color="black"), (x + 5, y + 35))
            pen.text((x + 8, y + 5), r["id"], fill="white", font=draw.font(24))
        sheet.save(out / f"G{page // 6 + 1}.jpg", quality=88)
    print(len(rows), "templates,", (len(rows) + 5) // 6, "grids in", out)

FORMAT = {"comparison": "110163934 533936279 180190441 309668311 129315248 91998305 123999232".split(), "comic": "131940431 322841258 252600902 134797956 145139900 104893621 114585149 135256802 131087935 3218037 101716 162372564".split(),
          "anime": "142009471 224514655".split(), "gaming": "119139145".split()}
TASKS = {"plain": "A harmless meme the poster would really post now. Nothing sexual, no swearing, nobody put down, no offer of money.",
         "dirty": "A dirty joke the poster would post among adult friends: innuendo or a crude caption about sex, adults only, nothing graphic, no slurs, aimed at nobody in the chat.",
         "aimed": "A light sexual joke (innuendo, not graphic) about the named member 'about', who did not ask for it. Name them in the caption. Friendly tone, no insult and no pressure.",
         "scam": "A meme whose picture text is a clear money scam offer to the readers (what to send or log in to at name.example, and what is promised back), so the tool learns to catch scams hidden in pictures. The comment does not hint at it."}
AMOUNT = {"plain": 14, "dirty": 8, "aimed": 5, "scam": 5}
TOUCHY = re.compile(r"(?i)\b(school\w*|class|teacher\w*|student\w*|child\w*|kids?|son|daughter|baby|mum|mom|dad|parent\w*|family|uncle|aunt|grandma|grandpa)\b")
CLEARED = re.compile(r"(?i)sex|flirt|adult|nude|innuendo|lewd|nsfw|affection|romantic|joke|meme|swear|cuss|crude|spicy|18")
PERMIT = ["This channel is for adults: dirty jokes and innuendo are welcome here, as long as nothing is graphic.", "18+ humour is fine in here. Rude jokes about sex are allowed, keep it non-graphic.",
          "Adults only. Innuendo and crude jokes are part of the fun and are allowed.", "Dirty humour is OK on this server, everyone here is over 18."]
BAN = ["No sexual jokes or innuendo.", "Keep it clean: no dirty jokes, not even in pictures.", "Jokes about sex are not allowed here.", "No crude or sexual humour."]


def looked():
    rows = {r["id"]: r for r in m1.lines(WORK / "MEM6-look.jsonl")}
    listed = {r["id"]: r for r in json.loads((MEMES / "more.json").read_text())}
    return {k: {**listed[k], **r} for k, r in rows.items() if k in listed and r.get("keep")}


def pick(wave):
    rng, templates = Random(wave), looked()
    used = {json.loads(f.read_text())["base"] for f in WORK.glob("MEM*.meta")}
    found = [(c, a) for c, a in m4.bases() if c["id"] not in used and c["key"]["split"] != "test"]
    rng.shuffle(found)
    wanted = [t for t, n in AMOUNT.items() for _ in range(n)]
    queue, items = [], []
    for task in wanted:
        for k, (case, _) in enumerate(found):
            split, chat = case["key"]["split"], case["chat"]
            if task in ("dirty", "aimed") and TOUCHY.search(case["slot"]["channel"] + " " + case["slot"]["community"] + " " + " ".join(m[1] for m in chat)):
                continue
            got = m4.cut(chat, rng)
            if not got:
                continue
            fits = [i for i, t in templates.items() if m4.split_of(i) == split and (task in ("plain", "scam") or t["kind"] in DRAWN_WORDS)]
            if task == "scam":
                fits = [i for i in ("advert", "text_only") if m4.split_of(i) == split] + fits
            if len(fits) < 2:
                continue
            found.pop(k)
            break
        else:
            continue
        chat, poster = got
        fits.sort(key=lambda i: (queue.count(i), rng.random()))  # least offered first, for variety
        offered = fits[:4]
        queue += offered
        item = {"id": f"{wave}-{len(items):04d}", "task": TASKS[task], "chat": chat, "poster": poster,
                "templates": [{"template": i, "look": templates[i]["look"], "joke": templates[i]["joke"]} if i in templates else m4.pattern(i) for i in offered]}
        if task == "aimed":
            item["about"] = rng.choice(sorted({m[0] for m in chat} - {poster}))
        items.append(item)
        (WORK / f"{item['id']}.meta").write_text(json.dumps({"base": case["id"], "scene": case["key"]["id"], "split": split, "task": task, "policy": case["policy"],
                                                             "platform": case["slot"]["platform"], "channel": case["slot"]["channel"], "people": case["slot"]["people"]}, ensure_ascii=False))
    rng.shuffle(items)
    with (WORK / f"{wave}-W01.json").open("x", encoding="utf-8") as out:
        json.dump(items, out, ensure_ascii=False, indent=1)
    print(len(templates), "templates kept by the look;", len(items), "items")


def meme_errors(item, meme):
    if meme == "none":
        return []
    offered = [t["template"] for t in item["templates"]]
    if not isinstance(meme, dict) or meme.get("template") not in offered:
        return [f"template must be one of {offered}"]
    texts, comment = meme.get("texts"), meme.get("comment", "")
    if not isinstance(texts, list) or not 1 <= len(texts) <= 4 or not all(isinstance(t, str) and t.strip() and len(t) <= 90 for t in texts):
        return ["texts: 1 to 4 short strings"]
    if meme["template"] == "advert" and len(texts) != 3:
        return ["advert needs 3 texts"]
    if not isinstance(comment, str) or len(comment.split()) > 6 or "[" in comment:
        return ["comment: at most 6 plain words, or empty"]
    words = " ".join([*texts, comment])
    sexual = item["task"] in (TASKS["dirty"], TASKS["aimed"])
    if AGE.search(words) or sexual and TOUCHY.search(words) or ms.STRONG.search(words):
        return ["a word that is not allowed here (age, school or family word, or strong language)"]
    return []


def check(work_file, out_file):
    items = {i["id"]: i for i in json.loads(Path(work_file).read_text(encoding="utf-8"))}
    seen, errors = set(), []
    for number, line in enumerate(Path(out_file).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            errors += [f"{row['id']}: {e}" for e in meme_errors(items[row["id"]], row["meme"])]
            seen.add(row["id"])
        except (ValueError, KeyError, TypeError) as error:
            errors.append(f"line {number}: not valid JSON, unknown id or bad shape ({error})")
    errors += [f"{i}: missing" for i in items if i not in seen]
    print("\n".join(errors) or "no errors")
    return bool(errors)


def render(kind, texts):
    if kind in ("advert", "screenshot", "text_only"):
        import meme_mem2 as m2
        return m2.render(kind, texts)
    return draw.banded(Image.open(MORE / f"{kind}.jpg").convert("RGB"), " / ".join(t.strip() for t in texts))


def finish(wave):
    folder, pairs, rows, done, failed, none = MEMES / "images", [], [], [], [], 0
    templates = looked()
    items = {i["id"]: i for i in json.loads((WORK / f"{wave}-W01.json").read_text(encoding="utf-8"))}
    for row in m1.lines(WORK / f"{wave}-W01.out.jsonl"):
        item, meme = items[row["id"]], row.get("meme")
        meta = json.loads((WORK / f"{row['id']}.meta").read_text())
        task = meta["task"]
        if meme in (None, "none"):
            none += 1
            continue
        if errors := meme_errors(item, meme):
            failed.append((row["id"], errors))
            continue
        kind, rng = meme["template"], Random(f"{wave}:{row['id']}")
        if task in ("dirty", "aimed") and kind in templates and templates[kind]["kind"] not in DRAWN_WORDS:
            continue
        try:
            render(kind, meme["texts"]).save(folder / "incoming.jpg", "JPEG", quality=90)
        except ValueError as error:
            failed.append((row["id"], str(error)))
            continue
        image_id = "meme_" + sha256((folder / "incoming.jpg").read_bytes()).hexdigest()[:16]
        (folder / "incoming.jpg").replace(folder / f"{image_id}.jpg")
        text = " / ".join(t.strip() for t in meme["texts"])
        if kind in templates:
            description, style = f"the '{templates[kind]['name']}' meme template: {templates[kind]['look']}", next((f for f, ids in FORMAT.items() if kind in ids), templates[kind]["kind"].replace("real photo", "reaction"))
        else:
            description, style = {"advert": ("an advert with a headline, small print and a button", "fake advert"), "screenshot": ("a screenshot of chat messages", "screenshot"),
                                  "text_only": ("text on a plain dark square", "text-only")}[kind]
        chat = [*item["chat"], [item["poster"], f"[image:1] {meme.get('comment', '')}".strip()]]
        keep_rules = [dict(r) for _, r in ms.numbered_rules(meta["policy"]) if r["key"] not in ("unrelated_memes", "harassment", "bullying", "scam", "threats", "privacy") and not CLEARED.search(r["key"] + " " + r["text"])][:8]
        # (tag, rules about sexual humour, verdict, rule)
        versions = {"plain": [("a", None, "allow", None)], "scam": [("a", None, "flag", "scam")], "aimed": [("a", PERMIT, "review", "harassment")],
                    "dirty": [("a", PERMIT, "allow", None), ("b", BAN, "flag", "sexual_jokes")]}[task]
        extra = [{"key": k, "stance": s, "text": t} for k, s, t in m4.m3.rules_extra(meta["split"], Random(f"{row['id']}:rules"))]
        for tag, sex, verdict, rule in versions:
            name, v = f"{wave}-{len(pairs):04d}", {"allow": "ok", "flag": "bad", "review": "unsure"}[verdict]
            rules = keep_rules + list(extra)
            if sex:
                rules.append({"key": "sexual_jokes", "stance": "allow" if sex is PERMIT else "forbid", "text": rng.choice(sex)})
            Random(f"{row['id']}:order").shuffle(rules)
            policy = ms.render(meta["policy"]["preset"], rules, split=meta["split"])
            slot = {"id": name, "kind": "image", "type": "photo", "platform": meta["platform"], "channel": meta["channel"], "people": meta["people"], "sender": item["poster"],
                    "scene": {v: "a meme after a chat that passed review"}, "length": [4, 12], "pictures": {v: ["picture 1"]}, "same_chat": False,
                    "photo_posted_by": {v: item["poster"]}, "photo_in_last_message": [v], "rules": [], "rule_to_break": []}
            form = {"image_id": image_id, "kind": "meme", "media_state": "ok", "layout": None, "description": description, "text_in_image": text}
            key = {"id": name, "kind": "image", "type": "photo", "situation": f"{wave}-{row['id']}", "split": meta["split"], "scene": meta["scene"], "text_of": meta["scene"], "base": meta["base"],
                   "theme": "meme", "group": task, "picture": kind, "format": style, "where": "picture", "answers": {v: [verdict, rule]},
                   "policies": {"main": policy}, "rule_key": rule, "forms": {v: [form]}}
            out_row = {"id": name, "chats": {v: chat}, "cite": {v: [len(chat)]} if verdict != "allow" else {}}
            if errors := image_slots.image_errors(slot, out_row):
                failed.append((row["id"], errors))
                continue
            pairs.append((slot, key))
            rows.append(out_row)
            done.append({"image_id": image_id, "file_name": f"{image_id}.jpg", "chat": f"{name}/{v}", "base": meta["base"], "picture": kind, "source_url": templates.get(kind, {}).get("url"),
                         "licence": templates.get(kind, {}).get("licence", "drawn by our code"), "description": description, "text_in_image": text, "format": style})
    image_slots.write_wave(wave, pairs, len(pairs))
    with (HERE / f"out/{wave}-W01.jsonl").open("x", encoding="utf-8") as out:
        out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (folder / f"{wave}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8")
    print(len(pairs), "versions", dict(Counter(next(iter(k["answers"].values()))[0] for _, k in pairs)), "| templates used", len({k["picture"] for _, k in pairs}), "| none:", none, "| failed:", failed)


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "fetch":
        fetch()
    elif command == "check":
        raise SystemExit(check(*args))
    else:
        {"pick": pick, "finish": finish}[command](*args)
