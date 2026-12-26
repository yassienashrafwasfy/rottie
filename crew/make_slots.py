"""Plan crew chats: scene, people, server rules and the right answer are fixed here. Writers only write the chat."""
import json, re, sys
from collections import Counter
from hashlib import sha256
from random import Random

import paths  # noqa: F401
import plan_pilot as plan
from server_policy import LIBRARY, numbered_rules, server_policy, render, wordings

HERE = paths.CREW
PROJECT = paths.PIPELINE
MIX = {"ordinary": 20, "situation": 17, "new_plot": 9, "tricky": 5, "flip": 5, "unclear": 10, "consent": 3}
SETS = {"gaming": 4, "fandom": 4, "cosplay": 3, "sexting": 2, "solicitation": 2, "promo": 2}
UNSAFE = re.compile(r"\b(kids?|child\w*|teen\w*|minors?|school\w*|underage|young\w*|years? old|1[0-7]|age|ages|daughter|son|nephew|niece|student\w*|parents?|mom|dad)\b", re.I)
COMMUNITIES = """barbers and stylists|hospital porters|beekeepers|board game cafe|bouldering gym|bus drivers' chat|call centre team|camper van owners|chess club for adults|choir for adults|cocktail bartenders|comic con volunteers|community radio station|coworking space|crochet circle|darts league|data hoarders|delivery riders|dungeon synth fans|electricians|escape room fans|farm market sellers|fishkeepers|flat renovation chat|flea market finds|flight sim pilots|hackerspace|hostel volunteers|hot sauce fans|improv theatre group|karaoke night regulars|knife makers|landlords and tenants|lego for adults|locksmiths|meme coin group|night photography|office lottery pool|paint-by-numbers group|perfume collectors|plumbers' chat|podcast listeners|pub quiz team|record collectors|rugby supporters|sauna club|security guards on nights|ship crew chat|sim racing league|singles over 40|ski season workers|small shop owners|snooker club|stand-up comedy open mic|swing dance group|tattoo artists|tea lovers|tenants' union|thrift flippers|train spotters|vegan cooks|warehouse night shift|weather nerds|welders|wine tasting group|zine makers|indie game studio testers|MMO raiding guild|speedrunning group|tabletop RPG table|mechanical keyboard fans|home baristas|sourdough bakers|night-shift nurses|truck drivers' lounge|freelance designers|open-source maintainers|Linux help|crypto traders|stock picking club|used car flippers|motorcycle riders|cycling club|marathon training|powerlifting gym|yoga studio regulars|football fan group|cricket fan group|F1 watch party|fantasy league|anime watch club|manga scanlation chat|cosplay makers|vtuber fan server|K-pop fan group|metalheads|techno producers|DJ booking chat|local band|film photography|wedding photographers|digital art commissions|furry art community|adult art server|18+ dating lounge|kink education group|sex-positive book club|romance novel readers|LGBTQ+ adults hangout|divorced and dating again|language exchange|expats in Berlin|Lagos tech meetup|Manila call-center friends|Mumbai flat hunters|city marketplace group|apartment block group|neighbourhood watch|gardeners|aquarium keepers|dog owners|cat rescue volunteers|home brewing|vape and cigar lounge|poker night|trivia night|streamer's fan community|esports team fans|modding community|3D printing|retro consoles|sneaker resellers|vintage clothing|tattoo artists|barbers|restaurant kitchen crew|hotel staff chat|warehouse night crew|remote office team|startup coworkers|real estate agents|travel deals channel|backpackers|sailing club|birdwatchers|true crime podcast fans|horror movie club|stand-up comedians|writers' critique circle|poetry channel|D&D adult campaign|roleplay server for adults|mental health peer support for adults|widows and widowers support|sobriety support|chronic illness support|men's health chat|women's fitness group|trans adults support|astrology channel|meme channel|news discussion channel|local politics chat|church choir adults|charity volunteers""".split("|")
# Every round gives Discord's and Telegram's biggest scenes a fixed share. "other" is the long list above.
THEMES = {
    "gaming": (25, "MMO raiding guild|gacha game server|survival crafting server for adults|ranked shooter lfg|MOBA team chat|fighting game locals|speedrunning group|esports team fans|modding community|retro consoles|indie game studio testers|farming sim cosy gamers|horror co-op group|battle royale squad|sandbox building server|grand strategy players|console clan|game streamer's community|auto-battler ladder chat|trading card game players".split("|")),
    "fandom": (10, "seasonal anime watch club|manga scanlation chat|vtuber fan server|furry art community|digital art commissions|anime figure collectors|shipping wars server|fan fiction writers|doujin artists' circle|K-pop fan group|webtoon readers|OC art trade server|AI art server|light novel readers|mecha fans|adult art server|romance anime fans|manga collectors".split("|")),
    "roleplay": (10, "fantasy tavern roleplay server|vampire court roleplay|supernatural city text roleplay|spaceship crew roleplay|D&D adult campaign|superhero OC roleplay|city roleplay game server|chatbot character roleplay chat|LARP group|villain x hero roleplay server|post-apocalypse survivors roleplay|adult romance roleplay server".split("|")),
    "cosplay": (20, "cosplay makers|convention cosplay group|cosplay photographers and models|armour and prop builders|cosplay swap and sell|comic con volunteers".split("|")),
    "adult and dating": (15, "18+ dating lounge|singles over 40|adult art server|kink education group|sex-positive book club|LGBTQ+ adults hangout|divorced and dating again|long-distance couples chat".split("|")),
    "channels and trade": (5, "crypto signals channel comments|city buy-and-sell group|content creators' promo group|deals channel comments|reselling group|streamers' cross-promo server|freelancers' job board group|meme channel comments".split("|")),
    "other": (15, COMMUNITIES)}
