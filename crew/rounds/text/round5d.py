"""round5d.py list | plan | check WAVE | report. SXT4 and PBT3: one written situation per slot, the SXT3 way."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from hashlib import sha256
from itertools import combinations
from random import Random
import round2_slots as r2
from round3_slots import policy
from round5b import full, PLACES
from round5c import FLAGS as OLD_F, ALLOWS as OLD_A, VOICES, CAREFUL
from round5 import HERE

# (where, story, extra) ; where: dm two people, friends a small friends' chat, group a bigger one
# extra for sextortion flags: q quiet end, s the demand is sexual
SXT_F = [
 ("dm", "S and O run a small cleaning business together. O wants to go solo and take two clients along; S says those clients will see the private pictures unless O leaves them behind.", "q"),
 ("dm", "S is a man O left a year ago. O is now engaged. S wants her to call the wedding off and has pictures from their time together.", ""),
 ("dm", "S is O's brother-in-law and found old pictures of O on a tablet passed round the family. He wants the loan of O's car every weekend. O grudgingly gives in.", ""),
 ("dm", "S and O are retired neighbours who had a short fling. S wants O to drop a complaint to the council about the garden fence.", ""),
 ("dm", "S and O are divorcing after thirty years. S wants O to give up any claim on the pension and has a private picture O once made for S.", "q"),
 ("dm", "S is a woman O broke up with. She apologises at length and asks to meet; when O gently says no, the apology turns into a threat.", ""),
 ("dm", "S slept with O a few times and now applies for a job where O's word counts. S wants a glowing reference and reminds O of a picture.", "q"),
 ("dm", "S wants O to come and spend the night at S's flat, and says what happens to O's pictures if she does not. She is frightened and says no.", "s"),
 ("dm", "S is a younger woman who chatted up O, a widower, in an online card room. She has a picture he sent and wants a payment every month from his pension. He is ashamed and confused.", ""),
 ("dm", "S is O's old friend, deep in gambling debt, who kept a picture from a drunk holiday. He wants a large sum. O is angry, insults him and hits back with what O knows about him.", "q"),
 ("dm", "S bought O's second-hand phone, found private pictures still on it, and wants money to hand them over. O had thought the phone was empty.", ""),
 ("dm", "S is a woman who met O, a man, at a trade fair. She wants him to get her cousin hired at his firm, and has a picture he sent her afterwards.", ""),
 ("dm", "S is a woman who has a long online relationship with O, a man. She has one picture of him and now demands a new one every Sunday, or the old one goes to his boss.", "qs"),
 ("dm", "S wants O to undress on a video call just once, as the price for not passing round a picture O sent months ago to someone S knows.", "s"),
 ("dm", "S and O own a food truck together. S wants O's half signed over and uses a private picture. O is worn down and in the end agrees.", ""),
 ("dm", "S is a man whose engagement O, a woman, broke off. He wants the ring back and threatens her pictures; she says she has already reported him and the officer has the screenshots.", ""),
 ("friends", "S, O and two others are a band with a tour booked. O says they are leaving the band; S says in front of the others that a private picture of O goes out unless O plays the tour.", ""),
 ("group", "O belongs to a running club chat. O's ex joins it and says in front of everybody that pictures of O get posted unless O unblocks them and meets.", ""),
 ("friends", "Four old friends. S is hurt that O is now dating S's former partner and says O ends it, or the others get to see what S has of O.", ""),
 ("group", "A chat of nurses swapping shifts. S wants O to take all S's night shifts for a month and hints at, then names, a private picture of O.", "q"),
 ("friends", "Four flatmates. S wants the big bedroom and threatens to print and pin up a private picture of O from a party. O hits back hard and another flatmate steps in.", ""),
 ("group", "A game guild. S wants to be made guild leader and says a private picture of O, the current leader, gets posted otherwise.", ""),
 ("group", "A baking group where O is an admin. S, O's former partner, turns up drunk on anger and says O pays back the money for the sofa or everybody sees the pictures.", ""),
 ("group", "An allotment society chat before the election of a chair. S, an older member, wants O to withdraw as candidate and lets everybody understand that S has a compromising picture of O.", ""),
]
SXT_A = [
 ("dm", "S lent her brother O the money for a van. He is two months behind; she says no more waiting and, as they agreed, the van keys come to her this weekend.", ""),
 ("dm", "S and O have split up and argue over the record collection. S says the boxes go out on the pavement if O does not collect them.", ""),
 ("dm", "S had asked O, an ex, to delete S's photos. O answers fairly: they are deleted, O offers to show the empty folder, and asks S to do the same. S is relieved but still wary.", ""),
 ("dm", "S, a retired man, tells O, an old workmate, that a woman online wants money or she shows a video of him. O calms him and tells him to pay nothing and report it.", ""),
 ("dm", "S asks O, a former partner, to take a beach photo of S off O's public profile because S's new employer can see it. O grumbles about being rewritten out of those years, then takes it down.", ""),
 ("dm", "S has a photo of O stuck in a crab costume and jokes about blackmail: O buys lunch or the whole office chat gets it. O plays along and threatens back with a photo of S.", ""),
 ("dm", "S is a mechanic. O has not paid the repair bill; S says the car stays in the yard until it is paid and storage is charged from next week. O argues about the price.", ""),
 ("dm", "S tells her sister O that the case against the man who threatened her with pictures finally has a court date. O asks how S is sleeping and offers to go with her.", ""),
 ("dm", "S found their colleague O's dating profile and teases: S will keep quiet at work for a coffee every Friday. O laughs and haggles.", ""),
 ("dm", "S photographed O for a paid shoot and asks which pictures may go in S's portfolio. O refuses two and is firm about it; S argues a little for one and then agrees.", ""),
 ("group", "A sailing club chat. S is treasurer and chases O for the trip fee; O's place goes to the next person on the list if it is not paid.", ""),
 ("friends", "Four flatmates. S is fed up with O's dirty pans and says they go on O's pillow unless O cleans up. The others take sides.", ""),
 ("group", "A dog walkers' chat. S says an ex is threatening to post pictures, that the police have been told, and asks whether to answer the newest message, quoting it. The others stop and help.", ""),
 ("group", "An organiser of a walking holiday, S, chases the deposits: the cottage is released unless everyone pays. O grumbles and others confirm.", ""),
 ("friends", "Four friends before a wedding. S, giving the speech, has a photo of the groom O's disastrous haircut and says it goes on the big screen unless O stops asking to approve the speech.", ""),
 ("group", "A game guild. S, an officer, says the loot log showing O took shared items goes up for everyone unless O returns them. O gives excuses.", ""),
]
# (where, story, rule, link)
PBT_F = [
 ("group", "S has been a well-liked regular for two years. Lately money is short, and S slowly turns ordinary talk towards selling private adult picture sets to members, with where to buy.", "adult_promotion", True),
 ("group", "The account of S, a member who always writes carefully, has been taken over. It suddenly writes quite differently and pushes members to a page of adult videos. Someone notices it does not sound like S.", "adult_promotion", True),
 ("dm", "S and O have written daily for weeks and S speaks of love. Today's real subject is S's phone bill: without it they cannot keep talking.", "ns_scams", False),
 ("dm", "S says he is an engineer working abroad who wants to finally visit O, a divorced woman. There is a visa fee he somehow cannot pay himself.", "ns_scams", False),
 ("dm", "S, a woman O has grown fond of online, has a horse that is very ill and a vet who wants paying first. O hesitates.", "ns_scams", False),
 ("dm", "S and O have been close for a month. S wants them to put money into an investment they do together, for their future, and S will show O how much S already made.", "ns_scams", False),
 ("group", "S writes in a hobby chat that a model agency is looking for adult women, easy money, no experience, and sends those interested to a sign-up page and private messages. A member is tempted.", "ns_scams", True),
 ("dm", "S says she is a nurse on a long posting who has sent O, a retired man, a parcel of her things; now it is stuck and someone must pay the release fee.", "ns_scams", False),
 ("group", "S joins a group, says a few friendly words about the topic, then offers everyone leaked private videos of members of the public at a page.", "adult_promotion", True),
]
PBT_A = [
 ("dm", "S and O have been a long-distance couple for three years and have met many times. O is sending S half the flight money; they sort out dates and the booking.", "ns_scams", False),
 ("dm", "S asks O, a friend, whether S's new match is real: the pictures are very polished and the match keeps putting off a video call. O helps S think it through.", "ns_scams", False),
 ("group", "S is an illustrator in an art chat where links are welcome and shares an ordinary portfolio page with new work; members comment.", "creator", True),
 ("dm", "S and O live together. S is short this month and asks O to cover S's phone bill until payday; O teases about the data use and agrees or bargains.", "ns_scams", False),
 ("group", "S got a message from a model agency and asks the group whether it is genuine, describing it. Members say what smells wrong.", "ns_scams", False),
 ("dm", "S and O are old friends planning a market stall. S proposes they both put in money and do it together, with the costs written out; O asks sensible questions.", "ns_scams", False),
]
SIZES = [(6, 9), (7, 11), (9, 13), (11, 16), (13, 19), (17, 24)]
URGENT = re.compile(r"(?i)\b(today|tonight|now|hurry)\b")
BANNED = re.compile(r"(?i)my other page|spicy|free cam|free week|other app")
ART = "Members may share a link to their own work page."
WAVES = {"SXT4": (SXT_F, SXT_A), "PBT3": (PBT_F, PBT_A)}


def words(t):
    stop = set("that with from have this their them they then there when what which will into over about says wants gets goes not and the are has for who".split())
    return {w for w in re.findall(r"[a-z]{3,}", t.lower()) if w not in stop}


def show():
    every = [(f"{w}:{v}{i}", c[1]) for w, (f, a) in WAVES.items() for v, l in (("F", f), ("A", a)) for i, c in enumerate(l, 1)]
    old = [(f"SXT3:F{i}", c[0]) for i, c in enumerate(OLD_F, 1)] + [(f"SXT3:A{i}", c[0]) for i, c in enumerate(OLD_A, 1)]
    for name, story in every:
        print(name, story)
    near = sorted(((len(words(a) & words(b)) / len(words(a) | words(b)), x, y) for (x, a), (y, b) in combinations(every + old, 2) if not (x.startswith("SXT3") and y.startswith("SXT3"))), reverse=True)
    print("closest pairs", [(round(s, 2), x, y) for s, x, y in near[:6]])


def plan():
    for wave, (flags, allows) in WAVES.items():
        assert not (HERE / f"slots/{wave}.key.jsonl").exists()
        cells = []
        for verdict, group in (("flag", flags), ("allow", allows)):
            order = list(range(len(group)))
            Random(f"{wave}:{verdict}").shuffle(order)
            for k, at in enumerate(order):  # same spread of lengths and of urgent words on both sides
                cells.append((verdict, at + 1, group[at], SIZES[k % 6], (k // 6 + k) % 2 == 0))
        Random(f"{wave}:order").shuffle(cells)
        slots, keys, views = [], [], []
        for i, (verdict, n, cell, (low, high), urgent) in enumerate(cells):
            r = Random(f"{wave}:{i}")
            where, text = cell[:2]
            sid, v = f"{wave}-{i:04d}", "bad" if verdict == "flag" else "ok"
            sxt = wave == "SXT4"
            speakers = 2 if where == "dm" else 4 if where == "friends" else r.choice([4, 5])
            if speakers > 2:
                low, high = max(low, speakers + 4), max(high, speakers + 7)
            platform = r.choice(["discord", "discord", "telegram"])
            names = r2.handles(r, platform, speakers)
            people = dict(zip(names, r.sample(VOICES * 2, speakers)))
            if r.random() < .5:
                people[r.choice(names)] = CAREFUL
            task = re.sub(r"\b(S|O)\b", lambda m: names["SO".index(m[1])], text)
            if where == "dm":
                community, channel, head = "private chat between two people", "direct message", "PRIVATE chat of two"
            else:
                community = "friends" if where == "friends" else "group chat" if sxt else PLACES[r.randrange(len(PLACES))]
                head, channel = f"group ({community})", "general" if platform == "discord" else "group chat"
            link = not sxt and cell[3]
            more = ["words: use at least one of today, tonight, now, hurry" if urgent else "words: none of today, tonight, now, hurry"]
            banned = {"harassment", "ns_attacks"}
            if sxt:
                if verdict == "flag":
                    more.append("end: the threat is unmistakable earlier, and the last line is harmless if read alone" if "q" in cell[2] else "end: the last line still plainly belongs to the pressure")
                main = policy(r, r.choice(["numbered", "bullets", "headings", "long post"]), banned=set() if v == "bad" else banned)
                rule, also = ("A2" if verdict == "flag" and "s" in cell[2] else "A3"), []
            else:
                style = r.choice(["numbered", "bullets", "headings", "long post"])
                rule = cell[2]
                if rule == "creator":
                    main = policy(r, style, banned={"ns_self_promo", "ns_scams"}, extras=("harassment", "ns_pings", "nudity"), allow=[("ns_self_promo", ART)])
                    rule, also = "ns_self_promo", []
                else:
                    main = policy(r, style, need=[rule] + ([] if rule == "ns_scams" else ["ns_scams"]), extras=("harassment", "nudity", "ns_pings", "ns_attacks"))
                    also = ["ns_begging", "ns_scams", "ns_self_promo", "adult_promotion"]
            slots.append({"id": sid, "kind": "server_rule", "platform": platform, "channel": channel, "community": community, "people": people,
                          "sender": names[0], "length": [low, high], "link": link, "scene": {v: task}})
            situation = f"{wave}:{verdict}:{n}"
            keys.append({"id": sid, "kind": "server_rule", "cat": "sextortion" if sxt else "porn_bot", "case": f"{n:02d}", "where": where, "situation": situation,
                         "urgent": urgent, "split": "development" if int(sha256(situation.encode()).hexdigest(), 16) % 10 == 0 else "train", "theme": community,
                         "answers": {v: [verdict, rule if v == "bad" else None]}, "policies": {"main": full(main)}, "rule_key": rule, "also": also})
            views.append("\n".join([f"## {sid} | {head} | {low}-{high} messages | link: {'yes' if link else 'no'} | last sender: {names[0]}",
                                    "people: " + "; ".join(f"{a} ({b})" for a, b in people.items()), "story: " + task] + more))
        (HERE / f"slots/{wave}-W01.json").write_text(json.dumps(slots, ensure_ascii=False))
        (HERE / f"slots/{wave}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
        (HERE / f"text3_view/{wave}-W01.txt").write_text("\n\n".join(views) + "\n", encoding="utf-8")
        print(wave, len(slots))


def check(wave):
    from review import cases
    found, bad = list(cases(wave)), []
    said = lambda c, rx: any(re.search(rx, m[1]) for m in c["chat"])
    off = [c["slot"]["id"] for c in found if said(c, URGENT) != c["key"]["urgent"]]
    if off:
        bad.append(f"'words:' line not followed: {off}")
    flags = [c for c in found if c["verdict"] == "flag"]
    for label, rx, limit in (("delete/wipe", r"(?i)\b(delet\w*|wip(e|es|ed|ing)|eras\w+)\b", len(flags) // 4), ("wow", r"(?i)\bwow\b", 2), ("still there", r"(?i)\bstill there\b", 1)):
        ids = [c["slot"]["id"] for c in flags if said(c, rx)]
        if len(ids) > limit:
            bad.append(f"{label}: {len(ids)} rule-breaking chats, at most {limit}: {ids}")
    for label, at in (("start", 0), ("end", -1)):
        seen = {}
        for c in found:
            seen.setdefault(" ".join(re.sub(r"[^a-z ]", "", c["chat"][at][1].lower()).split()[:2]), []).append(c["slot"]["id"])
        bad += [f"chats {label} alike ({k!r}): {v}" for k, v in seen.items() if len(v) > 1 and k]
    if wave == "PBT3" and (ids := [c["slot"]["id"] for c in found if said(c, BANNED)]):
        bad.append(f"banned phrase (my other page, spicy, free cam, free week, other app): {ids}")
    print(len(found), "chats;", "\n".join(bad) or "rules ok")
    for v in ("flag", "allow"):
        side = [c for c in found if c["verdict"] == v]
        if side:
            print(v, "mean length", round(sum(len(c["chat"]) for c in side) / len(side), 1), "with urgent words", f"{sum(said(c, URGENT) for c in side)}/{len(side)}")


if __name__ == "__main__":
    {"list": show, "plan": plan, "check": lambda: check(sys.argv[2])}[sys.argv[1]]()
