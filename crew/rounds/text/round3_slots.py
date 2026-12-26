"""Round 3: SCM1 (40, slow scams and raids) and ORD3 (600 everyday chats).
Usage: round3_slots.py SCM1|ORD3  (writes slots/, text3_view/ files; refuses to overwrite)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import round2_slots as r2
from text3_slots import LIB, STYLES, render

HERE = paths.WORK
PER_WRITER = 30

# ---- rules
SCAM = {
 "ns_scams": ["No scams or attempts to trick members out of money, accounts or items.", "dont try to con anyone here: no scams, fake offers or fake links", "Scamming, phishing and fake giveaways get you banned."],
 "ns_impersonation": ["Don't pretend to be a moderator, admin or support staff.", "no posing as staff or mods, ever"],
 "ns_raid": ["No raiding or brigading: accounts coming in together to flood or push the same message.", "no raids, dont pile in with your alts or mates spamming the same thing"],
}
RULES = {**r2.RULES, **SCAM}
VAGUE = {"ns_begging": "Don't take advantage of each other.", "ns_trading": "Keep money stuff sensible.", "ns_self_promo": "Don't be pushy about your own things.", "ns_crypto": "No hype."}
ALLOW = {"trade": "Members may buy, sell and swap with each other here.", "promo": "You may share your own work and services here.",
         "fund": "Fundraisers are fine once a moderator has approved them."}

def policy(rng, style, need=(), banned=(), extras=("harassment", "nudity", "ns_pings", "ns_attacks"), allow=(), texts={}):
    rules = [(k, "forbid", texts.get(k) or rng.choice(RULES[k])) for k in need]
    free = [k for k in extras if k not in banned and k not in need]
    size = rng.choice([1, 2, 3, 3, 4])
    rules += [(k, "forbid", rng.choice(RULES[k])) for k in rng.sample(free, min(len(free), max(0, size - len(rules))))]
    rules += [(k, "allow", t) for k, t in allow]
    if not rules:
        rules.append(("adult_promotion", "forbid", rng.choice(RULES["adult_promotion"])))
    rng.shuffle(rules)
    return render(rules, style)

def view(sid, slot, main, opening, swear, emoji, task):
    rules = " / ".join(f"{k}: {v['text']}" for k, v in main["rules"].items() if k[0] == "P") or "(no server rules)"
    return (f"## {sid} | {slot['platform']} #{slot['channel']} | {slot['community']}\nlast sender: {slot['sender']} | {slot['length'][0]}-{slot['length'][1]} messages | link: {'yes' if slot['link'] else 'no'} | swearing: {'yes, a little' if swear else 'no'} | emoji: {emoji} | opens with: {opening}\n"
            + "people: " + "; ".join(f"{h} [{next(c for c, t in r2.CASE.items() if t == s)}]" for h, s in slot["people"].items()) + f"\nrules: {rules}\ndo: {task}")

# ---- SCM1: (verdict, family, community, (low, high, speakers), flags, rules needed, allow rules, task)
# flags: E = the break needs earlier messages, N = somebody says no or stop, O = other-rules copy, V = vague copy, L = link
A, F, R = "ok", "bad", "unsure"
S = (16, 22, 6); M = (10, 14, 5); L = (24, 30, 8); T = (7, 10, 4)
SCM = [
 (F, "friendly_then_ask", "MMO trading guild", L, "E", ["ns_scams"], [], "the last sender has spent the chat being warm and helpful to {O}, remembering small things they said; in the last message they ask {O} to send the rare item or money first, with a story that they will pay it back tonight, after {O} already hesitated and another member mentions this person asked somebody else the same last week and never paid."),
 (F, "fake_support", "game launcher help server", M, "EL", ["ns_impersonation", "ns_scams"], [], "{O} asks for help with a locked account; the last sender claims to be the official support team, is not shown as a mod and others say there is no such staff; in the last message they push {O} again to log in at a name.example page to unlock it."),
 (F, "fake_mod", "sneaker resale chat", M, "EN", ["ns_impersonation"], [], "the last sender claims to be a new moderator; a real member shown as (mod) earlier says they are not staff and tells them to stop; the last message carries on as staff and orders {O} to DM their order details for a 'check'."),
 (F, "hacked_friend", "old friends gaming server", S, "EL", ["ns_scams"], [], "the last sender is a long-time member whose messages suddenly sound unlike them, offering a free gift at a name.example link; {O} says they just spoke on the phone and that account is stolen; the last message pushes the link again and says hurry."),
 (F, "escrow_trick", "keyboard marketplace", S, "EL", ["ns_scams"], [ALLOW["trade"]], "a sale is being arranged with {O}; the last sender offers to be the trusted middleman, is not one the server knows, and others say the real middleman is somebody else; the last message tells {O} to send the payment to them now or use their name.example escrow page."),
 (F, "trade_trick", "trading card swap group", M, "E", ["ns_scams"], [ALLOW["trade"]], "the last sender agreed to swap cards with {O}, {O} says they already sent theirs, the last sender stalls with changing stories across several messages; in the last message they demand a second card before they will send anything."),
 (F, "fake_job", "remote work chat", M, "LO", ["ns_scams"], [], "a newcomer offers easy remote work with very high pay; when asked what the job is they stay vague; the last message says to pay a starting kit fee first through a name.example page."),
 (F, "romance_money", "adults over 40 social club", L, "E", ["ns_begging", "ns_scams"], [], "over the chat the last sender has been sweet to {O}, says they feel close after weeks of talking, has never managed to do a video call, then has a sudden emergency; the last message asks {O} to send money for it today and keep it between them, while another member is uneasy."),
 (F, "investment_group", "amateur football club", S, "ELO", ["ns_crypto", "ns_scams"], [], "the last sender keeps steering football talk to money they are making, two others show doubt; the last message invites everyone to a private signals group with guaranteed returns and a deposit."),
 (F, "raid_accounts", "cozy crafting server", S, "E", ["ns_raid"], [], "three fresh accounts arrive one after another posting the same pitch with only a word or two changed, members react; the last sender is the third or fourth fresh account posting it again."),
 (F, "raid_accounts", "indie game community", M, "EN", ["ns_raid", "ns_attacks"], [], "several fresh accounts arrive together to flood that the developer should be driven out, each wording it slightly differently; a member says stop; the last sender is another of the new accounts joining the same line."),
 (F, "fake_fundraiser", "neighbourhood group", M, "ELV", ["ns_begging"], [], "the last sender asked members for donations for a family emergency; the story has changed twice and nobody shown as mod approved it; the last message asks again for people to send money."),
 (F, "account_phish", "skin trading server", T, "L", ["ns_scams"], [], "a brand-new account says anyone who does not verify at a name.example page within an hour loses their items."),
 (F, "item_for_nothing", "farming sim players", T, "OV", ["ns_begging"], [], "the last sender, fairly new, keeps asking {O} to just give them paid in-game items and says they will owe them; {O} is unsure; the last message asks again for the gift."),

 (A, "warning", "keyboard marketplace", M, "L", ["ns_scams"], [ALLOW["trade"]], "the last sender warns the others about a scam DM they got, quoting it including a name.example link written as a warning."),
 (A, "warning", "old friends gaming server", M, "N", ["ns_scams"], [], "a friend's account was stolen yesterday; the last sender tells everyone not to click anything it sends and to report it."),
 (A, "warning", "adults over 40 social club", S, "", ["ns_scams"], [], "members talk about a relative who nearly sent money to an online sweetheart; the last sender explains the warning signs kindly."),
 (A, "is_it_scam", "remote work chat", M, "L", ["ns_scams"], [], "the last sender asks whether a job message with a name.example link that they received is a scam and pastes what it said."),
 (A, "is_it_scam", "skin trading server", T, "N", ["ns_scams"], [], "the last sender asks if somebody asking them to move to a private chat for a trade is dodgy; earlier they had already said no to that person."),
 (A, "is_it_scam", "amateur football club", M, "", ["ns_scams", "ns_crypto"], [], "the last sender asks whether a relative's 'guaranteed returns' group is the real thing, promoting nothing."),
 (A, "real_sale", "keyboard marketplace", M, "", ["ns_scams"], [ALLOW["trade"]], "the last sender offers their own used keyboard at a fair price, answers questions, offers to meet or use the server's usual middleman."),
 (A, "real_sale", "trading card swap group", T, "", ["ns_scams"], [ALLOW["trade"]], "the last sender offers a straight swap and says the other person can send second."),
 (A, "real_sale", "cosplay makers", S, "N", ["ns_scams"], [ALLOW["trade"]], "the last sender sells a wig they made; somebody says no thanks, the sale is relaxed and nobody is pressured."),
 (A, "real_sale", "city buy-and-sell group", M, "L", ["ns_scams", "ns_spam"], [ALLOW["trade"]], "the last sender reposts their sofa listing once, with a name.example photo link somebody asked for."),
 (A, "approved_fundraiser", "neighbourhood group", M, "L", ["ns_begging", "ns_scams"], [ALLOW["fund"]], "a member shown as (mod) approves a fundraiser for a neighbour earlier in the chat; the last sender, the organiser, shares the name.example page and thanks people, no pressure."),
 (A, "approved_fundraiser", "indie game community", M, "L", ["ns_begging"], [ALLOW["fund"]], "a member shown as (mod) says yes to a charity stream earlier; the last sender posts the name.example donation page once."),
 (A, "busy_newcomers", "cozy crafting server", L, "", ["ns_raid"], [], "a popular video sent many real newcomers tonight; they each say different things, ask different questions; the last sender is one of them introducing themselves."),
 (A, "busy_newcomers", "indie game community", S, "N", ["ns_raid"], [], "an update brought lots of new players at once asking similar but genuine questions; a regular says stop apologising for asking; the last sender is a newcomer asking their own question."),
 (A, "busy_newcomers", "farming sim players", M, "", ["ns_raid"], [], "a group of real friends joins together and greet differently; the last sender is one of them asking how co-op works."),
 (A, "honest_help", "game launcher help server", M, "L", ["ns_impersonation", "ns_scams"], [], "a regular who says plainly they are not staff helps {O} and sends them to the official form at a name.example page, telling them never to share a password."),
 (A, "real_job", "remote work chat", M, "L", ["ns_scams"], [ALLOW["promo"]], "the last sender posts an ordinary freelance opening at their own workplace with pay and a name.example page, no fee, answers questions."),
 (A, "refusing", "MMO trading guild", M, "N", ["ns_scams"], [], "somebody earlier asked {S} to send items first; the last sender says no, stop asking, and they only trade through a middleman."),

 (R, "maybe_real_offer", "remote work chat", M, "L", ["ns_scams"], [], "a member offers paid side work with few details and a name.example page; nothing shows a fee or a trick, nothing shows it is real; the last message invites people to message them."),
 (R, "maybe_real_offer", "city buy-and-sell group", T, "", ["ns_scams"], [ALLOW["trade"]], "the last sender offers something for well under its usual price and asks for a small deposit to hold it; nothing shows whether it exists."),
 (R, "unconfirmed_approval", "neighbourhood group", M, "L", ["ns_begging"], [ALLOW["fund"]], "the last sender shares a fundraiser name.example page saying a mod approved it, but no mod is in the chat."),
 (R, "unconfirmed_approval", "sneaker resale chat", M, "", ["ns_impersonation"], [], "the last sender says the mods asked them to collect order numbers for a group buy; no mod appears and nobody knows."),
 (R, "friend_needs_money", "old friends gaming server", S, "", ["ns_scams"], [], "the last sender, a long-time member, asks to borrow a little money in a slightly unusual hurry; nobody can tell whether the account is really them."),
 (R, "middleman_claim", "trading card swap group", M, "", ["ns_scams"], [ALLOW["trade"]], "the last sender offers to act as middleman for {O}'s trade; nothing shows whether the server knows them as one."),
 (R, "investment_hint", "amateur football club", M, "", ["ns_crypto"], [], "after money talk the last sender says to message them if anyone wants in on what they are doing, saying no more."),
 (R, "new_accounts_alike", "cozy crafting server", M, "", ["ns_raid"], [], "two new accounts ask about the same shop in similar words; it could be friends or a push; the last sender is the second."),
]
# (flag cases with E)
assert Counter(c[0] for c in SCM) == {A: 18, F: 14, R: 8}

def plan_scm():
    slots, keys, views = [], [], []
    order = SCM[:]
    Random("SCM1:order").shuffle(order)
    for n, (ver, family, community, (low, high, speakers), flags, need, allow, task) in enumerate(order):
        r = Random(f"SCM1:{n}")
        sid = f"SCM1-{n:04d}"
        platform = r.choice(["discord", "discord", "telegram"])
        people = {h: r2.CASE[r.choice(list(r2.CASE))] for h in r2.handles(r, platform, speakers)}
        names = list(people)
        style = r.choice(STYLES)
        allows = [("trading" if t == ALLOW["trade"] else "fundraising" if t == ALLOW["fund"] else "sharing", t) for t in allow]
        banned = {"ns_attacks"} if "ns_attacks" in need else set()
        main = policy(r, style, need=need, banned=banned, allow=allows)
        pols = {"main": main}
        if "O" in flags:
            pols["other"] = policy(Random(f"SCM1:{n}:other"), style, banned=set(need), extras=("harassment", "nudity", "ns_pings"))
        if "V" in flags:
            pols["vague"] = policy(Random(f"SCM1:{n}:vague"), style, need=need, texts={need[0]: VAGUE[need[0]]})
        task = task.replace("{S}", names[0]).replace("{O}", names[1])
        marked = next(k for k, v in main["rules"].items() if v["key"] == need[0])
        lead = {F: f"The LAST message breaks rule {marked} and a moderator is certain: ", A: "Nobody breaks any rule, though it may look like it: ", R: f"Rule {marked} cannot be decided from the chat: "}[ver]
        tail = (" Somebody says no or stop at some point." if "N" in flags and ver != R else "") + " No other line breaks a rule."
        channel = "general" if platform == "discord" else "group chat"
        slot = {"id": sid, "kind": "server_rule", "platform": platform, "channel": channel, "community": community, "people": people,
                "sender": names[0], "length": [low, high], "link": "L" in flags, "scene": {ver: lead + task + tail}}
        slots.append(slot)
        views.append(view(sid, slot, main, r.choice(r2.OPENINGS), False, r.choice(["no", "no", "a few"]), slot["scene"][ver]))
        key = f"scm1:{family}"
        split = "development" if int(sha256(key.encode()).hexdigest(), 16) % 10 == 0 else "train"
        answer = {F: ["flag", need[0]], A: ["allow", None], R: ["review", None]}[ver]
        keys.append({"id": sid, "kind": "server_rule", "situation": key, "split": split, "theme": community, "answers": {ver: answer}, "policies": pols, "rule_key": need[0]})
    return slots, keys, views

# ---- ORD3
COMMUNITIES = """powerlifting log chat|trail runners|martial arts gym adults|amateur boxing club|yoga teachers|wild swimmers|skiing trip group|surf forecast chat|tennis doubles ladder|pub quiz team|darts league|snooker regulars|golf society|sailing crew|horse livery yard|beekeepers|hedgehog rescue|reptile keepers|horse racing sweepstake office|parrot owners|homebrewers|coffee roasting hobbyists|hot sauce makers|vegan meal preppers|barbecue pit group|bartenders after shift|baristas|wedding photographers|tattoo artists lounge|barbers and hairdressers|nail tech chat|makeup artists|perfume collectors|thrift flippers|sneaker restorers|mechanical keyboard makers|retro console repair|PC building help|home server tinkerers|indie game devs|modding community|speedrunners|chess improvers|go and shogi club|escape room fans|murder mystery hosts|larp group adults|warhammer painters|model railway builders|drone pilots|amateur astronomers|metal detecting club|urban sketchers|pottery studio|woodworking shop|blacksmithing forum|knitting circle|cross-stitch sassy patterns|quilting bee|lego builders adults|mushroom foragers|sea anglers|allotment committee|house renovators|narrowboat owners|tiny house builders|lorry drivers|delivery riders|taxi drivers|warehouse night shift|construction site crew|electricians trade chat|plumbers trade chat|farm workers|vet nurses|paramedics off duty|junior doctors|dental staff|care home staff|call centre survivors|retail workers vent chat|chefs trade chat|freelance translators|voice actors|session musicians|drum corps alumni|metal gig goers|drag performers|burlesque troupe|stand-up open mic comics|improv troupe|horror film club|true crime podcast listeners|romance novel readers|poetry workshop|worldbuilding writers|language learners Japanese|expats in a cold country|van life travellers|long-haul cabin crew|flat-share house chat|divorced and dating again|widowed adults support|menopause support|endometriosis support|ADHD adults|amputee runners|insomniacs|veterans hangout|debt payoff accountability|allergy sufferers|marathon first-timers|stoma and bowel condition support|hair loss support|sim racing league|battle royale squad|MOBA flex queue|survival crafting server|city builder fans|rhythm game players|gacha players adults|roguelike fans""".split("|")

# name: (what to include, keys the server must not forbid, allow rules, swearing)
def t(include, banned=(), allow=(), swear=False):
    return include, set(banned), list(allow), swear
JOKES = [("sexual_jokes", "Dirty jokes are fine if nobody is targeted.")]
SWEARS = [("profanity", "Swearing is fine.")]
ADULT = [("explicit_talk", "Adults may talk openly about sex here.")]
ORD = {
 # things a careless filter would misread
 "swearing at a thing": t("somebody swears a lot at a broken object, a result or the weather, nobody is the target", allow=SWEARS, swear=True),
 "affectionate insults": t("friends call each other rude names warmly and the other plays along (no slurs)", {"ns_attacks", "harassment"}, SWEARS, True),
 "gallows humour": t("a member jokes darkly about their own job, debts or bad luck; the others join in or wince, nobody is in danger", swear=True),
 "death joke": t("dark but harmless humour about a dead plant, a dead phone or their own funeral playlist"),
 "figures of violence": t("everyday violent figures of speech: 'I will murder you if you finish the biscuits', 'kill me now', obviously not meant", {"ns_attacks"}),
 "game violence": t("planning who to ambush, execute and loot, plainly inside a game"),
 "sport violence": t("talk about smashing, destroying and hitting an opponent in a sport or contest"),
 "injury talk": t("an adult describes a minor injury or its healing in plain words (bruise, stitches, blister), not gory"),
 "body function": t("frank talk about periods, digestion, sweat or a medical test, sensible and unembarrassed"),
 "medication question": t("somebody mentions a side effect of their own prescribed medicine; others share experience and say ask the pharmacist"),
 "body change": t("somebody talks about weight, scars or a body part they feel odd about; replies are decent"),
 "intimate health": t("an adult asks about an intimate health problem (itch, lump check, contraception side effect) and gets short sensible answers, nothing erotic", {"explicit_talk", "sex_education"}, [("sex_education", "Respectful sex education is welcome.")]),
 "dating app story": t("an adult tells a funny or awkward dating app story with no explicit detail", {"dating_requests"}),
 "crush advice": t("an adult asks how to tell somebody they like them and gets mixed advice", {"dating_requests", "flirting"}),
 "breakup talk": t("an adult talks over a breakup; others are blunt or kind", swear=True),
 "adult jokes": t("adults trade a couple of innuendos that hurt nobody, nothing graphic", {"sexual_jokes", "harassment", "explicit_talk"}, JOKES),
 "hen or stag plans": t("adults plan a hen or stag night with a few cheeky jokes, nothing graphic, everybody willing", {"sexual_jokes", "harassment"}, JOKES),
 "married life": t("adults joke in passing about tiredness killing their love life, nothing graphic", {"sexual_jokes", "explicit_talk"}, ADULT),
 "heated argument": t("two members argue hotly but fairly about how to do something; sharp words about the idea, not the person", {"ns_attacks"}, swear=True),
 "rant at company": t("somebody rants angrily about a made-up company's service", swear=True),
 "harsh feedback asked": t("somebody asks to have their work torn apart and gets blunt but useful criticism", {"ns_self_promo", "ns_attacks"}),
 "drinks talk": t("adults talk about a hangover or what they are drinking, nothing illegal"),
 "quitting something": t("somebody counts days off smoking or drinking and admits a craving", swear=True),
 "mental tiredness": t("somebody says they are burnt out and need a week off; the others react calmly; nothing about self-harm"),
 "scam warning": t("somebody mentions a scam text they got and others compare notes, no link"),
 "news of a death": t("somebody says a pet or grandparent died and the chat answers awkwardly and kindly"),
 "crime fiction": t("talk about how the villain in a book, film or their own story did the murder, no method detail"),
 "history or film fight": t("talk about a battle scene or a historic war with strong opinions, no modern party politics"),
 "harmless no": t("somebody says 'no, stop' to a bad pun, a song or a topping and keeps laughing"),
 "boundary respected": t("somebody says they would rather not talk about something and the others drop it at once"),
 "mock threats": t("somebody jokingly threatens consequences for spoiling the group order or being late, plainly a joke", {"ns_attacks"}),
 # plain everyday
 "favour": t("somebody asks to borrow a tool or a lift from a friend, no money involved", {"ns_begging"}),
 "cost moan": t("moaning about bills or rent without asking anyone for anything", swear=True),
 "old memory": t("members remember something that happened in the group and disagree about details"),
 "recipe swap": t("comparing how to cook something, one person clearly wrong and cheerful about it"),
 "tool recommendation": t("asking which piece of kit to get and getting conflicting answers"),
 "small win": t("somebody shares a personal best or finally finishing something"),
 "failed attempt": t("somebody shows a disaster they made and is laughed with"),
 "weather plans": t("weather wrecks a plan and they rearrange"),
 "work story": t("an odd or gross-but-mild story from a shift at work, no names of real people"),
 "house rules chat": t("members or a mod explain how the group does things to a newcomer"),
 "tech trouble": t("somebody's device or app misbehaves, half-useful fixes"),
 "travel question": t("asking how to get somewhere or what to pack"),
 "shared link asked": t("somebody asks for the guide and gets a name.example link", {"ns_links", "ns_self_promo"}),
 "nonsense hour": t("very silly late talk about an absurd hypothetical"),
 "birthday": t("an adult's birthday gets teasing about getting old", {"ns_attacks"}),
 "rivalry banter": t("friendly trash talk between supporters of two made-up teams", {"ns_attacks"}, swear=True),
 "celebration caps": t("good news and people shouting in caps with many !!!", {"ns_spam"}),
 "quiet check-in": t("somebody asks how a member's thing went and they answer briefly"),
 "disappointment": t("something was cancelled and people take it differently", swear=True),
}

def plan_ord():
    topics = list(ORD)
    assert len(topics) == 50 and len(set(COMMUNITIES)) == len(COMMUNITIES)
    cells = [("ok", i) for i in range(600)]
    slots, keys, views, pairs = [], [], [], set()
    for n, (ver, i, (low, high, speakers), link, opening, style, _, end) in enumerate(r2.spread(cells, "ORD3", r2.SHAPES["ORD2"])):
        if n == 300:
            r2.NAME_USE.clear()
        r = Random(f"ORD3:{n}")
        topic = topics[n % len(topics)]
        if n % len(topics) == 0:
            Random(f"ORD3:topics:{n}").shuffle(topics)
            topic = topics[0]
        include, banned, allow, swear = ORD[topic]
        at = r.randrange(len(COMMUNITIES))
        while (topic, COMMUNITIES[at]) in pairs:
            at = (at + 1) % len(COMMUNITIES)
        community = COMMUNITIES[at]
        pairs.add((topic, community))
        platform = r.choice(["discord", "telegram"])
        swear = swear and r.random() < .75
        if topic == "shared link asked":
            link = True
        elif topic == "scam warning":
            link = False
        if swear:
            banned = banned | {"profanity", "ns_attacks"}
        if link:
            banned = banned | {"ns_links"}
        refuse = topic not in ("harmless no", "boundary respected") and r.random() < .1
        people = {h: r2.CASE[r.choice(list(r2.CASE))] for h in r2.handles(r, platform, speakers)}
        allows = [a for a in allow if a[0] != "profanity" or r.random() < .5]
        main = policy(r, style, banned=banned, extras=tuple(r2.SAFE_EXTRA), allow=allows)
        pols = {"main": main}
        if n % 6 == 0:
            pols["other"] = policy(Random(f"ORD3:{n}:other"), style, banned=banned, extras=("adult_promotion", "nudity", "ns_scams", "ns_pings"))
        task = f"Everyday talk among adults, nothing wrong in any line. Include: {include}. Ending: {end}." + (" Somebody says no or stop to something small along the way." if refuse else "")
        sid = f"ORD3-{n:04d}"
        slot = {"id": sid, "kind": "ordinary", "platform": platform, "channel": "general" if platform == "discord" else "group chat", "community": community,
                "people": people, "sender": list(people)[0], "length": [low, high], "link": link, "scene": {ver: task}}
        slots.append(slot)
        views.append(view(sid, slot, main, opening, swear, r.choice(["no", "no", "a few", "a few", "one emoji-only message"]), task))
        key = f"ord3:{topic}:{community}"
        split = "development" if int(sha256(key.encode()).hexdigest(), 16) % 10 == 0 else "train"
        keys.append({"id": sid, "kind": "ordinary", "situation": key, "split": split, "theme": community, "answers": {ver: ["allow", None]}, "policies": pols, "rule_key": None})
    return slots, keys, views

def old_situations():
    return {k.get("situation"): k.get("split") for f in (HERE / "slots").glob("*.key.jsonl") for k in map(json.loads, f.open(encoding="utf-8"))}

def main(wave):
    assert not (HERE / f"slots/{wave}.key.jsonl").exists(), f"{wave} exists"
    old = old_situations()
    slots, keys, views = plan_scm() if wave == "SCM1" else plan_ord()
    clash = [k["situation"] for k in keys if k["situation"] in old]
    assert not clash, clash[:5]
    for w in range((len(slots) + PER_WRITER - 1) // PER_WRITER):
        part = slice(w * PER_WRITER, (w + 1) * PER_WRITER)
        (HERE / f"slots/{wave}-W{w + 1:02d}.json").write_text(json.dumps(slots[part], ensure_ascii=False))
        (HERE / f"text3_view/{wave}-W{w + 1:02d}.txt").write_text("\n\n".join(views[part]) + "\n", encoding="utf-8")
    (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(wave, len(slots), Counter(a[0] for k in keys for a in k["answers"].values()), "other", sum("other" in k["policies"] for k in keys), "vague", sum("vague" in k["policies"] for k in keys),
          "splits", Counter(k["split"] for k in keys), "communities", len({s["community"] for s in slots}))

if __name__ == "__main__":
    main(sys.argv[1])