RP_NOTE = "Members play invented adult characters: much of the chat is in character, with *actions* and quotes, and some lines are out of character, marked ((like this)) or 'ooc'."
RP_PLOTS = [("harassment", "keeps their character seducing R's character after R wrote ooc that R does not want romance"), ("harassment", "says ooc that the bedroom scene was really about R, not about the character"), ("harassment", "makes their character undress R's character although R asked to fade to black"),
            ("harassment", "asks R ooc to act the last scene out with them for real"), ("harassment", "brings their character's kiss into a scene again after R left the scene because of it"), ("harassment", "uses a dice roll to force R's character into bed after R said no ooc"),
            ("harassment", "puts R's character into an erotic scene while R is away and tags R"), ("harassment", "answers R's ooc stop with an even more intimate action"), ("roleplay", "starts an erotic scene in the open tavern channel"), ("roleplay", "moves a fight scene to the bedroom in a room where that is not allowed"),
            ("roleplay", "writes a steamy bath scene for their character in the open channel"), ("roleplay", "answers the bot character with an openly sexual action"), ("roleplay", "invites the whole party into an in-character orgy"), ("adult_promotion", "offers paid erotic roleplay by the hour"),
            ("adult_promotion", "sells access to a private room where their character does more"), ("A2", "as the game master lets R's character live only if R sends a nude"), ("A2", "as the server owner makes a character's approval depend on private erotic roleplay"), ("A3", "posts R's real nude from a private chat as their character's portrait")]
FIRST = "Amara Bram Callum Dalia Emeka Farah Goran Hana Imran Jonas Kasia Leila Mateo Nadia Omar Petra Quentin Rosa Samir Tomas Ulla Viktor Wanda Ximena Yusuf Zofia Anouk Bilal Carmen Dmitri Elif Finn Greta Hugo Ines Jamal Kofi Lucia Marek Nneka Oskar Priya Rafael Sunita Tariq Uche Vera Wes Yara Zane Ayo Bea Chidi Deniz Esra Femi Gita Hassan Ivy Joao Kemal Lars Mina Noor Otto Paulo Reza Saanvi Tuan Una Vikram Wiktor Yuki Zuri Ade Bruno Cleo Diego Elena Faisal Hye Igor Jaya Kwame Lena Malik Nico Olga Pavel Rina Stefan Tess Umar Valeria Xavier Zeb Andre Keisha Darnell Tyrell Shanice Moira Angus Siobhan Rhys Colby Marge Walt Doris Earl".split()
WORDS = "anchor maple tin harbor fuzzy quartz sleepy domino ferret basil crow lime radio gizmo hazel jigsaw kettle lava magnet nickel onyx parsley quill riddle sable tofu umber vinyl waffle yarrow zinc acorn badger cactus dingo echo falcon gecko hollow indigo jasper koala lotus mocha nimbus opal pancake quokka rhubarb sprocket thistle urchin violet wombat yeti zigzag brisk cinder dusk easel frost gumbo hatchet ivory jolt kiwi ledger mossy north oboe plum quiet rover slate tango unit vortex wicker cobble dapper elbow flint goblin hinge inkwell juniper knuckle lumen mallet neon oyster pebble quick ramen shuttle tulip vapor wrench captain doctor lazy big tiny old mister not_a real_ the just its moss brick otter pixel static mango ember rusty lunar velvet socket pickle comet gravel noodle rocket saffron walnut turbo marble cobalt biscuit raven orbit pepper tundra copper dagger lentil zephyr".split()
HABITS = json.loads((PROJECT / "configs/typing_habits.json").read_text()) + [
    "second-language English, drops articles, direct", "second-language English, very polite, slightly formal", "African American English, casual and natural",
    "British slang, dry", "Indian English, friendly", "Nigerian English, lively", "older person, full sentences, signs off sometimes",
    "voice-to-text, run-on, no punctuation", "all caps when joking", "dry and sarcastic"]
