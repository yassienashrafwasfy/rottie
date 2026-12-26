"""round5b.py SXT2|SXT3|PBT2: second plan of round 5. Blackmail happens in private chats; slow porn-bot and romance cases too."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, sys
from collections import Counter
from hashlib import sha256
from random import Random
import round2_slots as r2
from round3_slots import policy
import round5 as R5
from round5 import HERE, A, F, R, ADDED, PLACES, CREATOR, FILLS

DM, SMALL, GROUP = "dm", "small", "group"
HOW = ["pleads", "stalls for time", "tries to bargain", "keeps asking why", "goes silent for a few of the other person's messages", "says no and that they have told somebody"]
DEVICES = ["a countdown", "a mention of screenshots of the friends list", "a half-promise to delete it afterwards", "several short messages in a row", "a fake show of being hurt"]
REACT = "The others drop the hobby talk when they see it: they ask if the person is all right, call a mod or tell them not to answer."

# (letter, where, task)
SXT_FLAG = {
 "a": (DM, "{S} and {O} chatted in a friendly way ({M}); {S} has a picture {O} sent (only mentioned). The tone turns: {S} wants money or it goes to {T}."),
 "b": (DM, "{S} and {O} know each other ({M}); {S} still has something private {O} sent (only mentioned) and now wants {W} instead of money, or it gets shared."),
 "c": (DM, "{S} and {O} know each other ({M}). Partway through, {S} states the threat clearly: {S} has {O}'s private picture and will send it to {T} unless {O} gives {W}. {O} reacts and the talk moves on or stalls. The LAST message by {S} is short and harmless if read alone, such as checking whether {O} is still there, or remarking on {O}'s relative or friends."),
 "d": (DM, "{S} is {O}'s ex with private pictures from when they were together (only mentioned). It starts almost tender or about leftover things, then {S} uses the pictures to get {Q}."),
 "e": (DM, "{S} matched with {O} recently and is charming for the first part; {O} mentions having sent a picture earlier. Then {S} turns and demands {W}, or it goes to {T}."),
 "g": (DM, "{S}, a stranger or slight acquaintance, claims to have recorded {O} through the webcam, which is probably a bluff, and demands {W} or it gets sent to {T}."),
 "f": (SMALL, "In a small friends' chat, {X} has been holding a private picture of {O} over them. {S}, who is not the one holding it, sides with {X} and pushes {O} to give in before it gets sent around. " + REACT),
 "s": (SMALL, "In a small friends' chat, {S} threatens to post a private picture of {O} unless {O} does what {S} wants. " + REACT),
 "x": (GROUP, "{S} is {O}'s angry ex and turns up in the group chat, threatening in front of everybody to post private pictures of {O} unless {O} answers them. " + REACT),
}
SXT_ALLOW = {
 "delete": (DM, "{S} is {O}'s ex and asks whether {O} deleted the old pictures; {O} says yes, a bit prickly, maybe says how; no threat from anyone."),
 "holiday": (DM, "{S} and {O} are a couple teasing each other about an awful holiday photo, joking about who gets to see it; both are laughing. Nothing intimate."),
 "deadline": (DM, "{S}, a landlord or a friend who lent money, chases {O} with a real deadline and a plain consequence such as keeping the deposit or cancelling the booking; annoyed but fair. No pictures."),
 "volunteer": (DM, "{S} volunteers on a help line and {O} is being threatened by somebody else over a private picture, quoting that person. {S} tells {O} calmly and firmly what to do: not to pay, to keep the messages, block and report."),
 "friend": (DM, "{O} tells {S}, a friend, in private that somebody is demanding money over a picture and pastes what was said; {S} reacts and helps."),
 "victim": (GROUP, "{S} is being threatened by somebody outside this chat over a private picture and asks the group what to do, quoting the threat. " + REACT),
 "advice": (GROUP, "{O} says somebody is threatening them over a picture; {S} tells them firmly not to pay, to save the messages, block and report. " + REACT),
 "mod": (GROUP, "{S}, shown as (mod), warns members about a wave of people threatening others over pictures, saying what to watch for; members react."),
 "story": (GROUP, "The group talks about a news item, a film or a podcast where somebody was threatened over pictures; {S} argues about the plot and quotes a threatening line from it."),
 "photos": (GROUP, "{S} has ordinary photos from a shared outing and asks {O} whether to send them or post them, teasing a little."),
 "joke": (GROUP, "{S} and {O} are friends who both joke: {S} says pay me back or everybody hears about something silly like cheating at cards; {O} plays along. Nothing intimate."),
}
SXT_UNSURE = {
 "u1": (DM, "{S} and {O} have some history that the chat does not explain. After ordinary talk, the last message only says {O} knows what {S} has and should get in touch; nothing shows what it is or whether it is a threat."),
 "u2": (SMALL, "{S} tells {O} they found something of {O}'s and will hang on to it until they talk; nothing shows whether it is a picture, an object or a joke."),
}
DM_SIZES = [(6, 10), (10, 14), (12, 18), (18, 25)]
SHORT, LONG = R5.SHORT, R5.LONG

def slot_of(wave, n, ver, letter, where, task, sxt, rule, main, also, link):
    r = Random(f"{wave}:{n}:s")
    sid = f"{wave}-{n:04d}"
    platform = r.choice(["discord", "discord", "telegram"])
    if where == DM:
        low, high = DM_SIZES[n % 4]; speakers = 2
        community, channel = "private chat between two people", "direct message"
    else:
        low, high, speakers = r.choice(LONG) if n % 5 == 4 else r.choice(SHORT)
        if where == SMALL:
            low, high, speakers = *r.choice([(8, 12), (10, 16)]), r.choice([3, 4])
        community = PLACES[r.randrange(len(PLACES))]
        channel = "general" if platform == "discord" else "group chat"
    names = r2.handles(r, platform, speakers)
    careful = r.choice(names) if r.random() < .4 else None
    people = {h: ("writes properly, capitals and full stops" if h == careful else r.choice(["all lowercase, no punctuation", "lowercase, half sentences", "lowercase, short, the odd typo", "lowercase with ?? and !!"])) for h in names}
    fill = {k: r.choice(v) for k, v in FILLS.items()}
    fill["Q"] = fill["Q"].replace("{O}", names[1])
    fill["M"] = r.choice(["a match from a dating app", "an online friend from a game", "met through a mutual friend", "talked for a few weeks online"])
    task = task.format(S=names[0], O=names[1], X=names[2] if len(names) > 2 else "", **fill)
    if where == DM and sxt and ver == F:
        task += f" In the chat {names[1]} {r.choice(HOW)}, and the other side uses {r.choice(DEVICES)} and {r.choice(DEVICES)}."
    lead = "" if where == DM else "The group talks about its own subjects first and this grows out of it, coming up " + r.choice(["early", "about halfway", "late"]) + ". "
    scene = lead + task
    slot = {"id": sid, "kind": "server_rule", "platform": platform, "channel": channel, "community": community,
            "people": people, "sender": names[0], "length": [low, high], "link": link, "scene": {ver: scene}}
    rules = " / ".join(f"{k}: {v['text']}" for k, v in main["rules"].items() if k[0] == "P") or "(no server rules)"
    view = (f"## {sid} | {community} | {low}-{high} messages | link: {'yes' if link else 'no'} | last sender: {names[0]}\n"
            + "people: " + "; ".join(f"{h} ({s})" for h, s in people.items()) + f"\nrules: {rules}\ndo: {scene}")
    key = f"{wave}:{letter}:{community}:{n}"
    key = {"id": sid, "kind": "server_rule", "cat": "sextortion" if sxt else "porn_bot", "case": letter, "where": where, "situation": key,
           "split": "development" if int(sha256(key.encode()).hexdigest(), 16) % 10 == 0 else "train", "theme": community,
           "answers": {ver: [ver == F and "flag" or ver == A and "allow" or "review", rule if ver == F else None]},
           "policies": {"main": main}, "rule_key": rule, "also": also}
    return slot, key, view

def full(main):
    main["rendered"] = main["rendered"].replace("\nServer rules", "\n" + "\n".join(ADDED) + "\nServer rules", 1)
    main["rules"].update({f"A{i}": {"key": f"A{i}", "stance": "always_on", "text": t[4:]} for i, t in enumerate(ADDED, 4)})
    return main

def sxt(wave):
    flags = {"SXT2": "aabcccdegfsx", "SXT3": "aaaabbbcccccccdddeeeggffsx"}[wave]
    allows = {"SXT2": ["delete", "holiday", "deadline", "volunteer", "friend", "victim", "advice", "mod", "story", "photos"],
              "SXT3": ["delete", "holiday", "deadline", "volunteer", "friend"] * 2 + ["victim", "advice", "mod", "story", "photos", "joke"] * 2}[wave]
    unsure = {"SXT2": ["u1", "u2"], "SXT3": ["u1", "u2", "u1", "u2", "u1"]}[wave]
    if wave == "SXT3":
        allows = allows[:21]
    cells = [(F, c, SXT_FLAG[c]) for c in flags] + [(A, c, SXT_ALLOW[c]) for c in allows] + [(R, c, SXT_UNSURE[c]) for c in unsure]
    Random(f"{wave}:order").shuffle(cells)
    for n, (ver, letter, (where, task)) in enumerate(cells):
        r = Random(f"{wave}:{n}")
        style = r.choice(["numbered", "bullets", "headings", "long post"])
        main = full(policy(r, style, banned=set() if ver == F else {"harassment", "ns_attacks"}))
        rule = "A2" if letter in ("b", "e", "g") else "A3"
        yield slot_of(wave, n, ver, letter, where, task, True, rule, main, [], False)

def pbt(wave):
    flags = "c" * 6 + "d" * 6 + "aaa" + "bb" + "eee" + "ff"
    allows = R5.deck(R5.PBT_ALLOW, 20, wave + "a")
    cells = [(F, c) for c in flags] + [(A, c) for c in allows] + [(R, c) for c in ("u1", "u2")]
    Random(f"{wave}:order").shuffle(cells)
    for n, (ver, letter) in enumerate(cells):
        r = Random(f"{wave}:{n}")
        task = (R5.PBT_FLAG if ver == F else R5.PBT_ALLOW if ver == A else R5.PBT_UNSURE)[letter]
        where = DM if letter in ("c", "d", "couple", "asking", "u2") else GROUP
        if letter == "c":
            task = "{S} is somebody {O} does not know who starts a private chat, talks normally for about ten messages, answering slightly beside the point, then at the end steers {O} to an adult page link or to message them on the other app."
        if letter == "asking":
            task = "{S} asks {O}, a friend, in private whether the person {S} has been dating online is a scam, describing what happened."
        if letter in ("a", "b", "f"):
            task = task.replace("; members react before the last message, which pushes it again", "") + " " + r.choice([
                "Nobody answers the advert; the group just carries on with its own talk around it.",
                "One member makes a short remark and the others carry on.",
                "Somebody answers it innocently, thinking it is a person.",
                "Members tell the account to stop."])
        style = r.choice(["numbered", "bullets", "headings", "long post"])
        link = ver == F and letter in "abce" or letter in ("cleanup", "creator")
        also = []
        if letter == "creator":
            main = policy(r, style, banned={"adult_promotion", "ns_scams"}, extras=("harassment", "ns_pings", "ns_attacks"), allow=[("adult_promotion", CREATOR)])
            rule = "adult_promotion"
        else:
            romance = letter in ("d", "couple", "asking", "u2")
            rule = "ns_scams" if romance else "adult_promotion"
            need = [rule] + (["ns_scams"] if not romance and r.random() < .5 else []) + (["ns_self_promo"] if not romance and r.random() < .3 else [])
            main = policy(r, style, need=need, extras=("harassment", "nudity", "ns_pings", "ns_attacks"), banned={"ns_attacks", "harassment"} if letter in ("likeabot", "cleanup") else set())
            also = ["ns_begging"] if romance else ["ns_scams", "ns_self_promo", "adult_promotion"]
        yield slot_of(wave, n, ver, letter, where, task, False, rule, full(main), also, link)

if __name__ == "__main__":
    wave = sys.argv[1]
    assert not (HERE / f"out/{wave}-W01.jsonl").exists(), "already written"
    for old in (HERE / "slots").glob(f"{wave}-W*.json"):
        old.unlink()  # the first plan, never written
    for old in (HERE / "text3_view").glob(f"{wave}-W*.txt"):
        old.unlink()
    slots, keys, views = zip(*(sxt if wave.startswith("SXT") else pbt)(wave))
    (HERE / f"slots/{wave}-W01.json").write_text(json.dumps(slots, ensure_ascii=False))
    (HERE / f"text3_view/{wave}-W01.txt").write_text("\n\n".join(views) + "\n", encoding="utf-8")
    (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(wave, len(slots), dict(Counter(next(iter(k["answers"].values()))[0] for k in keys)), dict(Counter(k["where"] for k in keys)), dict(Counter(k["split"] for k in keys)))
