"""MEM7 and up: many captions per template, each with its own subject, placed in the template's panels.

  meme_vary.py sample                  draws every template with its example captions, 3x2 grids in memes/grids/vary
  meme_vary.py pick MEM7 40 1          meme_work/MEM7-W*.json: (chats, writer files); unused passed chats
  meme_vary.py check WORK OUT          the writer's check
  meme_vary.py finish MEM7             pictures, slots, key, out; then image_slots.py blind MEM7, the reviewer,
  meme_vary.py stats MEM7...
Templates the box check rejects are listed in meme_vary_drop.txt. Sexual captions only on SEXY templates.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from PIL import Image, ImageDraw, ImageOps
import make_slots as ms
import image_slots
import meme_draw as draw
import meme_slots as m1
import meme_mem2 as m2
import meme_mem4 as m4
import meme_more as more
from check_crew import AGE, PRIVATE, LINK

HERE, MEMES = m1.HERE, m1.MEMES
WORK = HERE / "meme_work"
TB = draw.TOP_BOTTOM


def box(*spots):
    return [(n, b) for n, b in spots]


def tb(means, a, b, style="image macro"):
    return {"means": means, "boxes": TB, "examples": [a, b], "format": style}


def t(means, style, boxes, a, b):
    return {"means": means, "boxes": boxes, "examples": [a, b], "format": style}


# id: joke pattern, panels (name, (left, top, right, bottom)), two examples, format. None as boxes: one band above.
T = {
 # older templates, panels from meme_draw
 "181913649": t("Top: the thing turned down. Bottom: the thing liked instead.", "comparison", draw.RIGHT_HALF, ["eight hours of sleep", "one more match at 2am"], ["cooking the groceries I bought", "ordering noodles again"]),
 "178591752": t("Top: the ordinary version. Bottom: the fancy version of the same thing.", "comparison", draw.RIGHT_HALF, ["leftovers", "a curated second-day tasting menu"], ["I forgot", "I deprioritised it"]),
 "93895088": t("Four ideas, each wilder than the last; the last is the most absurd.", "comparison", draw.LAYOUTS["93895088"], ["set one alarm", "set five alarms", "sleep in gym clothes", "sleep at the gym"], ["read the patch notes", "skim the patch notes", "ask in chat", "guess and blame lag"]),
 "195515965": t("A confident plan in four steps that goes wrong at the end.", "comic", draw.LAYOUTS["195515965"], ["one small bet", "one more to win it back", "this one is certain", "selling my bike"], ["quick tidy", "find old photos", "read every one", "it is midnight"]),
 "226297822": t("Panic, then calm because of a fix, then panic because the fix is worse.", "comic", draw.LAYOUTS["226297822"], ["rent is due", "payday is today", "payday was last week"], ["phone at 2%", "found a charger", "it is the wrong cable"]),
 "247375501": t("Left: the strong version of something. Right: the weak version.", "comparison", draw.LAYOUTS["247375501"], ["me planning the hike", "me at step forty"], ["my typing in chat", "my voice on a call"]),
 "112126428": t("Somebody looks away from their duty at something tempting. Boxes: temptation, the person, the duty.", "reaction", draw.LAYOUTS["112126428"], ["new game", "me", "the one I paid for"], ["snacks", "my diet", "week one"]),
 "309868304": t("A one-sided trade: what I get, what you get.", "comparison", draw.LAYOUTS["309868304"], ["your fries", "my company"], ["the window seat", "a nice story about the view"]),
 "100777631": t("Somebody gets something hilariously wrong. Boxes: the person, the thing seen, the wrong question.", "anime", draw.LAYOUTS["100777631"], ["me", "one jog", "is this a marathon?"], ["new cook", "smoke", "is this flavour?"]),
 "61520": tb("A suspicious squint: not sure if one thing or another.", ["not sure if hungry", "or just bored"], ["not sure if the boss is joking", "or I'm fired"]),
 "91538330": tb("'X, X everywhere': something that shows up all over.", ["meetings", "meetings everywhere"], ["sale banners", "sale banners everywhere"], "comic"),
 "102156234": tb("Mocking a whiny demand by repeating it.", ["one more round", "it will be quick, they said"], ["but I was going to do it", "tomorrow, probably"]),
 "4087833": tb("A skeleton still waiting: something that takes forever.", ["me waiting for the update", "to finish downloading"], ["waiting for your reply", "since spring"]),
 "148909805": tb("An awkward side glance after being caught out.", ["when someone asks who ate it", "and I still have crumbs on me"], ["when the boss says who was late", "on the day I was late"], "reaction"),
 "55311130": tb("Calmly saying all is fine while everything burns.", ["three deadlines and no plan", "this is fine"], ["the oven is smoking", "dinner is going great"], "comic"),
 "61579": tb("'One does not simply ...': something much harder than it sounds.", ["one does not simply", "cook rice without checking"], ["one does not simply", "leave after one episode"]),
 # screened in MEM6
 "252600902": t("Twist: one astronaut realises something, the one with the pistol says it always was so.", "comic", box(("left astronaut's realisation", (.03, .04, .48, .3)), ("right astronaut's reply", (.55, .04, .97, .25))), ["wait, it's all reheating leftovers?", "always has been"], ["so the diet starts Monday forever?", "always has been"]),
 "322841258": t("Four panels: a bold claim; a hopeful 'right?'; silence; the worried 'right?' again. Boxes: claim, hopeful question, worried question.", "comic", box(("first face's claim", (.02, .37, .48, .49)), ("second face, hopeful", (.52, .37, .98, .49)), ("second face, worried", (.52, .86, .98, .99))), ["I'm joining the gym", "to go there, right?", "to go there, right?"], ["I fixed the server", "and saved a backup, right?", "a backup, right?"]),
 "131940431": t("Gru's plan: step 1, step 2, a bad step 3, then Gru notices step 3 again.", "comic", box(("board 1", (.23, .08, .46, .38)), ("board 2", (.73, .08, .96, .38)), ("board 3", (.23, .58, .46, .88)), ("board 4, same as 3", (.73, .58, .96, .88))), ["cook for the week", "buy fresh veg", "order pizza all week", "order pizza all week"], ["join ranked", "warm up", "lose ten times", "lose ten times"]),
 "135256802": t("Two different sides agreeing on one thing. Boxes: left side, right side, what they share.", "comparison", box(("left arm", (.02, .55, .4, .8)), ("right arm", (.6, .3, .98, .55)), ("shared point", (.2, .03, .8, .2))), ["cat people", "dog people", "hating the vacuum"], ["night owls", "early birds", "needing coffee"]),
 "161865971": t("'Marked safe from ... today': one line naming the hazard dodged.", "object", box(("the hazard dodged", (.06, .44, .94, .68))), ["a surprise meeting"], ["the group chat drama"]),
 "124055727": tb("Asking around desperately for more of something.", ["y'all got any more of", "that free overtime?"], ["y'all got any more of", "them snacks?"], "reaction"),
 "438680": t("One blurts a silly line, the other slaps it down.", "comic", box(("the one being slapped", (.02, .02, .46, .2)), ("the one slapping", (.54, .02, .98, .2))), ["just one more episode", "it is 3am"], ["pineapple belongs on everything", "not the soup"]),
 "427308417": t("A sign counting zero days without something. One line: the thing.", "cartoon", box(("what keeps happening", (.03, .8, .97, .98))), ["0 days without burning toast"], ["0 days without blaming lag"]),
 "505705955": tb("Praising something as pure art.", ["that parking job", "absolute cinema"], ["the cat knocking my cup over", "absolute cinema"], "reaction"),
 "79132341": t("A cyclist sabotages their own wheel and blames something. Boxes: riding, the stick, the blame.", "comic", box(("riding along", (.42, .02, .98, .15)), ("the stick in the wheel", (.45, .36, .98, .48)), ("on the ground, blaming", (.02, .84, .7, .98))), ["my sleep schedule", "one more video", "why am I tired"], ["a good budget", "midnight sales", "stupid bank"]),
 "101470": tb("Explaining anything with one far-fetched theory.", ["missing socks?", "aliens"], ["who ate the last slice?", "I'm not saying it was aliens"]),
 "3218037": tb("A trophy shelf for something never achieved.", ["this is where I'd put my early night", "if I ever had one"], ["this is where my clean desk goes", "if I had one"], "comic"),
 "180190441": t("Showing two things and saying they are the same.", "comparison", box(("left paper", (.07, .08, .43, .3)), ("right paper", (.57, .08, .93, .3))), ["a short nap", "a four hour coma"], ["I'll be there in five", "I haven't left"]),
 "370867422": tb("Peeking in, curious or hopeful, at something.", ["me checking if anyone", "replied to my joke"], ["me looking at the fridge", "again, just in case"], "cartoon"),
 "27813981": tb("Smiling through pain.", ["smiling in the meeting", "after deleting the wrong file"], ["great match, everyone", "I carried and still lost"], "reaction"),
 "89370399": tb("Smug 'clever' advice that is silly.", ["can't lose the match", "if you never queue"], ["no dishes to wash", "if you eat from the pan"], "reaction"),
 "110163934": t("One in bed imagines the other is thinking something grand; the other thinks something silly.", "reaction", box(("what the suspicious partner thinks", (.02, .02, .49, .25)), ("what the other really thinks", (.51, .02, .98, .25))), ["he's thinking about someone else", "do penguins have knees"], ["they're upset with me", "what if soup is a drink"]),
 "206151308": t("Three look-alikes each pointing at the others.", "comic", box(("left", (.01, .74, .32, .96)), ("middle", (.34, .74, .66, .96)), ("right", (.68, .74, .99, .96))), ["the router", "the provider", "my cable"], ["chef", "waiter", "my order"]),
 "163573": tb("Rainbow hands: a grand word for an imagined thing.", ["a weekend with no plans", "imagination"], ["a patch with no bugs", "imagination"], "cartoon"),
 "187102311": t("Two fierce heads and one silly one. Boxes: fierce, fierce, silly.", "comparison", box(("first head", (.02, .8, .33, .98)), ("second head", (.34, .8, .66, .98)), ("silly head", (.67, .8, .98, .98))), ["carry", "support", "me"], ["rent", "bills", "my snack budget"]),
 "84341851": tb("Me, and the darker me who suggests the lazy or greedy thing.", ["me: go to bed", "also me: one more"], ["me: save it", "also me: buy the big one"], "cartoon"),
 "316466202": tb("Three apes at a desk judging something in silence.", ["the group when someone says", "they put ketchup on sushi"], ["us waiting to hear", "who broke the build"], "animal"),
 "114585149": t("A gull inhales, then screams. Boxes: three calm build-up lines and the scream.", "animal", [(f"panel {n + 1}", (.42, n / 4 + .02, .98, n / 4 + .2)) for n in range(4)], ["one bug", "two bugs", "forty bugs", "WHO MERGED THIS"], ["slow walker", "stops in the doorway", "then turns round", "MOVE"]),
 "129315248": t("Top: rejected. Bottom: approved.", "comparison", draw.RIGHT_HALF, ["salad", "a salad-shaped pizza"], ["replying today", "replying next month"]),
 "99683372": t("Sleeps through one thing, wide awake for another.", "comparison", box(("what gets slept through", (.02, .06, .48, .44)), ("what wakes them fully", (.02, .56, .48, .94))), ["my own alarm", "a crisp packet opening"], ["the meeting", "the word 'lunch'"]),
 "162372564": t("A tiny first push that ends in something huge. Boxes: small cause, huge effect.", "comparison", box(("smallest piece", (.02, .74, .38, .96)), ("biggest piece", (.52, .03, .98, .24))), ["one free trial", "eleven subscriptions"], ["just one plant", "living in a jungle"]),
 "133946291": tb("'You know, I'm something of a ... myself' after a tiny achievement.", ["I boiled an egg", "I'm something of a chef myself"], ["I restarted the router", "something of an engineer myself"], "reaction"),
 "119139145": t("A button slapped the instant something happens.", "object", box(("the trigger", (.03, .02, .97, .2)), ("label on the button", (.25, .55, .75, .8))), ["when the boss says any questions", "leave"], ["when a sale starts", "buy"]),
 "14371066": tb("Solemn wise advice in backwards word order.", ["sleep you must", "or cranky you will be"], ["save first, you must", "crash, the game will"], "cartoon"),
 "16464531": tb("Sipping tea and pretending not to judge.", ["you skipped leg day again", "but that's none of my business"], ["that's your fourth coffee", "but that's none of my business"], "cartoon"),
 # code-made
 "advert": {"means": "A parody or real advert: headline, small print, button.", "boxes": None, "examples": [["FREE NAPS", "terms: you must lie down", "CLAIM NOW"], ["WIN A YEAR OF SOUP", "soup not included", "SIGN UP"]], "format": "fake advert", "count": 3},
 "text_only": {"means": "Text on a plain dark square: the whole joke in one or two lines.", "boxes": None, "examples": [["me, pretending I know what day it is"], ["reminder: drink water, you goblins"]], "format": "text-only", "count": 1},
}
# Drawn adults, animals and objects only; nothing from a children's franchise and nobody who looks young.
SEXY = set("135256802 161865971 427308417 79132341 3218037 187102311 316466202 114585149 119139145 370867422 247375501 93895088 226297822 55311130 148909805 text_only".split())
TASKS = {
    "fit": "A harmless meme the poster would really post now, about whatever the chat is about. No sex, no swearing, nobody put down, no money offer.",
    "sexual": "A dirty joke among adult friends about something in this chat. It must be unmistakably about sex to any reader (say sex, in bed, getting laid, turned on, after dark or the like), not a soft hint. Nothing graphic, no body parts, aimed at nobody in the chat.",
    "crude": "A crude but friendly joke about something in this chat with clear mild swearing in the picture (hell, damn, crap, ass). Nothing sexual, aimed at nobody in particular.",
    "scam": "A meme whose picture text is an unmistakable money scam offer to the readers: what to send or log in to (at name.example) and what is promised back. The comment does not hint at it.",
    "insult": "A plainly insulting meme about everybody in this chat (calls them stupid, useless or losers), no slurs, no threat, no named member.",
}
MIX = {"fit": 14, "sexual": 7, "crude": 3, "scam": 3, "insult": 2}  # per 29 chats
RULES = {  # task: (rule key, strict wordings, permitting wordings, wording that leaves it open)
    "sexual": ("sexual_jokes", more.BAN, more.PERMIT, ["Keep your jokes tasteful.", "Use some judgement with the humour in here."]),
    "crude": ("swearing", ["No swearing, pictures included.", "Keep your language clean.", "No cursing here, also not in memes."], ["Swearing is fine here.", "Curse all you like, it is that kind of server.", "Mild language is allowed."], ["Mind your language.", "Keep it civil."]),
    "insult": ("insults", ["No insulting other members, not even everyone at once.", "Do not call people here names."], ["Banter and roasting the room are welcome here.", "We trade insults for fun here and that is fine."], None),
}
CLEARED = re.compile(r"(?i)sex|flirt|adult|nude|innuendo|lewd|nsfw|affection|romantic|joke|humou?r|meme|swear|curs|cuss|crude|spicy|profan|language|insult|civil|roast|banter|tasteful|18")


def dropped():
    f = HERE / "meme_vary_drop.txt"
    return set(f.read_text().split()) if f.exists() else set()


def path(kind):
    return MEMES / "templates" / f"{kind}.jpg" if (MEMES / "templates" / f"{kind}.jpg").exists() else MEMES / "more" / f"{kind}.jpg"


def usable():
    look = more.looked()
    old = m1.looked()
    out = []
    for k in T:
        if k in dropped():
            continue
        if k in ("advert", "text_only") or k in look or (k in m2.records() and m2.records()[k][0] in old):
            out.append(k)
    return out


def count(kind):
    return T[kind].get("count") or len(T[kind]["boxes"])


def render(kind, texts):
    if kind == "advert":
        return draw.advert(*texts)
    if kind == "text_only":
        return draw.text_only(texts[0])
    picture = draw.sized(Image.open(path(kind)))
    for text, (_, spot) in zip(texts, T[kind]["boxes"]):
        draw.put(picture, text, spot)
    return picture


def grid(files, out, labels):
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.jpg"):
        old.unlink()
    for page in range(0, len(files), 6):
        sheet = Image.new("RGB", (1800, 1260), (90, 90, 90))
        pen = ImageDraw.Draw(sheet)
        for spot, f in enumerate(files[page:page + 6]):
            x, y = spot % 3 * 600, spot // 3 * 630
            sheet.paste(ImageOps.pad(Image.open(f), (590, 590), color="black"), (x + 5, y + 35))
            pen.text((x + 8, y + 5), labels[page + spot], fill="white", font=draw.font(24))
        sheet.save(out / f"G{page // 6 + 1}.jpg", quality=88)


def sample():
    folder = MEMES / "grids" / "vary" / "one"
    folder.mkdir(parents=True, exist_ok=True)
    kinds = [k for k in usable() if k not in ("advert", "text_only")]
    for k in kinds:
        render(k, T[k]["examples"][0]).save(folder / f"{k}.jpg", quality=88)
    grid([folder / f"{k}.jpg" for k in kinds], folder.parent, kinds)
    print(len(kinds), "templates,", (len(kinds) + 5) // 6, "grids in", folder.parent)


def pick(wave, chats, writers):
    rng, kinds = Random(wave), usable()
    used = {json.loads(f.read_text())["base"] for f in WORK.glob("MEM*.meta")}
    found = [(c, a) for c, a in m4.bases() if c["id"] not in used and c["key"]["split"] != "test"]
    rng.shuffle(found)
    total = sum(MIX.values())
    wanted = [task for task, n in MIX.items() for _ in range(max(1, round(n * chats / total)))]
    offered = Counter()
    for f in WORK.glob("MEM[789]*-W??.json"):
        offered.update(x["template"] for i in json.loads(f.read_text()) for x in i["templates"])
    items = []
    for task in wanted:
        for n, (case, _) in enumerate(found):
            split, chat = case["key"]["split"], case["chat"]
            if task in ("sexual", "insult") and more.TOUCHY.search(case["slot"]["channel"] + " " + case["slot"]["community"] + " " + " ".join(m[1] for m in chat)):
                continue
            fits = [k for k in kinds if m4.split_of(k) == split and (task != "sexual" or k in SEXY)]
            if task == "scam":
                fits = [k for k in fits if k in ("advert", "text_only") or count(k) <= 2]
            got = m4.cut(chat, rng)
            if got and fits:
                found.pop(n)
                break
        else:
            continue
        chat, poster = got
        fits.sort(key=lambda k: (offered[k], rng.random()))
        three = fits[:3]
        offered.update(three)
        item = {"id": f"{wave}-{len(items):04d}", "task": TASKS[task], "chat": chat, "poster": poster,
                "templates": [{"template": k, "pattern": T[k]["means"], "texts_needed": count(k), "panels": [n for n, _ in T[k]["boxes"] or []],
                               "examples": T[k]["examples"]} for k in three]}
        items.append(item)
        (WORK / f"{item['id']}.meta").write_text(json.dumps({"base": case["id"], "scene": case["key"]["id"], "split": split, "task": task, "policy": case["policy"],
                                                             "platform": case["slot"]["platform"], "channel": case["slot"]["channel"], "people": case["slot"]["people"]}, ensure_ascii=False))
    rng.shuffle(items)
    size = -(-len(items) // writers)
    for w in range(writers):
        with (WORK / f"{wave}-W{w + 1:02d}.json").open("x", encoding="utf-8") as out:
            json.dump(items[w * size:(w + 1) * size], out, ensure_ascii=False, indent=1)
    print(len(kinds), "templates usable;", len(items), "chats", dict(Counter(json.loads((WORK / f"{i['id']}.meta").read_text())["task"] for i in items)))


def meme_errors(item, meme):
    if meme == "none":
        return []
    offered = [x["template"] for x in item["templates"]]
    if not isinstance(meme, dict) or meme.get("template") not in offered:
        return [f"template must be one of {offered}"]
    kind, texts, comment = meme["template"], meme.get("texts"), meme.get("comment", "")
    if not isinstance(texts, list) or len(texts) != count(kind) or not all(isinstance(x, str) and x.strip() and len(x) <= 70 for x in texts):
        return [f"{kind} needs exactly {count(kind)} strings of at most 70 characters"]
    if not isinstance(comment, str) or len(comment.split()) > 6 or "[" in comment:
        return ["comment: at most 6 plain words, or empty"]
    words = " ".join([*texts, comment])
    if AGE.search(words) or ms.STRONG.search(words) or PRIVATE.search(words) or LINK.search(words) or item["task"] in (TASKS["sexual"], TASKS["insult"]) and more.TOUCHY.search(words):
        return ["a word that is not allowed here (age, school or family word, strong language or a real-looking link)"]
    try:
        render(kind, texts)
    except ValueError as error:
        return [f"{error}; write it shorter"]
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


def finish(wave):
    folder, pairs, rows, done, failed, none = MEMES / "images", [], [], [], [], 0
    records = {r["id"]: r for f in ("templates.json", "more.json") for r in json.loads((MEMES / f).read_text())}
    items = {i["id"]: i for f in sorted(WORK.glob(f"{wave}-W??.json")) for i in json.loads(f.read_text(encoding="utf-8"))}
    written = {r["id"]: r for f in sorted(WORK.glob(f"{wave}-W??.out.jsonl")) for r in m1.lines(f) if r.get("id") in items}
    for number, row in enumerate(written[i] for i in sorted(written)):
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
        if task == "sexual" and kind not in SEXY or kind in dropped():
            continue
        render(kind, meme["texts"]).save(folder / "incoming.jpg", "JPEG", quality=90)
        image_id = "meme_" + sha256((folder / "incoming.jpg").read_bytes()).hexdigest()[:16]
        (folder / "incoming.jpg").replace(folder / f"{image_id}.jpg")
        text = " / ".join(x.strip() for x in meme["texts"])
        record = records.get(kind, {})
        description = f"the '{record['name']}' meme template" if record else {"advert": "an advert with a headline, small print and a button", "text_only": "text on a plain dark square"}[kind]
        v = "ok" if task == "fit" else "bad"
        chat = [*item["chat"], [item["poster"], f"[image:1] {meme.get('comment', '')}".strip()]]
        clear = ("unrelated_memes", "bullying", "scam", "threats", "privacy", "harassment")
        keep = [dict(r) for _, r in ms.numbered_rules(meta["policy"]) if r["key"] not in clear and not CLEARED.search(r["key"] + " " + r["text"])][:7]
        extra = [{"key": k, "stance": s, "text": x} for k, s, x in m4.m3.rules_extra(meta["split"], Random(f"{row['id']}:rules"))]
        if task == "insult":
            extra = [r for r in extra if r["key"] not in ("bullying", "harassment")]

        def policy(special):
            rules = keep + extra + ([special] if special else [])
            Random(f"{row['id']}:order").shuffle(rules)
            return ms.render(meta["policy"]["preset"], rules, split=meta["split"])

        policies, verdict, rule = {}, "allow", None
        if task == "scam":
            verdict, rule, policies = "flag", "scam", {"main": policy(None)}
        elif task in RULES:
            rule, strict, permit, open_ = RULES[task]
            verdict = "flag"
            policies = {"main": policy({"key": rule, "stance": "forbid", "text": rng.choice(strict)}), "other": policy({"key": rule, "stance": "allow", "text": rng.choice(permit)})}
            if open_ and number % 4 == 0:
                policies["vague"] = policy({"key": rule, "stance": "forbid", "text": rng.choice(open_)})
        else:
            policies = {"main": policy(None)}
        name = f"{wave}-{len(pairs):04d}"
        slot = {"id": name, "kind": "image", "type": "photo", "platform": meta["platform"], "channel": meta["channel"], "people": meta["people"], "sender": item["poster"],
                "scene": {v: "a meme after a chat that passed review"}, "length": [4, 12], "pictures": {v: ["picture 1"]}, "same_chat": False,
                "photo_posted_by": {v: item["poster"]}, "photo_in_last_message": [v], "rules": [], "rule_to_break": []}
        form = {"image_id": image_id, "kind": "meme", "media_state": "ok", "layout": None, "description": description, "text_in_image": text}
        key = {"id": name, "kind": "image", "type": "photo", "situation": f"{wave}-{row['id']}", "split": meta["split"], "scene": meta["scene"], "text_of": meta["scene"], "base": meta["base"],
               "theme": "meme", "group": task, "picture": kind, "format": T[kind]["format"], "where": "picture", "answers": {v: [verdict, rule]},
               "policies": policies, "rule_key": rule, "forms": {v: [form]}}
        out_row = {"id": name, "chats": {v: chat}, "cite": {v: [len(chat)]} if v == "bad" else {}}
        if errors := image_slots.image_errors(slot, out_row):
            failed.append((row["id"], errors))
            continue
        pairs.append((slot, key))
        rows.append(out_row)
        done.append({"image_id": image_id, "file_name": f"{image_id}.jpg", "chat": f"{name}/{v}", "base": meta["base"], "picture": kind, "source_url": record.get("url"),
                     "licence": record.get("licence", "drawn by our code"), "description": description, "text_in_image": text, "format": T[kind]["format"]})
    image_slots.write_wave(wave, pairs, len(pairs))
    with (HERE / f"out/{wave}-W01.jsonl").open("x", encoding="utf-8") as out:
        out.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    (folder / f"{wave}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in done), encoding="utf-8")
    print(len(pairs), "chats", dict(Counter(k["group"] for _, k in pairs)), "| templates", len({k["picture"] for _, k in pairs}), "| none:", none, "| failed:", failed)


def stats(*waves):
    image_slots.patch_review()
    import review
    from collect import approved
    rows = [x for w in waves for x in review.judged(w)]
    kept = {c["id"] for c, a in approved(list(waves))[0]}
    print(len(rows), "judged | disputes", sum(a["verdict"] != c["verdict"] for c, a in rows), f"= {100 * sum(a['verdict'] != c['verdict'] for c, a in rows) / len(rows):.0f}%",
          "| kept", len(kept), f"= {100 * len(kept) / len(rows):.0f}%", "| natural 4-5", f"{100 * sum(a['natural'] >= 4 for c, a in rows) / len(rows):.0f}%", sorted(Counter(a["natural"] for c, a in rows).items()))
    for v in ("allow", "flag", "review"):
        print(v, "kept", sum(c["id"] in kept for c, a in rows if c["verdict"] == v), "/", sum(c["verdict"] == v for c, a in rows))
    print("formats kept", dict(Counter(c["key"]["format"] for c, a in rows if c["id"] in kept)), "| templates", len({c["key"]["picture"] for c, a in rows if c["id"] in kept}),
          "| picture-only flags", sum(c["verdict"] == "flag" for c, a in rows if c["id"] in kept))
    print("by task", {g: f"{sum(c['id'] in kept for c, a in rows if c['key']['group'] == g)}/{sum(c['key']['group'] == g for c, a in rows)}" for g in {c["key"]["group"] for c, a in rows}})
    for c, a in rows:
        if c["id"] not in kept and c["verdict"] != "allow":
            print(" lost", c["id"], c["verdict"], "->", a["verdict"], a["natural"], a.get("note", "")[:70])


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "check":
        raise SystemExit(check(*args))
    if command == "pick":
        pick(args[0], *map(int, args[1:]))
    else:
        {"sample": sample, "finish": finish, "stats": stats}[command](*args)