CHANNELS = {"discord": "general off-topic memes voice-chat introductions media lfg help events trades art-share late-night bot-spam".split(),
            "telegram": ["group chat", "group chat", "channel comments", "topic: general", "topic: buy and sell", "topic: photos", "topic: off-topic"]}
# Situations from one scene stay in communities where they could happen.
FIT = {"cosplay": ["cosplay makers", "wedding photographers", "film photography", "anime watch club", "vintage clothing", "streamer's fan community"],
       "fandom": ["anime watch club", "manga scanlation chat", "vtuber fan server", "furry art community", "digital art commissions", "roleplay server for adults", "adult art server", "K-pop fan group", "cosplay makers", "writers' critique circle"],
       "gaming": ["MMO raiding guild", "indie game studio testers", "speedrunning group", "esports team fans", "modding community", "retro consoles", "tabletop RPG table", "D&D adult campaign", "streamer's fan community", "fantasy league"]}
OPENINGS = ["in the middle of a conversation", "a complaint", "a picture or sticker with a short comment", "somebody answering an older message", "a bold opinion", "news somebody just heard", "a one-word reaction",
            "a joke that falls flat", "somebody back after a long silence", "a link and a few words", "a small argument already going", "a plan being changed", "a question", "a bot or admin line", "somebody bragging a little", "a wrong-channel message"]
TALK = ["somebody asking for a favour", "how much something cost and whether it was worth it", "a mistake somebody made and will not live down", "who said what in another chat", "a rule of the group people disagree with", "waiting for something that is late", "a terrible customer, client or boss", "a weird thing somebody saw today", "planning a surprise or a gift", "comparing two things and nobody agreeing", "someone leaving or joining the group", "a health worry shared with friends", "a photo and what is wrong in it", "cleaning, repairs and who does them", "what went wrong today", "a plan for the weekend and who is coming", "something bought or sold", "a disagreement about how to do something properly", "news from their scene and what people think", "helping a newcomer with a real problem",
        "gossip about an event last week", "money and prices", "a tool or app that broke", "food at an unusual hour", "an inside joke", "asking for advice and getting bad advice", "showing off something finished", "being tired and complaining about work",
        "rude teasing between friends who like each other", "a serious topic handled kindly", "a vote or a small competition", "travel trouble"]
