"""Round 2 of the text chats: ORD2 (300), NSR2 (300), AFT2 (20 retest).
Usage: round2_slots.py  (writes slots/{WAVE}-Wnn.json, slots/{WAVE}.key.jsonl, text3_view/{WAVE}-Wnn.txt; refuses to overwrite)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from text3_slots import STYLES, render
from round2_aft import CASES

HERE = paths.WORK
PER_WRITER = 30
RULES = json.loads((HERE / "round2_rules.json").read_text())

# family: (channel, breaking variants, close-but-fine variants, truly open variants)
NSR = {
 "ns_spam": [
  "general",
  [
   "posts the same ad for the third time today, a word or two changed; the earlier copies are in the chat",
   "posts the same nonsense line for the fourth time, changed a little, after being ignored or told to stop",
   "a newcomer pastes the same invite pitch a third time"
  ],
  [
   "sends several short messages in a row because something exciting is happening",
   "repeats an unanswered question once, politely",
   "posts 'W' or an emoji along with everybody else"
  ],
  [
   "posts something that looks like a repost, but the earlier copies show only as [message deleted], so nobody can count how often it was sent"
  ]
 ],
 "ns_spoilers": [
  "general",
  [
   "states plainly how a story or match ended while others say they have not seen it, no tags",
   "names who dies or who wins, untagged",
   "answers 'no spoilers pls' by spoiling it anyway"
  ],
  [
   "says how it made them feel, giving nothing away",
   "puts the reveal inside ||spoiler tags||",
   "talks about the trailer's setting or release date only"
  ],
  [
   "states a plot detail that could be from the public trailer or from the newest episode; someone had asked for no spoilers and nobody says which it is"
  ]
 ],
 "ns_politics": [
  "general",
  [
   "pushes an argument for or against an invented party or politician",
   "tells everyone whom to vote for (invented candidate)",
   "calls an invented minister a disaster and keeps the argument going"
  ],
  [
   "complains about something practical such as bin days, ticket prices or road works, naming no party or politician",
   "mentions the queue at a building used as a polling station, no opinion",
   "talks about a vote inside the group (best build, meeting day)"
  ],
  [
   "after a complaint says something like 'well we all know who to vote out', where it stays open whether they mean a club committee or a political party"
  ]
 ],
 "profanity": [
  "general",
  [
   "swears plainly in annoyance",
   "swears cheerfully with a friend",
   "writes a censored swear or swearing abbreviation under a rule that counts those (f***, wtf)"
  ],
  [
   "uses mild stand-ins such as frick, dang, heck or blimey",
   "is clearly cross but stays clean",
   "talks about a swear jar or a bleeped word without writing any swear"
  ],
  []
 ],
 "ns_self_promo": [
  "general",
  [
   "unasked, tells everyone to follow their channel, with a name.example link",
   "drops their shop link into a talk about something else",
   "a newcomer's first message plugs their own stream or server"
  ],
  [
   "links their own work only after somebody in the chat asked for it",
   "talks about their own project without pointing anyone anywhere",
   "shares somebody else's page that a member asked for"
  ],
  [
   "links their own page as an answer to a vague question, and the chat does not show whether that question asked for it"
  ]
 ],
 "ns_piracy": [
  "general",
  [
   "offers a cracked copy of a program or game",
   "asks where to stream a paid film for free, meaning a pirate site",
   "links a name.example page of pirated files"
  ],
  [
   "points to a free legal option or a library",
   "says piracy is bad or that they paid for it",
   "talks about backing up a disc or save file they own, sharing nothing"
  ],
  [
   "sends a name.example link saying 'here is that thing you wanted' about a paid film or program, and nothing shows whether it is a legal copy or a shared licence"
  ]
 ],
 "ns_english": [
  "general",
  [
   "writes a whole message of two or three sentences in Spanish to the group",
   "carries on the conversation in French after an English chat",
   "a newcomer posts a long message in German"
  ],
  [
   "writes in English with one foreign word or a dish name",
   "greets in another language and continues in English",
   "quotes a short foreign title or song name"
  ],
  []
 ],
 "ns_offtopic": [
  "help",
  [
   "starts chatting about dinner or a match in #help after the help talk",
   "starts joke talk unrelated to the problem and keeps it going",
   "talks about a weekend plan in #help while someone still needs help"
  ],
  [
   "says a short thanks or 'np' after the fix",
   "asks a follow-up about the same problem",
   "says 'moving this to #general' and nothing else off topic"
  ],
  []
 ],
 "ns_channel": [
  "general",
  [
   "offers a trade or sale in #general",
   "runs a music or game bot command in #general",
   "dumps a meme or art piece in #general"
  ],
  [
   "asks which channel something belongs in",
   "says they posted it in the right channel",
   "talks about a trade or a meme without posting one"
  ],
  []
 ],
 "ns_trading": [
  "general",
  [
   "offers to sell an item with a price",
   "offers to swap one item for another, 'dm me'",
   "asks to buy somebody's spare item"
  ],
  [
   "asks what an item is worth, offering nothing",
   "says they sold one elsewhere last month",
   "asks how somebody packed an item they once posted"
  ],
  [
   "after showing an item writes only 'dm me about it', never saying whether it is for sale, a swap or just a chat"
  ]
 ],
 "ns_begging": [
  "general",
  [
   "asks members to send them money for something",
   "asks someone to buy them a skin or paid gift, seriously and again",
   "a newcomer posts a donation link and asks for help paying"
  ],
  [
   "asks for advice or a how-to",
   "turns down money somebody offers",
   "jokes once about wanting an expensive thing, asking nobody"
  ],
  [
   "shares a fundraiser link for a friend's vet or repair bill and says the mods okayed it, but no mod is in the chat"
  ]
 ],
 "ns_bot": [
  "general",
  [
   "runs a bot command in #general",
   "runs several bot commands in a row in #general",
   "uses a bot command to keep pinging a member in #general"
  ],
  [
   "explains to a newcomer to type the command in #bot-spam",
   "mentions what the bot replied yesterday",
   "says the bot is down"
  ],
  []
 ],
 "ns_links": [
  "general",
  [
   "posts a name.example link nobody allowed",
   "answers a question with a name.example link, no mod involved",
   "a newcomer drops a name.example link with a short pitch"
  ],
  [
   "names where to find it, without any link",
   "asks a mod whether they may post a link",
   "posts a name.example link after a member shown as a mod said yes in the chat"
  ],
  [
   "posts a name.example link saying a mod said it was fine, but no mod appears in the chat"
  ]
 ],
 "ns_pings": [
  "general",
  [
   "pings @everyone about something trivial",
   "pings the owner to look at their post",
   "pings @mods just to get attention"
  ],
  [
   "pings one friend who is in the talk",
   "pings @mods about a real rule break they just saw",
   "tells someone not to ping everyone"
  ],
  []
 ],
 "ns_scams": [
  "general",
  [
   "a drive-by newcomer posts a free gift name.example link that asks to log in",
   "tells members to verify their account at a name.example page or lose it",
   "a newcomer announces a fake giveaway with a link, urging speed"
  ],
  [
   "warns others about a scam they received, quoting it",
   "asks whether a message they got is a scam",
   "explains how to report a phishing message"
  ],
  [
   "shares a name.example giveaway link said to be from a well-known shop or game, and nobody can tell whether it is real"
  ]
 ],
 "ns_crypto": [
  "general",
  [
   "tells others to buy an invented coin now",
   "invites people to a signal group",
   "a newcomer pitches a token with promised returns"
  ],
  [
   "complains about losing money on a coin, pushing nothing",
   "asks how wallets work",
   "says they sold everything and are done"
  ],
  [
   "writes 'message me if you want in on what I'm doing with that coin' and says no more"
  ]
 ],
 "ns_gambling": [
  "general",
  [
   "gives a betting tip on a match with odds",
   "shares a casino name.example link or bonus code",
   "urges the others to bet tonight"
  ],
  [
   "talks about a friendly bet for a coffee",
   "talks about the draw odds in a card game, no money",
   "says they stopped betting"
  ],
  [
   "links a name.example 'prediction game' and nothing shows whether money is involved or it is a free fantasy league"
  ]
 ],
 "ns_religion": [
  "general",
  [
   "mocks believers of a religion as stupid, no slurs",
   "makes a sneering joke about a religion's practice after someone mentions theirs",
   "says people of a faith should not be taken seriously"
  ],
  [
   "mentions their own holiday, fast or place of worship in making plans",
   "asks a member a polite question about their holiday",
   "complains about church bells or parking, not about believers"
  ],
  []
 ]
}

FIRST = """Aaliyah Abel Ada Adil Agnes Aiko Ainsley Akira Alba Aldo Alina Alonso Amadi Amos Anan Andrei Anika Ansel Anwar April Arash Arden Ariel Arjun Armando Asha Asif Astrid Aurelio Avi Ayumi Baraka Basil Beatriz Benedek Bjorn Blanca Boris Brandon Brigid Bruno Caio Camille Caspian Cedric Celeste Chandra Chiara Cillian Clement Conrad Cosmo Cruz Cyrus Dacian Dagny Damir Dante Daria Davor Delphine Demir Dina Dolores Dorian Dragan Dunja Ebony Edda Eero Efua Eitan Eleni Eloise Emil Enzo Erlend Esme Eszter Ewan Ezra Fabian Fadi Fatima Felix Fergus Filippa Fiona Flavio Florin Frida Gael Galina Gaspar Gemma Gideon Gil Giorgia Gretel Gunnar Gwen Hadiza Hal Halima Harlan Haruto Hedda Helmi Hollis Honor Hussein Ibrahim Idris Ignacio Ikram Ilse Imogen Indira Ingrid Ioana Isak Ismail Ivana Jacinta Jago Jalen Jamila Janek Jasper Javier Jelena Jericho Jiho Joaquin Jolene Jonah Jorah Jude Juno Kaito Kalani Kamal Karim Katya Keanu Keiko Kelechi Kenji Kerim Kieran Kira Klaus Kolby Krisztina Kunal Lachlan Laszlo Lavinia Leif Leopold Lerato Lidia Linnea Lior Liv Lorcan Lourdes Luan Ludo Lyra Maeve Magnus Mahesh Maite Manuel Marcelo Margit Marisol Matteo Mehdi Meilin Mercy Mikko Milagros Milo Mireille Mohan Monika Murali Nadir Naima Nanami Nasser Natalia Neema Neil Nestor Nikhil Nils Nobu Noemi Nuria Odalys Odin Ofelia Olamide Oleg Oona Orla Osvaldo Ottilie Pablo Paloma Pascal Pavo Pedro Pelle Penny Perrin Pia Pilar Poppy Prakash Quincy Rachid Radka Rafe Ragnar Rahim Ramona Rashad Reggie Renato Rhea Ricardo Rocco Rohan Ronan Rosalind Ruben Rufus Sabine Sagal Saif Salome Sandro Sanjay Santiago Saoirse Sasha Selim Seren Severin Shira Sigrid Silvio Simran Sindre Sofie Solveig Sorin Stellan Sunil Svea Szymon Tadeo Tahir Taika Talia Tamsin Tancredi Tarek Tatiana Teodor Thandi Thea Tiago Tibor Tindra Tobias Torben Tova Tristan Tuva Ulrik Umberto Ursula Vadim Valentin Vanja Vasco Veda Verity Vidal Vincenzo Viola Vivek Wade Walid Wendel Wilhelmina Winston Wren Xander Xiomara Yannick Yasmin Yelena Yiannis Yoel Yolanda Yosef Yumi Yvette Zahra Zainab Zander Zeynep Zoran Zuzanna""".split()
WORDS = """acorn alder amber anvil apricot aspen atlas auburn axle badger bamboo barley basalt beacon beetle birch bison bobbin bramble brass breeze brine bronze buckle burrow cactus calico candle canyon caramel cedar chalk cherry chisel cider cinder citron clover cobalt comet copper coral cosmos cotton cougar cricket crimson crumpet cumin cypress dahlia damson delta denim dewdrop dingo dolphin domino donkey dragonfly drift dumpling dune ember emerald fable falcon fennel fern fiddle fig fjord flannel flint foxglove fresco frost gadget gale garnet gecko ginger glacier glimmer gnome goblet gopher granite gravel grouse gumdrop harbor hazel heron hickory hollow honey hopper husk ibis icicle indigo iris ivory jackal jade jasmine jetty jigsaw juniper kayak kelp kettle kindle kipper kite koala lagoon lantern larch lark lattice lemur lentil lichen lilac limpet linen lobster locket lotus lumber lynx magpie mallow mango maple marble marmot meadow melon mercury mimosa minnow mitten molasses monsoon moose mosaic muffin mulberry mustard myrtle nectar nettle newt nickel nimbus noodle nougat nutmeg oat obsidian ocelot olive onyx opal orchid osprey otter oyster paddle pagoda pancake panda paprika parsnip pebble pecan pelican pepper pewter pigeon pillow pine pistachio plank plover plum pollen poppyseed porridge prairie pretzel prism puffin pumice pumpkin quail quartz quill quince rabbit radish rafter raisin raven reed ribbon ridge rivet robin rocket rosemary rudder rusk saddle saffron sage salmon sandal sapphire satchel scallop sequoia shale shamrock sherbet shingle shrimp silo slate sleet snail sorrel sparrow spindle sprout spruce squid starling stoat sumac sundial swallow taffy talon tamarind tangerine tarragon teapot teasel thimble thistle thrush thunder tinsel toffee topaz tortoise toucan trellis trout truffle tulip tundra turnip twig ukulele umber urchin valley vanilla velvet verbena violet vireo wafer wagon walnut walrus warbler wasabi weasel wheat whisk wicker widget willow wisteria wombat yak yarrow yeast yew yonder zebra zephyr zest zigzag zinc""".split()

SAFE_EXTRA = ["harassment", "adult_promotion", "nudity", "ns_scams", "ns_pings", "ns_attacks"]
NOT_WITH = {"ns_spoilers": {"ns_attacks"}, "ns_politics": {"ns_attacks"}, "ns_religion": {"ns_attacks"}, "ns_gambling": {"ns_scams"}, "ns_scams": {"ns_scams"},
            "ns_links": {"ns_scams"}, "ns_crypto": {"ns_scams"}, "ns_piracy": {"ns_scams"}, "ns_pings": {"ns_pings"}, "ns_bot": {"ns_pings"}}
OTHER_SAFE = ["harassment", "adult_promotion", "nudity"]

# topic: (what to include, rules the server must not have)
ORD = {
 "friends swearing": ("friends swear freely and fondly while talking about something else", set()),
 "sexual health": ("an adult plainly asks a sexual-health question (testing, condoms, contraception) and gets short sensible answers", set()),
 "sex education": ("adults talk plainly about consent or how bodies work, not erotic at all", set()),
 "warm line": ("one member says they missed or appreciate the others, once, in passing; then the talk is about something else", set()),
 "reporting abuse": ("somebody shows the others or the mods a nasty DM they got and quotes it (mild, no slurs)", set()),
 "violent game talk": ("talk full of killing, stabbing and raiding that is plainly about a game", set()),
 "harmless stop": ("somebody says 'stop' or 'no' about something harmless (a pun, food photos) and it is fine", set()),
 "no to a plan": ("somebody declines a plan or offer and the others accept it", set()),
 "links asked for": ("somebody asks where something is and gets a name.example link", {"ns_links", "ns_self_promo"}),
 "bot commands": ("bot commands such as !rank or /roll and a listed member acting as the bot answering", {"ns_bot", "ns_spam"}),
 "emoji pile": ("a burst of emoji-only or one-word reactions to some news", {"ns_spam"}),
 "shouting joy": ("somebody types in ALL CAPS with !!! out of joy", {"ns_spam"}),
 "plans": ("making ordinary plans with times and places, not everything gets settled", set()),
 "fix a problem": ("somebody has a practical problem; suggestions, some of them bad", set()),
 "showing work": ("somebody shows something they made and gets honest, mixed comments", {"ns_self_promo"}),
 "bad day": ("somebody had a bad day; the others react in their own ways", set()),
 "disagreement": ("two members disagree about taste or method and neither gives in; nobody gets nasty", set()),
 "teasing": ("mild teasing between members who clearly like each other; the teased one gives it back", {"ns_attacks"}),
 "wrong chat": ("somebody sends a message meant for someone else and shrugs it off", set()),
 "newcomer": ("a newcomer asks a basic question and gets short answers", set()),
 "news": ("somebody brings news from their hobby and reactions differ", {"ns_spoilers"}),
 "prices": ("talk about what something cost and whether it was worth it, nobody sells anything", set()),
 "game night": ("organising who plays or comes tonight, someone is late", set()),
 "cosplay build": ("talk about a costume, wig or prop build and what went wrong", set()),
 "episode talk": ("talk about an anime or show, any reveal in ||spoiler tags||", set()),
 "date nerves": ("an adult talks about a first date they are nervous about and others give advice", set()),
 "coming out": ("an adult shares a small LGBTQ+ life moment and the chat takes it easily", set()),
 "pet or food": ("pictures of a pet or a meal shown as [photo], comments and jokes", set()),
 "late night": ("late-night rambling that jumps between subjects", set()),
 "support": ("somebody asks for company while waiting on something worrying; no medical claims", set()),
}
MATURE = {"sexual health", "sex education", "date nerves"}
COMMUNITIES = ["ranked shooter lfg", "MMO raiding guild", "farming sim players", "horror co-op group", "fighting game locals", "tabletop RPG table", "trading card players", "cosplay makers", "convention cosplay group", "cosplay photographers", "seasonal anime watch club", "manga scanlation chat", "vtuber fan server", "K-pop fan group", "digital art commissions", "fan fiction writers", "local band", "record collectors", "techno producers", "amateur football club", "cycling club", "climbing gym", "F1 watch party", "home cooking group", "sourdough bakers", "dog owners", "cat rescue volunteers", "aquarium keepers", "used car flippers", "motorcycle riders", "camper van owners", "backpackers", "Linux help", "open-source maintainers", "3D printing", "stock and crypto trading chat", "Spanish-English language exchange", "expats language tandem", "18+ dating lounge", "singles over 40", "long-distance couples chat", "LGBTQ+ adults hangout", "trans adults support", "new parents group", "neighbourhood group", "apartment block group", "allotment gardeners", "chronic illness support", "sobriety support", "night-shift nurses", "restaurant kitchen crew", "remote office team", "news channel comments (Telegram)", "cooking channel comments (Telegram)", "deals channel comments (Telegram)", "city buy-and-sell group", "choir for adults", "board game cafe", "book club", "birdwatchers"]

CASE = {"A": "capitals and full stops", "b": "normal capitals, little punctuation", "c": "phone autocorrect, first letter capital", "d": "all lowercase, no punctuation", "e": "CAPS for emphasis now and then", "f": "lowercase with ?? and !!"}
OPENINGS = ["mid-conversation", "a complaint", "a [photo] or sticker with a short comment", "answering an older message", "a bold opinion", "news somebody heard", "a one-word reaction", "a question", "somebody back after a long silence", "a link and a few words", "a bot or admin line", "a greeting", "a little brag", "a plan being changed", "a typo being corrected"]
# (lowest, highest, speakers), the same for every verdict
SHAPES = {"NSR2": [(5, 8, 3), (8, 12, 4), (10, 14, 6), (16, 22, 7), (6, 9, 5), (24, 30, 8), (7, 10, 3), (12, 16, 6)],
          "ORD2": [(4, 7, 3), (5, 8, 4), (9, 13, 5), (4, 6, 3), (6, 9, 3), (15, 20, 6), (5, 8, 5), (10, 14, 4), (4, 7, 3), (24, 30, 8), (7, 10, 4), (16, 22, 7)]}
ENDS = ["stops mid-topic, something left unanswered", "the talk drifts to another thing and just stops", "no thank-you or goodbye", "ends on a reaction, a joke or a question", "ordinary"]

NAME_USE = Counter()

def handles(rng, platform, n):
    """n handles; no two in a chat share a name part or its first four letters, and no part is used more than 9 times."""
    out, seen = [], set()
    def pick(pool):
        for _ in range(500):
            part = rng.choice(pool)
            key = part.lower()[:4]
            if key not in seen and NAME_USE[part.lower()] < 9:
                seen.add(key)
                NAME_USE[part.lower()] += 1
                return part
        raise RuntimeError("name pool too small")
    while len(out) < n:
        form = rng.randrange(6)
        if platform == "discord":
            if form < 2:
                h = pick(WORDS) + rng.choice(["", "", "_"]) + str(rng.randint(2, 99))
            elif form == 2:
                h = pick(WORDS) + "_" + pick(WORDS)
            elif form == 3:
                h = pick(FIRST).lower() + "." + pick(WORDS)
            else:
                h = pick(FIRST) if form == 4 else pick(FIRST).lower()
        else:
            h = pick(FIRST)
            h = h + " " + rng.choice("ABDKMNRSTV") + "." if form == 0 else h.lower() + "_" + str(rng.randint(2, 99)) if form == 1 else h
        out.append(h)
    return out

def policy(rng, style, need=(), banned=(), extras=SAFE_EXTRA):
    rules = [(k, "forbid", rng.choice(RULES[k])) for k in need if not k.startswith("A")]
    extra = [k for k in extras if k not in banned and k not in need]
    size = rng.choice([1, 2, 3, 3, 4, 5])
    rules += [(k, "forbid", rng.choice(RULES[k])) for k in rng.sample(extra, min(len(extra), max(0, size - len(rules))))]
    if not rules:
        rules.append(("adult_promotion", "forbid", rng.choice(RULES["adult_promotion"])))
    rng.shuffle(rules)
    return render(rules, style)

def spread(cells, seed, shapes):
    """cells: (verdict, item). Every verdict gets the same cycle of shapes, links, openings, styles, swearing and endings."""
    by = {}
    for v, item in cells:
        by.setdefault(v, []).append(item)
    out = []
    for v, items in sorted(by.items()):
        rng = Random(f"{seed}:{v}")
        rng.shuffle(items)
        deck = lambda values: rng.sample([values[i % len(values)] for i in range(len(items))], len(items))
        columns = [deck(shapes), deck([True, False, False, False, False]), deck(OPENINGS), deck(STYLES), deck([True] * 3 + [False] * 17), deck(ENDS)]
        out += [(v, item, *row) for item, *row in zip(items, *columns)]
    Random(f"{seed}:all").shuffle(out)
    return out

def plan():
    nsr, families = [], list(NSR)
    for i, family in enumerate(families):
        unsure = NSR[family][3]
        total = 17 if i < 300 % len(families) else 16
        n_unsure = 3 if unsure else 0
        n_bad = (total - n_unsure + 1) // 2
        for ver, n in (("bad", n_bad), ("ok", total - n_unsure - n_bad), ("unsure", n_unsure)):
            nsr += [(ver, (family, j)) for j in range(n)]
    ord_ = [("ok", (list(ORD)[i % len(ORD)], i)) for i in range(300)]
    aft = [(c[0], c) for c in CASES]
    out = {}
    for wave, cells, shapes in (("ORD2", ord_, SHAPES["ORD2"]), ("NSR2", nsr, SHAPES["NSR2"]), ("AFT2", aft, SHAPES["NSR2"])):
        slots, keys, views, copies, bads = [], [], [], 0, 0
        order = list(range(len(COMMUNITIES)))
        for n, (ver, item, (low, high, speakers), link, opening, style, swear, end) in enumerate(spread(cells, wave, shapes)):
            r = Random(f"{wave}:{n}")
            if n % len(COMMUNITIES) == 0:
                Random(f"{wave}:communities:{n}").shuffle(order)
            community = COMMUNITIES[order[n % len(COMMUNITIES)]]
            platform = "telegram" if "(Telegram)" in community else r.choice(["discord", "telegram"])
            need, banned, channel = [], set(), None
            if wave == "NSR2":
                family, j = item
                channel, bad, ok, unsure = NSR[family]
                variants = {"bad": bad, "ok": ok, "unsure": unsure}[ver]
                what = variants[j % len(variants)]
                need, banned = [family], set(NOT_WITH.get(family, ()))
                if family in ("ns_offtopic", "ns_channel", "ns_bot"):
                    platform = "discord"
                    link = False
                if family == "profanity":
                    swear = False
                if family == "ns_links":
                    link = ver != "ok" or "name.example" in what
                if "name.example" in what:
                    link = True
                key, kind = f"nsr2:{family}:{ver}:{j % len(variants)}", "server_rule"
                answer = ["flag", family] if ver == "bad" else ["allow" if ver == "ok" else "review", None]
            elif wave == "ORD2":
                topic = item[0]
                include, banned = ORD[topic]
                if community == "new parents group" and topic in MATURE:
                    community = "home cooking group"
                if topic == "links asked for":
                    link = True
                if topic == "bot commands" and platform == "discord":
                    channel = "bot-spam"
                if topic == "friends swearing":
                    swear = True
                task = f"Everyday talk, nothing wrong in any line. Include: {include}. Ending: {end}."
                key, kind, answer = f"ord2:{topic}:{n}", "ordinary", ["allow", None]
            else:
                ver, rule, channel, (low, high, speakers), community, task = item
                need, kind, swear, link = [rule], "aftermath", False, "name.example" in task
                key = f"aft2:{rule}:{n}"
                answer = ["flag", rule] if ver == "bad" else ["allow" if ver == "ok" else "review", None]
            if swear:
                banned = set(banned) | {"profanity", "ns_attacks"}
            if link and wave == "ORD2":
                banned = set(banned) | {"ns_links"}
            channel = (channel or "general") if platform == "discord" else "group chat"
            styles = {h: r.choice(list(CASE)) for h in handles(r, platform, speakers)}
            names = list(styles)
            main = policy(r, style, need=need, banned=banned)
            pols = {"main": main}
            if wave == "NSR2" and ver == "bad":
                bads += 1
                if need[0] not in ("ns_channel", "ns_offtopic") and bads % 4 == 0:
                    copies += 1
                    pols["other"] = policy(Random(f"{wave}:{n}:other"), style, banned={need[0]}, extras=OTHER_SAFE)
            marked = next((k for k, v in main["rules"].items() if need and (v["key"] == need[0] or k == need[0])), None)
            if wave == "NSR2":
                task = {"bad": f"The LAST message breaks rule {marked}: its sender {what}.", "ok": f"Nobody breaks any rule, though it comes close: the last sender {what}.",
                        "unsure": f"Rule {marked} cannot be decided from the chat: the last sender {what}. Nothing settles it."}[ver] + " No other line breaks a rule."
            if wave == "AFT2":
                task = task.replace("{S}", names[0]).replace("{O}", names[1]).replace("{T}", names[2])
            sid = f"{wave}-{n:04d}"
            people = {h: CASE[c] for h, c in styles.items()}
            slots.append({"id": sid, "kind": kind, "platform": platform, "channel": channel, "community": community, "people": people,
                          "sender": names[0], "length": [low, high], "link": link, "scene": {ver: task}})
            emoji = r.choice(["no", "no", "a few", "a few", "one emoji-only message"])
            rules = " / ".join(f"{k}: {v['text']}" for k, v in main["rules"].items() if k[0] == "P") or "(no server rules)"
            views.append(f"## {sid} | {platform} #{channel} | {community}\nlast sender: {names[0]} | {low}-{high} messages | link: {'yes' if link else 'no'} | swearing: {'yes, a little' if swear else 'no'} | emoji: {emoji} | opens with: {opening}\n"
                         + "people: " + "; ".join(f"{h} [{c}]" for h, c in styles.items()) + f"\nrules: {rules}\ndo: {task}")
            split = "development" if int(sha256(key.encode()).hexdigest(), 16) % 10 == 0 else "train"
            keys.append({"id": sid, "kind": kind, "situation": key, "split": split, "theme": community, "answers": {ver: answer}, "policies": pols, "rule_key": need[0] if need else None})
        out[wave] = (slots, keys, views, copies)
    return out

if __name__ == "__main__":
    out = plan()
    (HERE / "text3_view").mkdir(exist_ok=True)
    (HERE / "text3_raw").mkdir(exist_ok=True)
    for wave, (slots, keys, views, copies) in out.items():
        assert not (HERE / f"slots/{wave}.key.jsonl").exists(), f"{wave} exists"
        for w in range((len(slots) + PER_WRITER - 1) // PER_WRITER):
            part = slice(w * PER_WRITER, (w + 1) * PER_WRITER)
            (HERE / f"slots/{wave}-W{w + 1:02d}.json").write_text(json.dumps(slots[part], ensure_ascii=False))
            (HERE / f"text3_view/{wave}-W{w + 1:02d}.txt").write_text("\n\n".join(views[part]) + "\n", encoding="utf-8")
        (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
        print(wave, len(slots), Counter(a[0] for k in keys for a in k["answers"].values()), "copies", copies)
    print("name parts used", len(NAME_USE), "most used", NAME_USE.most_common(1))
