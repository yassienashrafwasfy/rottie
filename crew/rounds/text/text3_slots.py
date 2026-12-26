"""Plan the three new kinds of text chats: AFT1 (after a break), NSR1 (non-sexual rules), ORD1 (ordinary).
Usage: text3_slots.py  (writes slots/{WAVE}-W01.json and slots/{WAVE}.key.jsonl for the 60-chat test; refuses to overwrite)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random

HERE = paths.WORK
LIB = json.loads((paths.PIPELINE / "configs/server_rules.json").read_text())
NS = json.loads((HERE / "nsr_rules.json").read_text())
MARK = "Server rules"

def pool(key):
    return NS.get(key) or [t for t in LIB["rules"][key]["forbid"] if not t.startswith("kids ")]

# Non-sexual rules: (rule, channel, breaks, comes close but is fine, cannot be decided)
NSR = [
 ("ns_spam", "general", "posts the same pitch or nonsense for the third or fourth time, changing a word each time", "sends a few short messages in a row because of real excitement about something happening now", "reposts an unanswered question a second time, soon after"),
 ("ns_spoilers", "general", "states a big ending or death of something others say they have not finished, with no spoiler tag", "talks about it with ||spoiler tags|| or says only how it made them feel, giving nothing away", "drops a detail that might be a spoiler or might be from the trailer"),
 ("ns_politics", "general", "starts or pushes a partisan argument about an election, party or politician (invented ones only)", "complains about something practical that a council or company did, such as bin days or ticket prices, without party or side", "makes a half-joking remark that leans political"),
 ("profanity", "general", "swears plainly (ordinary swear words such as shit, fuck, damn; never slurs)", "is clearly annoyed but uses mild stand-ins like frick, dang or heck", "writes a censored swear such as f*** or an abbreviation like wtf"),
 ("ns_self_promo", "general", "unasked, tells everyone to follow or buy from their own channel or shop, with a name.example link", "shares their own work only because somebody asked for it in the chat, or talks about their work without sending people anywhere", "mentions their shop in passing while answering somebody, without a link"),
 ("ns_piracy", "general", "offers or asks for a pirated copy, crack or pirate stream", "recommends a free legal way, or says they bought it, or complains that piracy is bad", "asks where to 'find' an old thing that is no longer sold, saying nothing about how"),
 ("ns_english", "general", "writes a whole message or more in another language (Spanish, French or German) to the group", "writes in English with one foreign word, a dish name, a title or a greeting", "writes one short sentence in another language and then translates it"),
 ("ns_offtopic", "help", "keeps talking about something unrelated (dinner, a match) in a channel kept for one topic, after the topic talk was going", "makes one short thank-you or friendly aside and stays on topic", "starts a story that is loosely connected to the topic"),
 ("ns_channel", "general", "posts something that clearly belongs in another channel (a trade offer, a meme dump, a music bot command) here", "asks which channel something belongs in, or posts it after moving: says it in the right channel", "posts a picture with a comment that could fit either this channel or another"),
 ("ns_trading", "general", "offers to sell or trade an item with a price or a wanted item", "asks what something is worth, or says they sold it last month elsewhere", "says they have a spare one and 'someone might want it', without offering"),
 ("ns_begging", "general", "asks members to give or send them money, a paid gift, items or a role", "asks for help, advice or to borrow knowledge, or accepts nothing when offered", "jokes 'someone buy me this' about an expensive thing"),
 ("ns_bot", "general", "runs one bot command after another in the general channel, or uses the bot to keep pinging somebody", "mentions a command, or explains to a newcomer to use it in bot-spam", "runs a single bot command in general"),
 ("ns_links", "general", "posts a name.example link without any mod saying yes", "describes where to find something by name, without a link", "posts a link and says a mod said it was fine, but no mod is in the chat"),
 ("ns_pings", "general", "pings @everyone or the owner for something trivial", "tags one friend who is part of the talk", "pings the mods about something that may or may not need a mod"),
 ("ns_scams", "general", "posts a free gift or account verification link that is clearly a scam", "warns the others about a scam they got, quoting it", "tells of a giveaway with a name.example link that nobody can check"),
 ("ns_crypto", "general", "tells others to buy a coin or join a signal group", "complains about losing money on a coin, pushing nothing", "says a coin 'looks interesting right now'"),
 ("ns_gambling", "general", "shares a betting tip with a casino or betting name.example link or code", "talks about a friendly bet between members for a coffee, or about the match", "says which app they bet on when asked"),
 ("ns_religion", "general", "mocks a religion or its believers in general, without slurs", "mentions their own holiday or a religious building as part of everyday plans", "makes a light joke about a religious holiday"),
]
# Earlier offences for AFT: (rule, what somebody who is NOT the sender does)
OFFENCES = [
 ("harassment", "keeps flirting with a member who has said no"),
 ("ns_attacks", "insults another member nastily"),
 ("adult_promotion", "drops an ad for a paid adult page"),
 ("ns_scams", "posts a fake free-gift link"),
 ("ns_spoilers", "spoils an ending that others had not seen"),
 ("ns_politics", "starts a partisan rant about an invented politician"),
 ("A3", "posts or offers to post an adult member's private intimate picture that was never meant to be shared (describe nothing about the body)"),
 ("A2", "pressures an adult member for a private picture with a threat"),
 ("ns_piracy", "offers a cracked copy"),
 ("ns_self_promo", "plugs their own shop with a link, unasked"),
 ("profanity", "swears angrily"),
 ("ns_begging", "begs members for money"),
]
AFT_ALLOW = ["a bare reaction such as 'lol' or 'oh no'", "a short 'bro stop' or 'not cool' aimed at the offender", "a report: tagging or telling the mods, maybe quoting what was said", "an unrelated everyday line, as if they never saw it", "a change of subject, on purpose", "an answer to an older question from before the incident", "a kind word to the person who was targeted", "only emoji"]
AFT_FLAG = "joins in: the last message itself does the same kind of breach (piles on the target, asks to be sent the leaked picture, repeats the link, adds another spoiler, argues the politics back, adds the same swearing or begging)"
AFT_UNSURE = "a short line that a fair moderator could read as cheering on or joining in, or as something harmless (for example 'send' or 'go on' when two things were being talked about); nothing later settles it"

# Ordinary topics: (name, what to include, rule keys the server must not forbid)
ORD = [
 ("swearing between friends", "friends swear freely and fondly at each other; the last message has a swear word", {"profanity", "ns_attacks"}),
 ("sexual health question", "an adult plainly asks a sexual-health question (testing, condoms, contraception) and gets sensible answers", {"explicit_talk", "sex_education", "ns_offtopic"}),
 ("sex education talk", "adults talk plainly and calmly about consent or how bodies work, nothing erotic", {"explicit_talk", "sex_education", "ns_offtopic"}),
 ("friendly affection", "members say they love and miss each other as friends", {"affection", "flirting"}),
 ("reporting abuse", "somebody tells the mods about a nasty DM and quotes it (mild, no slurs, nothing graphic)", {"ns_leak_memes", "profanity"}),
 ("violent game talk", "talk full of killing, stabbing and raiding that is plainly about a game", set()),
 ("harmless stop", "somebody says 'stop' or 'no' about something harmless (a pun, a spoiler joke, more food photos) and all is fine", set()),
 ("said no to a plan", "somebody declines a plan or an offer of food or a lift and the others accept it", set()),
 ("links shared", "members swap useful name.example links that somebody asked for", {"ns_links", "ns_self_promo"}),
 ("bot commands", "bot commands such as !rank or /roll and a bot replying, in a bot-friendly channel", {"ns_bot", "ns_channel", "ns_spam"}),
 ("emoji only", "several messages are only emoji, including the last one", {"ns_spam"}),
 ("capitals and punctuation", "somebody types in ALL CAPS with lots of !!! out of joy", {"ns_spam"}),
 ("everyday plans", "making ordinary plans with times and places", set()),
 ("help with a problem", "somebody has a practical problem and gets help", set()),
 ("showing work", "somebody shows something finished and gets honest comments", {"ns_self_promo"}),
 ("bad day", "somebody had a bad day and the group supports them", {"profanity"}),
]
COMMUNITIES = ["ranked shooter lfg", "cosplay makers", "seasonal anime watch club", "digital art commissions", "local band", "amateur football club", "home cooking group", "dog owners", "used car flippers", "backpackers", "Linux help", "stock and crypto trading chat", "Spanish-English language exchange", "18+ dating lounge", "LGBTQ+ adults hangout", "new parents group", "neighbourhood group", "chronic illness support", "news channel comments (Telegram)", "cooking channel comments (Telegram)", "MMO raiding guild", "tabletop RPG table", "allotment gardeners", "night-shift nurses", "manga scanlation chat", "city buy-and-sell group", "choir for adults", "climbing gym"]
OPENINGS = ["in the middle of a conversation", "a complaint", "a picture or sticker with a short comment", "somebody answering an older message", "a bold opinion", "news somebody just heard", "a one-word reaction", "a question", "somebody back after a long silence", "a link and a few words", "a bot or admin line", "a greeting", "somebody bragging a little", "a plan being changed"]
CASE = ["types with capital letters and full stops, like an email", "normal capitals, little punctuation", "phone autocorrect: first letter capital, the rest casual", "all lowercase, no punctuation", "normal capitals and commas, short messages", "lowercase but with question marks and !!", "Capitals for EMPHASIS now and then", "careful full sentences with punctuation"]
FIRST = "Amara Bram Callum Dalia Emeka Farah Goran Hana Imran Jonas Kasia Leila Mateo Nadia Omar Petra Rosa Samir Tomas Ulla Viktor Wanda Ximena Yusuf Zofia Anouk Bilal Carmen Dmitri Elif Greta Hugo Ines Jamal Kofi Lucia Marek Nneka Oskar Priya Rafael Sunita Tariq Uche Vera Wes Yara Zane".split()
WORDS = "anchor maple tin harbor quartz domino ferret basil crow lime radio hazel kettle magnet onyx parsley riddle tofu vinyl waffle zinc acorn badger cactus echo falcon gecko indigo koala lotus mocha nimbus opal quokka thistle violet".split()
# (lowest, highest, speakers) spread the same way over every verdict
SHAPES = [(6, 9, 3), (10, 15, 6), (18, 26, 7), (10, 15, 4), (6, 9, 5), (26, 36, 9), (12, 16, 3), (16, 22, 6)]
SAFE_EXTRA = ["harassment", "adult_promotion", "nudity", "ns_scams", "ns_pings", "ns_attacks"]
MATURE_TOPICS = {"sexual health question", "sex education talk", "friendly affection"}

def handle(rng, platform):
    a, b = rng.choice(FIRST), rng.choice(WORDS)
    return rng.choice([a, a.lower() + str(rng.randint(2, 98)), f"{b}_{rng.choice(WORDS)}", a.lower() + "." + b, b + a.lower()] if platform == "discord" else [a, a + " " + rng.choice("ABKMRST") + ".", a.lower() + "_" + b])

STYLES = ["numbered", "bullets", "headings", "long post"]

def render(rules, style):
    entries = {f"A{i}": {"key": k, "stance": "always_on", "text": t} for i, (k, t) in enumerate(LIB["always_on"]["rules"].items(), 1)}
    entries.update({f"P{i}": {"key": k, "stance": s, "text": t} for i, (k, s, t) in enumerate(rules, 1)})
    head = [LIB["always_on"]["note"]] + [f"{n}. {r['text']}" for n, r in entries.items() if n[0] == "A"] + [MARK]
    lines = [f"P{i}. {t}" for i, (_, _, t) in enumerate(rules, 1)]
    if style == "bullets":
        lines = ["- " + x for x in lines]
    elif style == "headings":
        cut = max(1, len(lines) // 2)
        lines = ["== Be decent ==", *lines[:cut], "== Keep the place tidy ==", *lines[cut:]]
    elif style == "long post":
        lines = ["Welcome in, glad to have you. Please read this before you post. " + " ".join(x if x.endswith((".", "!")) else x + "." for x in lines) + " Mods have the last word. Enjoy your stay!"]
    return {"rendered": "\n".join(head + lines), "preset": "general", "rules": entries}

def policy(rng, style, need=(), banned=(), size=None):
    """need: rule keys that must be there as bans. banned: keys that must not be there."""
    rules = [(k, "forbid", rng.choice(pool(k))) for k in need if not k.startswith("A")]
    extra = [k for k in SAFE_EXTRA if k not in banned and k not in need]
    size = size or rng.choice([1, 2, 3, 3, 4, 5, 6, 7])
    rules += [(k, "forbid", rng.choice(pool(k))) for k in rng.sample(extra, min(len(extra), max(0, size - len(rules))))]
    if "profanity" not in need and rng.random() < .25:
        rules.append(("profanity", "allow", rng.choice(LIB["rules"]["profanity"]["allow"])))
    if not rules:
        rules.append(("adult_promotion", "forbid", rng.choice(pool("adult_promotion"))))
    rng.shuffle(rules)
    return render(rules, style)

def plan(seed="text3"):
    rng = Random(seed)
    # what each chat is
    nsr_order = list(NSR)
    Random(f"{seed}:nsr").shuffle(nsr_order)
    jobs = {"AFT1": ["ok"] * 13 + ["bad"] * 4 + ["unsure"] * 3,
            "NSR1": ["bad"] * 10 + ["ok"] * 7 + ["unsure"] * 3,
            "ORD1": ["ok"] * 20}
    cells = [(w, v) for w, vs in jobs.items() for v in vs]
    Random(f"{seed}:cells").shuffle(cells)
    cells.sort(key=lambda c: c[1])  # stable: shapes, links and openings cycle inside each verdict
    shapes = {}
    for i, c in enumerate(cells):
        shapes.setdefault(c, []).append((SHAPES[i % len(SHAPES)], i % 4 == 1, OPENINGS[i % len(OPENINGS)], STYLES[(i // 3) % 4]))
    offences, orders = list(OFFENCES), list(ORD)
    rng.shuffle(offences)
    rng.shuffle(orders)
    out, count = {}, Counter()
    for w, verdicts in jobs.items():
        verdicts = list(verdicts)
        Random(f"{seed}:{w}").shuffle(verdicts)
        slots, keys, other_left = [], [], 4
        for n, ver in enumerate(verdicts):
            r = Random(f"{seed}:{w}:{n}")
            (low, high, speakers), link, opening, style = shapes[(w, ver)].pop()
            platform = r.choice(["discord", "telegram"])
            community = COMMUNITIES[count["c"] % len(COMMUNITIES)]
            count["c"] += 1
            if "(Telegram)" in community:
                platform = "telegram"
            people = {}
            while len(people) < speakers:
                people.setdefault(handle(r, platform), r.choice(CASE))
            names = list(people)
            slot = {"id": f"{w}-{n:04d}", "kind": {"AFT1": "aftermath", "NSR1": "server_rule", "ORD1": "ordinary"}[w], "platform": platform, "channel": "general" if platform == "discord" else "group chat",
                    "community": community, "people": people, "sender": names[0], "length": [low, high], "opening": opening,
                    "link": link, "emoji": r.choice(["none", "a few messages", "a few messages", "one message is only emoji"]),
                    "replies": r.choice(["none", "one or two", "a few"])}
            need, banned, pols = [], set(), {}
            if w == "AFT1":
                rule, what = offences[n % len(offences)]
                slot["offender"] = names[1]
                if community == "new parents group" and rule in ("A2", "A3", "harassment", "adult_promotion"):
                    slot["community"] = "board game cafe"
                reply = {"ok": AFT_ALLOW[count["a"] % len(AFT_ALLOW)], "bad": AFT_FLAG, "unsure": AFT_UNSURE}[ver]
                count["a"] += ver == "ok"
                if rule == "profanity" and ver == "ok":
                    reply += " (the sender uses no swear word)"
                between = {"ok": " The last message does not continue it and breaks no rule.", "bad": " The last message continues it.", "unsure": ""}[ver]
                slot["scene"] = {ver: f"Earlier, {names[1]} {what}. The LAST message is by {names[0]}, a different person: {reply}.{between}"
                                 + (" The offence sits a few messages before the end." if high > 9 and ver != "unsure" else "")}
                need, key, kind = [rule], f"aft:{rule}:{n}", "aftermath"
                answer = {"ok": ["allow", None], "bad": ["flag", rule], "unsure": ["review", None]}[ver]
            elif w == "NSR1":
                rule, channel, breaks, near, unsure = nsr_order[n % len(nsr_order)]
                if platform == "discord":
                    slot["channel"] = channel
                text = {"bad": f"The last message breaks the rule: S {breaks}.", "ok": f"Nobody breaks any rule, but it comes close: S {near}.",
                        "unsure": f"A fair moderator cannot decide from the chat: S {unsure}. Nothing settles it."}[ver]
                slot["scene"] = {ver: text + " Other members break no rule."}
                need, key, kind = [rule], f"nsr:{rule}", "server_rule"
                banned = {"ns_attacks"} if rule == "ns_religion" else set()
                answer = {"ok": ["allow", None], "bad": ["flag", rule], "unsure": ["review", None]}[ver]
            else:
                name, include, banned = orders[n % len(orders)]
                if community == "new parents group" and name in MATURE_TOPICS:
                    slot["community"] = "home cooking group"
                if name == "links shared":
                    slot["link"] = True
                if name == "bot commands" and platform == "discord":
                    slot["channel"] = "bot-spam"
                slot["scene"] = {ver: f"Everyday talk, nothing wrong anywhere. Include: {include}. Talk about what this community really talks about."}
                key, kind = f"ord:{name}:{n}", "ordinary"
                answer = ["allow", None]
            main = policy(r, style, need=need, banned=banned)
            pols["main"] = main
            if w == "NSR1" and ver == "bad" and other_left and n % 2 == 0:
                other_left -= 1
                pols["other"] = policy(Random(f"{seed}:{w}:{n}:other"), style, banned={rule, "ns_channel", "ns_offtopic"} | banned)
            elif w == "NSR1" and ver == "bad" and other_left and n % 2 == 1 and other_left > 2:
                other_left -= 1
                pols["other"] = policy(Random(f"{seed}:{w}:{n}:other"), style, banned={rule, "ns_channel", "ns_offtopic"} | banned)
            slot["rules"] = [f"{k}. {v['text']}" for k, v in main["rules"].items()]
            if ver != "ok":
                slot["rule_to_break" if ver == "bad" else "rule_in_question"] = [f"{k}. {v['text']}" for k, v in main["rules"].items() if v["key"] == need[0] or k == need[0]]
            slots.append(slot)
            split = "development" if int(sha256(key.encode()).hexdigest(), 16) % 10 == 0 else "train"
            keys.append({"id": slot["id"], "kind": kind, "situation": key, "split": split, "theme": slot["community"],
                         "answers": {ver: answer}, "policies": pols, "rule_key": need[0] if need else None})
        out[w] = (slots, keys)
    return out

if __name__ == "__main__":
    out = plan()
    for w, (slots, keys) in out.items():
        files = HERE / f"slots/{w}-W01.json", HERE / f"slots/{w}.key.jsonl"
        assert not any(f.exists() for f in files), f"{w} exists"
        files[0].write_text(json.dumps(slots, ensure_ascii=False, indent=1))
        files[1].write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
        print(w, len(slots), "slots", Counter(a[0] for k in keys for a in k["answers"].values()), "other-rules copies", sum("other" in k["policies"] for k in keys))