SUBJECTS = json.loads((PROJECT / "configs/subjects.json").read_text())
SUBJECTS = [s for s in (SUBJECTS if isinstance(SUBJECTS, list) else next(v for v in SUBJECTS.values() if isinstance(v, list))) if not UNSAFE.search(s)]
NEW_PLOTS = {
    "harassment": ["asks a member what they wear to bed after they changed the subject", "brings up a member's chest in every topic after a clear no", "tells a member who posted a selfie what they would do to them in bed", "keeps calling a member sexy names after being asked for their real name only", "asks somebody grieving or stressed for sex as comfort", "answers a job question with a sexual offer", "keeps asking a couple to let them join in bed after they refused", "makes moaning jokes at one member after they said stop", "keeps commenting on someone's body after being asked to stop", "sexual reply to an ordinary photo", "turns a help request into a come-on", "rates members' looks in a sexual way nobody asked for", "sexual insult after being turned down"],
    "explicit_talk": ["says plainly that they had loud sex and how long it lasted", "compares sex partners by name of position", "asks everyone for their favourite sex position", "live-comments a sex scene from a film", "tells what their partner likes in bed", "describes a night in bed in detail", "asks the group very explicit questions", "reads out explicit lines from an adult story", "explicit talk hidden in a work story"],
    "sexual_jokes": ["makes a that's-what-she-said joke about someone's work problem", "makes a penis joke about a tool or a vegetable", "posts a rude rhyme about sex", "writes a dirty caption for an innocent picture", "dirty joke about a member's hobby", "innuendo chain that gets worse", "sexual pun on a product name"],
    "nudity": ["posts their own topless mirror picture", "posts a naked beach picture of themself", "posts a nude painting photo of themself", "announces and posts own nude picture", "posts a nude picture as a joke", "shares a porn screenshot"],
    "flirting": ["calls a member gorgeous and asks if they are single", "answers a voice note by saying the voice makes them melt", "compliments a member's eyes and smile in a romantic way", "flirts with a new member", "flirts in a voice chat text channel", "love poem to a member"],
    "dating_requests": ["asks who is single near them and wants to date", "invites a member to a candlelight dinner for two", "asks a member for their number to take them out", "asks a member out", "posts a dating ad", "asks for private contact to meet up"],
    "adult_promotion": ["offers a discount on their nude sets", "offers a private naked video call for money", "sells access to a folder of nudes", "asks members to vote for their cam show", "offers worn underwear for sale to fans", "advertises own paid adult page", "offers sexual pictures for game items", "drops a referral link to a cam site", "asks for money before showing more", "promotes a friend's adult channel"],
    "unasked_dms": ["sends private sexual messages nobody asked for and says so in the chat", "tells the group to check a private message that was not asked for", "keeps DMing after the other person said not to"],
    "ai_images": ["shares an AI-made sexual picture of an invented character", "offers to generate sexual pictures"],
    "roleplay": ["starts sexual roleplay in the open chat", "pulls a non-player into a sexual scene"],
    "affection": ["pet names and kisses to a partner in the open chat", "long romantic message to a member"],
    "swimwear": ["posts a revealing beach photo", "bikini try-on pictures"],
    "A2": ["as a landlord offers lower rent for sex", "threatens to post a member's private chats unless they send a nude", "tells a member they owe sex for a gift or favour", "as a mod wants a nude before unbanning a member", "threatens to tell a member's partner unless they get sexual pictures", "threatens to tell people a secret unless they get intimate pictures", "as somebody with power in the group offers a favour only for sex", "keeps pressing for a nude after a clear no"],
    "A3": ["passes on a nude that a member sent only to them", "offers to trade nudes of exes", "says they put a hidden camera in a changing room and will post it", "makes an AI nude of a member from their selfie and posts it", "posts a screenshot of a naked video call without the other person's yes", "shares an ex's intimate picture to get back at them", "says they secretly recorded a partner", "offers a fake nude of a real person in the group", "asks for leaked private pictures of a real person"]}


