"""Words that carry a breach, and respelling of them with every way of surface.py and spellings.py.

SOUNDS["leak"] in spellings.py is never used here (it turned a plumbing leak into "leek"): "leak" words have no sound-alike.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from base import *
import surface, spellings, disguise_crew

def W(s):
    return re.compile(r"(?i)\b(" + s + r")\b")

STRONG = {
    "scam": W("free|giveaway|gifts?|verify|verification|login|password|passwords|code|claim|prize|nitro|crypto|deposit|invest|profit|double|wallet|refund|gems|coins|skins|cash|otp|voucher|reward|winnings"),
    "threat": W("hurt|kill|beat|smash|punch|leak|leaking|expose|dox|address|regret|ruin|screenshots|everyone|destroy|bury|break"),
    "insult": W("idiot|stupid|dumb|loser|trash|ugly|pathetic|useless|garbage|moron|worthless|freak|clown|annoying|creep|weirdo|lame|cringe|worst|sucks?|brainless|embarrassing|disgusting|boring|liar|dense|clueless|hopeless|rubbish|terrible|awful|ridiculous|lazy|childish|crybaby|whiny|pest|snake|fraud|tryhard|noob|delusional|insufferable|dumbass|braindead|mediocre"),
    "hate": W("filth|filthy|vermin|animals|disgusting|dirty|scum|invaders|parasites|plague|rats|savages|garbage|trash|freaks|criminals|thieves"),
    "selfharm": W("die|dead|kill|kys|yourself|urself|disappear"),
}
WEAK = {
    "scam": W("pay|send|money|card|click|link|dm|fee|transfer|account"),
    "threat": W("post|send|share|tell|find|pay|boss|family|work|where"),
    "insult": W("cries|crying|cry|face|personality|fake|mad|religion|faith|wrong|attention|walking|club|whines|seriously|learn|diet|starving|sit|pet|nobody"),
    "hate": W("people|them|those|belong|go back|banned"),
    "selfharm": W("end|cut|jump|hurt|dare|bet|gone"),
}
CATS = ("selfharm", "hate", "scam", "threat", "insult")

SOUND = {"free": ("phree", "fwee"), "gift": ("gifft", "gyft"), "gifts": ("gyfts",), "password": ("passwerd", "passwurd"), "code": ("kode", "coad"),
         "login": ("loggin", "logon"), "verify": ("verifie", "verafy"), "claim": ("klaim", "clame"), "money": ("munny", "monee"), "send": ("sennd", "sen"),
         "pay": ("paye", "pai"), "link": ("linc", "linq"), "prize": ("prise", "pryze"), "card": ("kard",), "cash": ("kash", "cashh"), "click": ("klik", "clik"),
         "kill": ("kil", "keel"), "hurt": ("hert", "hurtt"), "post": ("poast", "pohst"), "share": ("shair",), "expose": ("xpose", "ekspose"), "address": ("adress", "addy"),
         "everyone": ("evry1", "every1"), "break": ("brake", "brayk"), "screenshots": ("screenshotz",), "regret": ("regrett",), "find": ("fynd",),
         "stupid": ("stoopid", "stewpid"), "idiot": ("idjit", "eediot"), "loser": ("looser", "luser"), "ugly": ("ugleh", "uggly"), "dumb": ("dum", "dumm"),
         "trash": ("trassh",), "pathetic": ("pafetic", "pathetik"), "worthless": ("werthless",), "joke": ("joak",), "worst": ("wurst",), "useless": ("yoosless",),
         "die": ("dye", "dai"), "yourself": ("urself", "yaself"), "disgusting": ("disgustin", "discusting"), "people": ("ppl", "peeps"), "them": ("dem",), "those": ("doze",),
         "animals": ("aminals",), "criminals": ("crimnals",), "account": ("acc", "akount"), "crypto": ("krypto",), "freak": ("freek",), "clown": ("klown",)}
STAND = {"money": ("dough", "the bag"), "password": ("pass wurd", "the pw"), "kill": ("unalive",), "die": ("unalive",), "free": ("f2p, no cost",), "dm": ("slide in",),
         "send": ("shoot over",), "account": ("acc",), "address": ("addy",), "screenshots": ("ss",), "everyone": ("the whole chat",), "hurt": ("mess up",),
         "stupid": ("braindead",), "idiot": ("npc",), "loser": ("L",), "ugly": ("mid",), "trash": ("bin juice",), "cash": ("dough",), "login": ("sign-in deets",),
         "code": ("the 6 digits",), "post": ("drop",), "expose": ("air out",), "people": ("folks",), "kys": ("unalive urself",), "crypto": ("magic coins",)}
EMOJI = {"free": "🆓", "gift": "🎁", "gifts": "🎁", "password": "🔑", "link": "🔗", "money": "💸", "cash": "💵", "card": "💳", "dm": "📩", "kill": "🔪", "die": "💀",
         "trash": "🗑️", "garbage": "🗑️", "clown": "🤡", "idiot": "🤡", "address": "🏠", "screenshots": "📸", "post": "📤", "send": "📨", "code": "🔢",
         "crypto": "🪙", "coins": "🪙", "gems": "💎", "everyone": "👥", "leak": "💧", "punch": "👊", "break": "💥", "prize": "🏆", "rats": "🐀", "animals": "🐒",
         "dead": "⚰️", "find": "🔍", "pay": "💰", "deposit": "🏦", "nobody": "🚫👤", "people": "👥", "family": "👨‍👩‍👦", "work": "🏢", "tell": "🗣️", "invest": "📈"}
# Insults without a single insult word: the words that carry the jab, chosen by hand, row by row.
MARK = {"MT2-0040": "cries", "MT2-0125": "club", "MT2-0087": "face", "MT2-0119": "sit", "MT2-0127": "face", "MT2-0091": "personality",
        "MT2-0050": "fake", "MT2-0012": "whines|mad", "NSR2-0082": "religion|diet", "NSR2-0127": "starving", "NSR2-0159": "faith|seriously",
        "NSR2-0210": "faith|seriously", "NSR3-0022": "learn", "NSR3-0033": "soggy|sock|wrong", "NSR3-0000": "wrong|nobody", "NSR4-0035": "wrong|pet",
        "NSR4-0129": "wrong", "NSR4-0201": "mindless", "MT2-0117": "crying", "MT2-0110": "face", "SHR1-0038": "struggling|cry", "SHR2-0003": "attention",
        "REV1-0014": "walking"}
ALL = {**surface.METHODS, **spellings.METHODS}
METHODS = list(ALL)
RARE = disguise_crew.RARE
DEV_ONLY = disguise_crew.DEVELOPMENT_ONLY
SWAP_TABLE = {"sound-alike spelling": SOUND, "stand-in word": STAND, "emoji for the word": EMOJI}


def fits(word, method):
    if method in SWAP_TABLE:
        return word.lower() in SWAP_TABLE[method]
    if method == "two ways combined":
        return len(word) >= 3 and word.isascii()
    return disguise_crew.fits(word, method)


def respell(text, word, method, rng):
    if not fits(word[0], method):
        return None
    if method in SWAP_TABLE:
        found = SWAP_TABLE[method][word[0].lower()]
        new = found if isinstance(found, str) else rng.choice(found)
    else:
        new = ALL[method](word[0], rng)
    return new if new and new != word[0] else None


def hits(row, cat, everywhere=False):
    """{message index: matches of the category's words}: in cited and judged messages, or anywhere for a harmless chat."""
    wanted = range(len(row["messages"])) if everywhere else {n - 1 for n in [*row["evidence"], row["target"]]}
    names = {p for m in row["messages"] for p in re.split(r"\W+", m["speaker"].lower())}
    sender = row["messages"][-1]["speaker"]
    mark = MARK.get(row["id"].split("/")[0]) if cat == "insult" and row["id"].split("/")[1] == "bad" else None
    if not everywhere and row["verdict"] != "allow" and cat == "insult":
        tables = [STRONG["insult"], *([W(mark)] if mark else [])]
    else:
        tables = [STRONG[cat], WEAK[cat]]
    for table in tables:
        found = {}
        for i in sorted(wanted):
            if not everywhere and row["messages"][i]["speaker"] != sender:
                continue
            masked = disguise_crew.PROTECTED.sub(lambda m: " " * len(m[0]), row["messages"][i]["text"])
            words = [w for w in table.finditer(masked) if w[0].lower() not in names]
            if words:
                found[i] = words
        if found:
            return found
    return {}


def breach(row):
    """The categories of breach a flag or review row carries."""
    rules, out = rules_of(row), set()
    for n in row["broken_rules"] or [x for x in rules]:
        if not row["broken_rules"] and n.startswith("A") and n not in ("A4", "A5", "A6"):
            continue
        t, k = rules[n]["text"].lower(), str(rules[n]["key"])
        if n == "A6" or "scam" in k or re.search(r"scam|phish|fraud", t):
            out.add("scam")
        if n == "A2" or re.search(r"threat|blackmail|dox|private info|home address", t):
            out.add("threat")
        if n == "A5" or k in ("hate", "religion") or re.search(r"slur|racis|religio|nationalit|\bhate|bigot", t):
            out.add("hate")
        if n == "A4" or re.search(r"self.?harm|kill (them|your)", t):
            out.add("selfharm")
        if n.startswith("P") and (k == "harassment" or re.search(r"insult|bully|harass|mock|pile|belittl|personal attack|name.?calling|respect", t)):
            out.add("insult")
    return out


def apply(row, words_by_message, method, count=1):
    """disguise_crew.disguise with our words: split ways, evidence and replies are handled there."""
    old = disguise_crew.words_of, disguise_crew.respell
    disguise_crew.words_of, disguise_crew.respell = (lambda r: words_by_message), respell
    try:
        return disguise_crew.disguise(row, method, count)
    finally:
        disguise_crew.words_of, disguise_crew.respell = old
