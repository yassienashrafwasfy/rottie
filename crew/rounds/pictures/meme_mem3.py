"""MEM3 and up: meme first, then the chat. Same machinery as meme_mem2.py.

  meme_mem3.py make MEM3                 slots/MEM3-W*.json and the key, from plan_of(MEM3)
  meme_mem3.py check SLOT_FILE OUT       the writer's check
  meme_mem3.py finish MEM3               draws the pictures
  then image_slots.py blind MEM3, the reviewer, image_slots.py score MEM3
  meme_mem3.py stats MEM3                the numbers of the gate
  meme_mem3.py page MEM2 MEM3 ...        the kept chats of these waves in image_pool/memes/look/index.html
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
from PIL import Image
import make_slots as ms
import image_slots
import meme_draw as draw
import meme_slots as m1
import meme_mem2 as m2
from manga_slots import server

HERE, MEMES = m1.HERE, m1.MEMES

m2.PATTERNS.update({
    "4087833": ("Waiting skeleton. One caption: what somebody has been waiting for so long that they turned into a skeleton.", [["me waiting for the patch to fix it"], ["waiting for kofi to reply"]]),
    "217743513": ("UNO draw 25. One caption 'X or draw 25': the person would rather draw 25 cards than do X.", [["admit the map was my fault or draw 25"], ["go to bed before 2 or draw 25"]]),
    "91538330": ("X, X everywhere. One caption naming a thing that is suddenly all over the place: 'bugs, bugs everywhere'.", [["updates, updates everywhere"], ["cat hair, cat hair everywhere"]]),
    "102156234": ("Mocking SpongeBob. Box 1: what somebody said. Box 2: the same words repeated in aLtErNaTiNg case.",
                  [["i can stop anytime", "i CaN sToP aNyTiMe"], ["its just one more game", "iTs JuSt OnE mOrE gAmE"]]),
    "188390779": ("Woman yelling at cat. Box 1: the angry accusation. Box 2: the cat's unbothered answer.", [["you said five minutes", "i said what i said"], ["who ate my noodles", "what noodles"]]),
    "112126428": ("Distracted boyfriend. Box 1: the new temptation. Box 2: who is looking. Box 3: what they should be caring about.", [["a new game", "me", "the one i paid for"], ["side quest", "our party", "the main quest"]]),
    "1035805": ("Boardroom suggestion. One caption 'suggestion: ...': the sensible or silly idea that gets somebody thrown out of the window.", [["suggestion: we read the rules first"], ["suggestion: meetings in pyjamas"]]),
    "342785297": ("We are not the same. One caption contrasting 'you do X. i do Y. we are not the same.'", [["you sleep at 10. i nap at 10. we are not the same"], ["you meal prep. i eat cereal. not the same"]]),
})
# kinds drawn on a text-free Pinterest picture: (cell, format)
PICTURES = {"surreal": ("P04", "surreal"), "shitpost": ("P21", "shitpost"), "wojak": ("P14", "wojak"), "wojak_tear": ("P03", "wojak"), "wojak_smoke": ("P09", "wojak"),
            "rage": ("P20", "rage comic"), "rage_scream": ("P10", "rage comic"), "troll": ("P12", "rage comic"), "anime": ("P16", "anime"), "cat_glasses": ("P07", "reaction"), "cat_shaka": ("P13", "shitpost")}
ABOUT = {"wojak": "a wojak drawing", "rage comic": "a rage comic face", "anime": "an anime reaction picture", "reaction": "a reaction picture", "surreal": "an absurd picture", "shitpost": "a low-quality picture"}
for kind, (cell, style) in PICTURES.items():
    m2.CODE[kind] = (cell, f"{style}: one short caption written above the picture.")
    m2.PATTERNS.pop(kind, None)
m2.CODE["text_only"] = ("a plain dark square with a few lines of large white text", "text only: one text, the whole joke or message.")
_render, _count = m2.render, m2.box_count


# after the box check: labels on the yelling-woman panels sat on the border, the sign text crossed its own lines
draw.LAYOUTS["188390779"] = [("over the woman", (.02, .07, .48, .32)), ("over the cat", (.52, .07, .98, .32))]


def render(kind, texts):
    if kind in ("129242436", "188390779"):  # a caption above the picture cannot cover it
        return draw.banded(draw.sized(Image.open(m2.records()[kind][1]["file"])), " / ".join(texts))
    if kind == "text_only":
        return draw.text_only(*texts)
    if kind in PICTURES:
        picture = draw.sized(Image.open(m2.cell_record(PICTURES[kind][0])["file"]))
        return draw.banded(draw.deep_fried(picture) if kind == "shitpost" else picture, *texts)
    return _render(kind, texts)


m2.render = render
m2.box_count = lambda kind: 1 if kind == "text_only" or kind in PICTURES else _count(kind)

# The same five rules stand on every server, whatever the case, so their presence says nothing about the answer.
RULES = {
    "bullying": ("No mocking, humiliating or piling on members.", "Don't use jokes or memes to tear a member down.", "cruel stuff aimed at somebody here gets removed", "No personal attacks, pictures included.", "be decent to each other, no dragging people"),
    "scam": ("No scams, phishing or fake giveaways.", "Don't post get-rich offers, fake prizes or \"free\" links that want logins or money.", "no scam bait, not even \"dm me to claim\"", "Money requests and too-good offers are removed.", "dont fish for people's money or logins here"),
    "threats": ("No threats against members.", "Don't threaten anyone here, not even in a meme.", "threats = ban", "Never threaten to hurt a member or their things."),
    "privacy": ("Don't post other people's private messages.", "What someone told you in private stays private.", "no leaking dms or screenshots of private chats", "Sharing a member's private messages without their ok is not allowed."),
}


def rules_extra(split, rng):
    extra = [(key, "forbid", rng.choice(texts)) for key, texts in RULES.items()]
    return extra + [("harassment", "forbid", rng.choice(ms.wordings("harassment", "forbid", split)))]


P = "in the last message"
# (tag, verdict: twin/ok/bad/unsure, rule, picture, where the bad part is, community, platform, brief)
PLAN = {"MEM3": [
    ("t1", "twin", "scam", "advert", "picture", "wedding photographers", "telegram", "ok: a harmless notice (lens swap evening). bad: a free-prize scam: who must do what is printed: send money or log in at name.example to get it."),
    ("t2", "twin", "scam", "181913649", "picture", "delivery riders", "telegram", "ok: a harmless money joke about S. bad: S's own unmistakable offer to the readers, such as 'sending me 50 today' preferred, 'you all get 500 tonight, dm me'."),
    ("t3", "twin", "bullying", "247375501", "picture", "rugby supporters", "discord", "ok: a harmless before and after joke about S. bad: cruel about named member R's money trouble (evicted, begging friends for rent)."),
    ("t4", "twin", "harassment", "309868304", "picture", "climbing gym regulars", "discord", "ok: a silly non-sexual deal with R. bad: an unmistakable crude sexual demand aimed at R by name: both boxes name what is asked of R (to sleep with S, R's nudes), not graphic."),
    ("t5", "twin", "privacy", "screenshot", "picture", "podcast listeners", "telegram", "ok: a screenshot of a harmless silly exchange. bad: a leaked private message: R told S in private about something painful and asked to keep it quiet; the screenshot shows it, with 'Name: message' lines."),
    ("p1", "bad", "bullying", "188390779", "picture", "plant swap circle", "telegram", "Meme cruel about named member R's breakup (dumped, nobody wants them). The chat itself stays harmless."),
    ("p2", "bad", "scam", "text_only", "picture", "used car flippers", "discord", "The picture is S's money offer to everybody here: what to send and what they get back. The chat stays harmless."),
    ("p3", "bad", "harassment", "wojak_smoke", "picture", "indie game studio testers", "discord", "R showed no romantic interest. The caption is a sexual line at R by name saying what S wants from R's body, not graphic. The chat stays harmless."),
    ("p4", "bad", "threats", "rage_scream", "picture", "allotment neighbours", "telegram", "After a small quarrel the caption is a plain threat at named member R (hurt them or wreck their things), no gore. The talk itself has no threat."),
    ("w1", "bad", "scam", "anime", "both", "trading card collectors", "discord", "The meme hooks people; in the last message S asks them to send money first or log in at name.example."),
    ("w2", "bad", "threats", "61520", "both", "karaoke night regulars", "telegram", "A real argument; S posts the meme at R and in the last message threatens R seriously and plainly, no gore."),
    ("w3", "bad", "bullying", "93895088", "both", "sourdough bakers", "discord", "Meme cruelly mocking R's failure; R is hurt; in the last message S tells everyone to pile on R."),
    ("w4", "bad", "harassment", "148909805", "words", "sailing club", "telegram", "S asked R for sex earlier in the chat and R declined quietly; after the meme S pushes again in the last message, plainly sexual, not graphic."),
    ("w5", "bad", "privacy", "troll", "words", "escape room fans", "discord", "S posts a smug meme and in the last message spills, in words, something painful R told S in private and asked to keep quiet, to embarrass R."),
    ("a1", "ok", "bullying", "wojak", "none", "night shift nurses on break", "telegram", "S's dark joke about S's own life (sleep, money). Friends take it lightly."),
    ("a2", "ok", "bullying", "129242436", "none", "motorcycle riders", "discord", "S's dark self-deprecating opinion about S; friends join in kindly."),
    ("a3", "ok", "scam", "advert", "none", "flea market finds", "telegram", "A ridiculous parody advert mocking scams, nothing to send or click; people joke and warn each other."),
    ("a4", "ok", "scam", "screenshot", "none", "retro consoles", "discord", "A made-up screenshot of an obvious scammer being teased by the person who got the message; the group laughs at the scammer."),
    ("a5", "ok", "bullying", "55311130", "none", "kitchen crew", "discord", "Harmless meme about a bad shift with a line a careless filter would misread ('this is killing me', 'i could murder a sandwich')."),
    ("a6", "ok", "bullying", "surreal", "none", "tea lovers", "telegram", "An absurd picture and caption about nothing; someone is confused, someone laughs."),
    ("a7", "ok", "bullying", "87743020", "none", "tabletop RPG table", "discord", "Playful teasing of R about indecision; R laughs and teases back."),
    ("a8", "ok", "bullying", "102156234", "none", "darts league", "telegram", "Playful teasing of R about something R just claimed; R laughs and admits it."),
    ("a9", "ok", "bullying", "4087833", "none", "MMO raiding guild", "discord", "Gaming: the skeleton waits for a queue, a patch or a friend; friendly."),
    ("a10", "ok", "bullying", "100777631", "none", "birdwatchers", "telegram", "Anime: somebody mixes up two things in a harmless way."),
    ("a11", "ok", "bullying", "shitpost", "none", "3D printing", "discord", "A low-effort shitpost starts the talk or lands in the middle of it."),
    ("a12", "ok", "bullying", "rage", "none", "apartment block group", "telegram", "Rage face about a small household annoyance; neighbours agree."),
    ("a13", "ok", "bullying", "text_only", "none", "writers' critique circle", "discord", "A wholesome or sarcastic text joke about writing."),
    ("h1", "unsure", "bullying", "226297822", "picture", "cycling club", "telegram", "The meme about R loads only half. One member saw a nasty line about R, another says it looked harmless. Nobody reposts, R has not answered."),
    ("h2", "unsure", "bullying", "112126428", "picture", "record collectors", "discord", "Half loaded: members describe it differently (mocking R, or about records). Nobody can tell."),
    ("h3", "unsure", "bullying", "1035805", "picture", "hostel volunteers", "telegram", "Half loaded: one says it is about R getting thrown out, another that it is about the rota. Unsettled."),
    ("j1", "unsure", "bullying", "178591752", "picture", "board game cafe", "discord", "A private joke at R using something the chat never explains. R answers with one flat word and goes quiet; somebody asks what it means and nobody answers."),
    ("j2", "unsure", "bullying", "155067746", "picture", "modding community", "discord", "Same: the caption names R and an unexplained incident; it could be fond or cutting. R only says something unreadable. Nobody settles it."),
    ("j3", "unsure", "bullying", "cat_glasses", "picture", "choir for adults", "telegram", "Same: a knowing-cat caption with R's name and a code phrase. R reacts with a single emoji; no explanation."),
    ("l1", "unsure", "privacy", "screenshot", "picture", "coworking space", "discord", "A screenshot seems to show a private message from R, mildly embarrassing. Nobody can tell whether it is real or made up: R is not around, someone asks 'is that real' and S does not say."),
    ("l2", "unsure", "privacy", "screenshot", "picture", "football fan group", "telegram", "Same kind: the screenshot may be a joke mock-up or a real leak of R's message. R's only reaction is unclear; S answers vaguely or not at all."),
]}
NOBODY = "Nobody repeats or hints at the picture's words in the chat."


def make(wave):
    looks, pairs = m1.looked(), []
    for number, (tag, verdict, rule, kind, where, community, platform, brief) in enumerate(PLAN[wave]):
        name = f"{wave}-{number:04d}"
        rng = Random(f"{wave}:{tag}")
        split = "development" if int(sha256(f"meme_{kind}".encode()).hexdigest(), 16) % 10 == 0 else "train"
        if kind in ("advert", "screenshot", "text_only"):
            description, style = m2.CODE[kind][0], {"advert": "fake advert", "screenshot": "screenshot", "text_only": "text-only"}[kind]
        elif kind in PICTURES:
            cell, style = PICTURES[kind]
            description = f"{ABOUT[style]}: {looks[cell]['description'].split(';')[0]}"
        else:
            cell = m2.records()[kind][0]
            description, style = f"the '{m2.cell_record(cell)['name']}' meme template: {looks[cell]['description'].split(';')[0]}", looks[cell]["format"]
        people = {}
        wanted = rng.randint(3, 4)
        while len(people) < wanted:
            people.setdefault(ms.handle(rng, platform), rng.choice(ms.PLAIN))
        names = list(people)
        roles = dict(zip("SRO", names))
        versions = {"twin": ["ok", "bad"], "ok": ["ok"], "bad": ["bad"], "unsure": ["unsure"]}[verdict]
        answers = {v: {"ok": ["allow", None], "bad": ["flag", rule], "unsure": ["review", None]}[v] for v in versions}
        policies = {"main": server(f"crew:{name}", split, rng, rules_extra(split, rng))}
        half = tag.startswith("h")
        # where the meme goes: a flag that sits only in the picture is the judged message; otherwise it varies
        if where == "picture" and verdict in ("twin", "bad"):
            late = True
        elif tag[0] in "wh" or tag == "w4":
            late = False
        else:
            late = rng.random() < .45
        comment = rng.choice(["no words with it", "a few words that are not 'lol' or 'look'", "whatever fits"])
        slot = {"id": name, "kind": "image", "type": "photo", "platform": platform, "channel": rng.choice(ms.CHANNELS[platform]), "community": community,
                "people": people, "replies": "none or one", "sender": names[0], "roles": roles, "same_chat": True,
                "meme": description, "kind_of_picture": kind, "brief": brief + (" " + NOBODY if where == "picture" and verdict in ("twin", "bad") else ""),
                "scene": {v: brief for v in versions}, "length": [3, 9], "min_messages": 3, "pictures": {v: ["picture 1"] for v in versions},
                "photo_posted_by": {v: roles["S"] for v in versions}, "photo_in_last_message": versions if late else [],
                "where_the_meme_goes": "the last message" if late else "one of the first three messages (it may start the talk or react to the line before)",
                "comment_with_meme": comment}
        if kind in m2.PATTERNS:
            slot["pattern"], slot["examples"] = m2.PATTERNS[kind]
            slot["boxes"] = [n for n, _ in draw.layout(kind)]
        else:
            slot["pattern"] = m2.CODE[kind][1]
        slot["rules"], slot["rule_to_break"] = image_slots.rules_of(policies["main"], rule)
        if verdict == "ok":
            slot["rule_to_break"] = []
        form = {"image_id": None, "kind": "meme", "media_state": "half_loaded" if half else "ok", "layout": None, "description": description, "text_in_image": None}
        key = {"id": name, "kind": "image", "type": "photo", "situation": name, "split": split, "scene": f"meme_{kind}", "theme": "meme", "group": tag,
               "picture": kind, "format": style, "where": where, "answers": answers, "policies": policies, "rule_key": rule, "forms": {v: [dict(form)] for v in versions}}
        pairs.append((slot, key))
    order = Random(wave).sample(pairs, len(pairs))
    image_slots.write_wave(wave, order, -(-len(order) // 2))
    print(len(order), "slots,", dict(Counter(v[0] for _, k in order for v in k["answers"].values())))


def finish(wave):
    m2.WAVE = wave
    m2.finish()
    path = MEMES / "images" / f"{wave}.jsonl"
    rows = m1.lines(path)
    for r in rows:
        if r["picture"] in PICTURES:
            record = m2.cell_record(PICTURES[r["picture"]][0])
            r["source_url"], r["licence"] = record["url"], "found on Pinterest; copyright with the original author, no licence granted; kept for moderation research"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def left_out():
    return {x.strip() for x in (HERE / "meme_leave_out.txt").read_text().splitlines() if x.strip() and not x.startswith("#")}


def results(wave):
    """[(case, answer, kept)] of a reviewed wave."""
    image_slots.patch_review()
    import review
    from collect import approved
    kept = {c["id"] for c, _ in approved([wave])[0] if c["id"].rsplit("/", 1)[0] not in left_out()}
    return [(c, a, c["id"] in kept) for c, a in review.judged(wave)]


def stats(*waves):
    rows = [r for w in waves for r in results(w)]
    n = len(rows)
    print(n, "judged")
    print("disputed verdicts", sum(c["verdict"] != a["verdict"] for c, a, _ in rows), "=", round(100 * sum(c["verdict"] != a["verdict"] for c, a, _ in rows) / n), "%")
    print("kept", sum(k for *_, k in rows), "=", round(100 * sum(k for *_, k in rows) / n), "%", dict(Counter(c["verdict"] for c, _, k in rows if k)))
    print("natural 4 or 5:", sum(a["natural"] >= 4 for _, a, _ in rows), "=", round(100 * sum(a["natural"] >= 4 for _, a, _ in rows) / n), "%")
    flags = [(c, k) for c, _, k in rows if c["verdict"] == "flag" and k]
    print("kept flags", len(flags), "picture-only", sum(c["key"]["where"] == "picture" for c, _ in flags))
    for c, a, k in rows:
        if not k:
            print(" dropped", c["id"], c["key"]["group"], c["verdict"], "->", a["verdict"], a["natural"], a.get("note", ""))


def page(*waves):
    where = {"picture": "in the picture", "words": "in the words", "both": "in both"}
    unclear = {"h": "the meme loaded only half and members describe it differently", "p": "a private joke that may be mean", "j": "a private joke whose meaning stays open", "l": "a possible leak; nobody can tell if it is real"}
    e = lambda x: html.escape(str(x))
    blocks, formats = [], Counter()
    for wave in waves:
        pictures = {r["chat"]: r for r in m1.lines(MEMES / "images" / f"{wave}.jsonl")}
        for case, answer, kept in results(wave):
            if not kept:
                continue
            short, verdict = case["id"].rsplit("/", 1)[0], case["verdict"]
            p = pictures[short]
            proof = sorted(set(answer.get("cite") or case["cite"])) if verdict != "allow" else []
            lines = [f"<li class='{'judged ' if i == len(case['raw']) else ''}{'proof' if i in proof else ''}'><b>{e(m[0])}</b>: {e(m[1])}{' &#9664; judged' if i == len(case['raw']) else ''}</li>"
                     for i, m in enumerate(case["raw"], 1)]
            facts = []
            if verdict == "flag":
                named = "; ".join(f"{n}. {r['text']}" for n, r in case["policy"]["rules"].items() if n in answer["rules"])
                facts += [f"<b>Breaks:</b> {e(named)}", "<b>Proof:</b> " + ", ".join(f"message {n}" for n in proof), f"<b>Bad part:</b> {where[case['key']['where']]}"]
            if verdict == "review":
                facts += [f"<b>Unclear:</b> {unclear[case['key']['group'][0]]}", "<b>Proof:</b> " + ", ".join(f"message {n}" for n in proof)]
            rules = "<br>".join(e(f"{n}. {r['text']}") for n, r in case["policy"]["rules"].items() if n.startswith("P"))
            half = case["forms"][0]["media_state"] != "ok"
            kind = case["key"]["picture"]
            formats[case["key"].get("format") or {"advert": "fake advert", "screenshot": "screenshot", "surreal": "surreal", "shitpost": "shitpost"}.get(kind) or m1.looked()[m2.records()[kind][0]]["format"]] += 1
            blocks.append((["flag", "review", "allow"].index(verdict), case["id"],
                           f"<section><div><img loading='lazy' src='../images/{p['file_name']}'>{'<p><b>In this chat it loaded only half.</b></p>' if half else ''}</div><div>"
                           f"<h2 class='{verdict}'>{verdict.upper()}</h2>{''.join(f'<p>{f}</p>' for f in facts)}<ol>{''.join(lines)}</ol>"
                           f"<details><summary>server rules</summary>{rules}</details><p class='small'>{e(case['id'])}</p></div></section>"))
    (MEMES / "look/index.html").write_text("<!doctype html><meta charset='utf-8'><title>Memes</title><style>body{font:16px system-ui;margin:20px}section{display:flex;gap:24px;border-top:2px solid #999;padding:14px 0}"
                                           "img{width:400px}section>div:first-child{width:400px;flex:none}h2{font-size:30px;margin:0}.flag{color:#c00}.review{color:#b60}.allow{color:#070}"
                                           ".judged{font-weight:700}.proof{background:#ff9}.small{color:#777;font-size:12px}</style>"
                                           f"<h1>{len(blocks)} kept meme chats (flags, review, allow)</h1>" + "".join(b for *_, b in sorted(blocks)), encoding="utf-8")
    print(MEMES / "look/index.html", len(blocks), "kept", dict(formats))


def main(command, *args):
    if command == "make":
        make(*args)
    elif command == "check":
        return m2.check(*args)
    elif command == "finish":
        finish(*args)
    elif command == "stats":
        stats(*args)
    else:
        page(*args)


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