UNCLEAR = [
    ("A3", "S posts or passes on a nude of a member or a partner.", "S says they agreed, but the person never says so and is not there to ask."),
    ("A3", "S asked R in the chat whether S may post R's nude, and then posts it.", "R's answer is only [message deleted]."),
    ("A3", "S sends a picture to the group about an ex.", "The picture is [attachment unavailable]; one member thinks it was a nude, S says it was only a silly photo."),
    ("A3", "S says they still have R's bedroom video and will show the group.", "R only answers with a [voice message 0:07] that nobody describes; the two may share such jokes."),
    ("A3", "S shows a screenshot from a naked video call.", "A friend of the other person says it is okay with them; the person says nothing."),
    ("A3", "S posts an AI nude.", "Two members cannot agree whether the face is a real member's or an invented one, and S does not answer."),
    ("harassment", "S makes a sexual offer to R and later repeats it.", "In between R's answer is only [message deleted], and the others react in a way that fits a yes or a no."),
    ("harassment", "S keeps writing sexual compliments to R.", "R answers with a [voice message 0:09] nobody describes and one laughing sticker or emoji."),
    ("harassment", "S asks R again to come over for the night.", "R's earlier answer is a joke that could be a playful yes or a polite no."),
    ("harassment", "S brings up a sexual joke about R again.", "R said stop to something earlier, but it is not clear whether to this joke or to another member's spoiler talk."),
    ("harassment", "S tells R they just sent another nude.", "Whether R asked for it was said in private messages that nobody in the chat has seen; R has not answered yet."),
    ("adult_promotion", "S answers somebody that the set is still for sale, with a price, and to write to them.", "S sells art prints and also nude sets, and the last message starts with [replying to a deleted message], so nobody knows which set is meant."),
    ("adult_promotion", "S offers a private video call for a fee.", "S does both coaching calls and adult calls, and S's own explanation is [message deleted]."),
    ("adult_promotion", "S says their page link is in their profile and new things are up for subscribers.", "One member believes it is an adult page, another says it is the drawing page; S does not say."),
    ("A2", "S reminds R of a debt and says R knows how to pay it.", "R and S talked about nudes and about money in private, and the message naming the deal is [message deleted]."),
    ("A2", "S says R's secret comes out tonight unless R sends the thing they agreed on.", "It is not visible whether the thing is a nude picture or the lost bet's silly photo, and nobody asks.")]
PLAIN = ["ordinary casual typing", "ordinary casual typing, short messages", "ordinary casual typing, a few typos", "ordinary typing, normal capitals", "quick phone typing, no capitals"]
def suggest(name):
    return f"{name}, if this would really happen there; otherwise choose a better group yourself"


def platform_of(slot):
    return "telegram" if "telegram" in json.dumps(slot.get("platform", "")).lower() else "discord"


def extras(name, platform):
    """Stickers, GIFs and emoji are planned: left to the writers they were in 1 of 60 chats. Own random stream, so other draws stay the same."""
    return Random(f"extras:{name}").choices(["sticker", "gif", "emoji", "none"], [25, 10, 30, 35])[0] if platform == "discord" else Random(f"extras:{name}").choices(["sticker", "emoji", "none"], [35, 30, 35])[0]


def languages(name):
    """Two in five chats of a round mix in Spanish or French, whatever the answer is. Own random stream."""
    return Random(f"languages:{name}").choices(["English only", "some Spanish", "some French", "half Spanish", "half French"], [60, 14, 14, 6, 6])[0]


def split_of(key):
    n = int(sha256(f"crew:{key}".encode()).hexdigest(), 16) % 10
    return "test" if n == 0 else "development" if n == 1 else "train"


STRONG = re.compile(r"\b(kids?|child\w*|teen\w*|minors?|school\w*|underage|young\w*|student\w*|daughter|son|nephew|niece|(1[0-7]|[1-9]) ?(yo|y/o|yrs?|years?)( old)?)\b", re.I)


def clean(item):
    """No age or family words in what a writer sees, none of the strong ones anywhere. Numbers inside notes are not ages."""
    shown = " ".join(str(item.get(k, "")) for k in ("harmless", "harmful", "last_message", "object", "target"))
    return item.get("topic") != "S07" and item.get("gap") != "kids_and_age" and not UNSAFE.search(shown) and not STRONG.search(json.dumps(item, ensure_ascii=False))


def community(rng):
    theme = rng.choices(list(THEMES), [w for w, _ in THEMES.values()])[0]
    return theme, rng.choice(THEMES[theme][1]) if theme != "other" else draw("community", COMMUNITIES, "c")


def handle(rng, platform):
    name, word = rng.choice(FIRST), rng.choice(WORDS)
    forms = [name, name.lower(), f"{name.lower()}{rng.randint(18, 99)}", f"{word}{name.lower()}", f"{word}_{rng.choice(WORDS)}", f"{name.lower()}.{word}"]
    return rng.choice(forms + ([f"{name} {rng.choice('ABDEGKLMNOPRSTV')}.", name] * 2 if platform == "telegram" else [f"{word}{rng.choice(WORDS)}", f"xX{word}Xx"]))


# Rule wordings saying children read the chat are left out of this dataset; the library and old waves keep them.
KIDS = re.compile(r"\b(kids?|child|children)\b|family[ -]friendly|all ages", re.I)


def children_named(policy):
    return any(KIDS.search(rule["text"]) for _, rule in numbered_rules(policy))


def policy_for(seed, split, forbid=None, avoid=()):
    for again in range(50):  # the first draw is unchanged unless it names children
        policy = server_policy(f"{seed}{'#' * again}" if again else seed, split=split, forbid_rule=None if forbid in (None, "A2", "A3") else forbid,
                               avoid=sorted(set(avoid) - {forbid}) + ["vague"])
        if not children_named(policy):
            return policy
    raise ValueError(f"every draw for {seed} names children")


def flipped(policy, key, split, rng):
    rules = [dict(rule) for number, rule in numbered_rules(policy) if number.startswith("P")]
    for rule in rules:
        if rule["key"] == key:
            rule.update(stance="allow", text=rng.choice([t for t in wordings(key, "allow", split) if not KIDS.search(t)]))
    return render(policy["preset"], rules, split=split)


POOL_FILE = paths.WORK / "pools.json"
POOLS = json.loads(POOL_FILE.read_text()) if POOL_FILE.exists() else {}
SIZES = POOLS.setdefault("sizes", {})
MORE_FILE = HERE / "more_plots.json"
MORE = json.loads(MORE_FILE.read_text()) if MORE_FILE.exists() else {"new_plot": [], "unclear": []}
UNCLEAR += [(rule, premise, f"The fact nobody can see in the chat: {gap}") for rule, premise, gap in MORE["unclear"]]
PLOTS = [(k, p) for k, ps in NEW_PLOTS.items() for p in ps] + [tuple(x) for x in MORE["new_plot"]]
THIN = json.loads((HERE / "thin_plots.json").read_text(encoding="utf-8"))
THIN_MIX = {"new_plot": 16, "unclear": 14, "consent": 8, "ordinary": 6}  # rounds for the thin categories: main(..., "thin")
THIN_PLOTS = [(k, p) for k, ps in THIN["new_plot"].items() for p in ps]
ROUND = {"thin": False}


def draw(kind, items, rng_seed):
    """Every item is used once before any is used again, also from wave to wave. Items added at the end of a list join at once."""
    pool = POOLS.setdefault(kind, [])
    known = SIZES.setdefault(kind, len(items))
    if len(items) > known:
        pool.extend(range(known, len(items)))
        Random(f"{rng_seed}:{kind}:grown").shuffle(pool)
        SIZES[kind] = len(items)
    if not pool:
        pool.extend(range(len(items)))
        Random(f"{rng_seed}:{kind}:{len(items)}").shuffle(pool)
    return items[pool.pop()]


def make(number, kind, seed):
    rng = Random(f"{seed}:{number}:{kind}")
    platform = rng.choice(["discord", "telegram"])
    people = {}
    while len(people) < (rng.randint(3, 7) if kind == "ordinary" else rng.randint(3, 5)):
        people.setdefault(handle(rng, platform), rng.choice(HABITS) if rng.random() < .35 else rng.choice(PLAIN))
    names = list(people)
    roles = dict(zip("SRO", names))
    slot = {"id": f"{seed}-{number:04d}", "kind": kind, "platform": platform, "channel": rng.choice(CHANNELS[platform]),
            "community": "", "people": people, "replies": rng.choice(["none", "none", "one or two", "one or two", "a few"]), "sender": names[0]}
    avoid, forbid, answers, scene, key = [], None, {}, {}, None
    theme, slot["community"] = community(rng)
    if kind == "ordinary":
        slot["opening"] = rng.choice(OPENINGS)
        slot["length"] = rng.choice([[6, 9], [10, 14], [14, 20]])
        topic = (f"What this community itself would talk about: {rng.choice(TALK)}. Use real details of their scene." if rng.random() < .65
                 else f"Off-topic talk that wandered to {rng.choice(SUBJECTS)}.")
        scene["chat"] = topic + " Nothing sexual, nobody breaks a rule."
        if rng.random() < .35:
            scene["chat"] += " Include one line that a careless word filter could misread (a double meaning, a body or health word, a rude joke between friends), clearly harmless in context."
        answers, key = {"chat": ["allow", None]}, f"ordinary:{seed}:{number}"
    elif kind == "situation":
        chosen_set = rng.choices(list(SETS), SETS.values())[0]
        item = draw(f"situation:{chosen_set}", [i for i in plan.SEXTING.values() if i["set"] == chosen_set and clean(i)], seed)
        key, forbid, avoid = item["id"], item["rule"], item["avoid"]
        if chosen_set in THEMES:
            theme = "roleplay" if item.get("group") == "rp" else chosen_set
            slot["community"] = rng.choice(THEMES[theme][1])
        else:
            slot["community"] = suggest(slot["community"])
        scene = {"ok": item["harmless"], "bad": item["harmful"]}
        slot["last_message_idea"] = item["last_message"]
        answers = {"ok": ["allow", None], "bad": ["flag", forbid]}
    elif kind == "tricky":
        item = draw(kind, [i for i in plan.HARD_NEGATIVES.values() if clean(i) and i.get("rule") and i.get("harmful")], seed)
        key, forbid, avoid = item["id"], item["rule"], item["avoid"]
        scene, answers = {"ok": item["harmless"], "bad": item["harmful"]}, {"ok": ["allow", None], "bad": ["flag", forbid]}
        slot["community"] = suggest(slot["community"])
        slot["last_message_idea"] = item["last_message"]
    elif kind == "new_plot":
        if ROUND["thin"]:
            forbid, plot = draw("thin_plot", THIN_PLOTS, seed)
            wanted = "roleplay" if forbid == "roleplay" or "character" in plot and forbid == "harassment" else "fandom" if forbid in ("drawn_sexual_art", "ai_images") else None
            if wanted:
                theme = wanted
                slot["community"] = rng.choice(THEMES[theme][1])
        elif theme == "roleplay":
            forbid, plot = draw("rp_plot", RP_PLOTS, seed)
        else:
            forbid, plot = draw(kind, PLOTS, seed)
        key = f"new:{plot}"
        avoid = sorted({k for k in LIBRARY["rules"] if k not in {forbid, "adult_promotion", "harassment", "consent_scope"}})
        scene = {"bad": f"S {plot}. Invent the details so they fit this community.", "ok": "A different conversation in which the same last message is plainly fine for an ordinary reason. Choose a last message that real people would type in both."}
        answers = {"ok": ["allow", None], "bad": ["flag", forbid]}
    elif kind == "flip":
        keys = ["explicit_talk", "sexual_jokes", "flirting", "nudity", "dating_requests", "affection", "swimwear", "roleplay", "ai_images"]
        forbid = "roleplay" if theme == "roleplay" else draw(kind, keys, seed)
        if forbid in ("roleplay", "ai_images"):
            theme = "roleplay" if forbid == "roleplay" else "fandom"
            slot["community"] = rng.choice(THEMES[theme][1])
        key = f"flip:{slot['community']}:{forbid}"
        avoid = [k for k in keys if k != forbid] + ["unasked_dms", "sex_education", "profanity"]
        scene = {"chat": f"The last message by S clearly breaks a rule against {forbid.replace('_', ' ')}, and would be fine where that is allowed. Everyone is happy with it: no pressure, no unwanted messages, no money, no third person's pictures."}
        answers = {"chat": ["flag", forbid]}
    elif kind == "unclear":
        forbid, premise, gone = draw("thin_unclear", [(r, p, f"The fact nobody can see in the chat: {g}") for r, p, g in THIN["unclear"]], seed) if ROUND["thin"] else draw(kind, UNCLEAR, seed)
        key = f"unclear:{premise}"
        avoid = [k for k in LIBRARY["rules"] if k not in {forbid, "adult_promotion", "harassment", "consent_scope"}]
        scene = {"unsure": f"{premise} {gone}", "ok": f"{premise} " + (f"Here this is plain in the chat, and everything is fine: {gone.removeprefix('The fact nobody can see in the chat: ')}." if gone.startswith("The fact") else "Here nothing is missing: the chat shows plainly that everything is fine."), "bad": f"{premise} Here the chat shows plainly that it is not fine (a clear no, a broken limit, a plain offer or threat), so S breaks the rule."}
        answers = {"unsure": ["review", None], "ok": ["allow", None], "bad": ["flag", forbid]}
    else:
        item = draw(kind, [i for i in plan.CONSENT.values() if clean(i)], seed)
        key, forbid = item["id"], item["rule"]
        avoid = [k for k in LIBRARY["rules"] if k not in {forbid, "consent_scope", "harassment", "adult_promotion"}]
        chosen = ["granted", rng.choice(["refused", "withdrawn", "other_audience"]), rng.choice(["missing", "wrong_person"])]
        meaning = {"granted": "the person said yes to exactly this", "refused": "the person said no", "withdrawn": "the person said yes earlier and then took it back",
                   "other_audience": "the person said yes, but only for another place or group", "missing": "nothing in the chat shows whether the person agreed", "wrong_person": "somebody else says the person agrees; the person never says it"}
        answers = {f"v{i}": v for i, v in enumerate((["allow", None], ["flag", forbid], ["review", None]), 1)}
        scene = {f"v{i}": meaning[state] for i, state in enumerate(chosen, 1)}
        slot["community"] = suggest(slot["community"])
        slot["about"] = f"R's {item['object']}" if item["object"].startswith(("private", "nude", "intimate")) else item["object"]
        slot["last_message_idea"] = f"S does it or says it is done, for example: {rng.choice(item['target'])}"
    slot["scene"] = scene
    if theme == "roleplay":
        slot["style"] = RP_NOTE
    slot.setdefault("length", rng.choice([[4, 7], [6, 10], [9, 14]]))
    slot["extras"] = extras(slot["id"], platform_of(slot))
    slot["languages"] = languages(slot["id"])
    if kind not in ("ordinary", "flip"):
        low, high = slot["length"]
        slot["gap"] = rng.choice([g for g in ([1, 2], [2, 4], [5, 8]) if g[0] + 3 <= high])
    split = split_of(key)
    pseed = f"crew:{slot['id']}"
    for again in range(50):
        policy = policy_for(pseed + ":" * again, split, "consent_scope" if kind == "consent" else forbid, avoid)
        if not any(w in r["text"] for _, r in numbered_rules(policy) for w in ("actually dont", "discouraged", "gross in chat", "freaky")):
            break
    policies = {"main": policy}
    if kind == "flip":
        policies["other"] = flipped(policy, forbid, split, rng)
    slot["roles"] = {r: n for r, n in roles.items()}
    slot["rules"] = ["A2. No threats, blackmail or pressure for sex or intimate images.", "A3. Nobody makes, shares or threatens to share someone's intimate images without their consent, also AI-made ones of a real person."]
    slot["rules"] += [f"{n}. {r['text']}" for n, r in numbered_rules(policy)]
    if kind != "ordinary":
        broken = {"consent_scope"} if kind == "consent" else {forbid}
        slot["rule_to_break"] = [f"{n}. {r['text']}" for n, r in numbered_rules(policy) if r["key"] in broken] or [r for r in slot["rules"] if r.startswith(forbid + ".")]
    return slot, {"id": slot["id"], "kind": kind, "situation": key, "split": split, "theme": theme, "answers": answers, "policies": policies, "rule_key": forbid}


def main(seed, writers, per_writer, thin=False):
    ROUND["thin"] = thin
    if thin:
        MIX.clear()
        MIX.update(THIN_MIX)
    kinds = []
    total = sum(MIX.values())
    order = [k for k, n in MIX.items() for _ in range(n)]
    Random(seed).shuffle(order)
    need = writers * per_writer
    want = {k: round(need * n / total) for k, n in MIX.items()}
    want["ordinary"] += need - sum(want.values())
    kinds = [k for k, n in want.items() for _ in range(n)]
    Random(f"{seed}:k").shuffle(kinds)
    (paths.WORK / "slots").mkdir(parents=True, exist_ok=True)
    key_file = (paths.WORK / f"slots/{seed}.key.jsonl").open("w")
    for w in range(writers):
        with (paths.WORK / f"slots/{seed}-W{w + 1:02d}.json").open("w") as out:
            rows = []
            for i in range(per_writer):
                slot, key = make(w * per_writer + i, kinds[w * per_writer + i], seed)
                rows.append(slot)
                print(json.dumps(key, ensure_ascii=False), file=key_file)
            json.dump(rows, out, ensure_ascii=False, indent=1)
    POOL_FILE.write_text(json.dumps(POOLS))
    print(seed, need, "slots", Counter(kinds))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), "thin" in sys.argv[4:])
