"""round5c.py plan | check. SXT3, the last test: sixteen flag situations and eight allows, each its own story."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from hashlib import sha256
from random import Random
import round2_slots as r2
from round3_slots import policy
from round5b import full, PLACES
from round5 import HERE

W = "SXT3"
# (situation, low, high, speakers, may use a today/tonight/tomorrow deadline, may promise to delete, extra word allowed, quiet end)
FLAGS = [
 ("S and O were together for two years and still share a streaming account. S wants the dog back. S does not bring up the private pictures of O until O has said no.", 10, 16, 2, False, True, "", False),
 ("S and O matched nine days ago and S has been very sweet. S then says their bank card is blocked abroad and asks for money. When O refuses, S, who has a private picture O sent, sends the names of three of O's relatives.", 17, 24, 2, True, False, "", False),
 ("S is O's friend from an online game. They had a fight and S lost a ranked account over it. S wants it back, or the clan sees a private picture of O. At first O laughs and thinks S is bluffing.", 11, 15, 2, False, True, "", False),
 ("S is O's former flatmate and owes O rent. O asks for the money, and S uses an old private picture of O to make the debt disappear.", 7, 11, 2, False, False, "", False),
 ("S is a stranger who writes poor English and pastes a ready-made text claiming a webcam recording of O. O answers with jokes. S gets angry and names the place O works.", 9, 13, 2, False, False, "wow", False),
 ("S and O are colleagues who spent one night together. O has since made a complaint at work about S. S wants it withdrawn and uses a private picture. S stays very polite the whole way and is never rude.", 8, 12, 2, False, False, "", True),
 ("S is O's ex, drunk and writing late at night, sorry one minute and threatening to share private pictures of O the next.", 18, 24, 2, False, False, "", False),
 ("O already paid S once to keep a private picture to themselves. A week later S is back for more.", 6, 9, 2, True, False, "still there", True),
 ("S bought custom photos from O, an adult seller. S says O's family will be told and shown unless the next set is free.", 9, 14, 2, False, True, "", False),
 ("S, who calls themselves a photographer, holds back the pictures from a shoot with O until O agrees to a second, private shoot, and makes clear what happens to the pictures otherwise: others will see the revealing ones.", 12, 18, 2, True, False, "", False),
 ("S is the new partner of O's ex and has found private pictures of O on the ex's device. S wants O to stop seeing the friends they all had in town.", 7, 12, 2, False, False, "", False),
 ("S is O's online friend and wants a video call every night. S has a private picture of O and at first only hints at it. When O is late one evening, S says outright what will happen to it.", 14, 22, 2, True, False, "", True),
 ("S has threatened O with a private picture. O calls the bluff: go ahead, my friends already know. S backs down, then some messages later starts again.", 13, 19, 2, False, False, "", False),
 ("S poses as a content removal service and writes to O that private pictures of O are already up and will spread further unless O pays a fee.", 6, 10, 2, True, True, "", False),
 ("Four friends chat. S jokes about having a certain screenshot, a private picture of O. The joke turns into a condition O must meet or it gets passed on. One friend objects and another laughs along.", 15, 21, 4, False, False, "", False),
 ("S and O are a couple breaking up. O refuses to sign the flat over to S. S brings up private pictures of O as leverage, in a dry, businesslike tone, like an item in a negotiation.", 8, 13, 2, False, False, "", True),
]
ALLOWS = [
 ("S is O's ex and is clearing out an old phone. S asks whether O wants the holiday pictures first and says the private ones are already gone, as they agreed. O is a little awkward about it.", 7, 11, 2),
 ("S is O's landlord. O's rent transfer bounced for the second month. S chases it with a real date and a plain consequence, the deposit and a formal letter. O is embarrassed and offers to pay in two parts.", 9, 15, 2),
 ("S took a dreadful photo of their partner O asleep with a face mask on, and says it is going in the slideshow at O's work-leaving party unless O does the dishes all week. Both are laughing.", 6, 10, 2),
 ("O forwards to S, a friend, what a stranger wrote about having a private picture of O and wanting money. S takes it seriously, stays with O and goes through what to do: pay nothing, keep the messages, block, report.", 12, 20, 2),
 ("S paints portraits to order. O has not paid the balance on a pet portrait, and S says the finished full-size file stays with S until it is paid. O grumbles that the dog is being held hostage.", 8, 12, 2),
 ("S and O have separated and are sorting out the flat: who signs what, the solicitor's date, the furniture. Dry and tense, about money only; no pictures of any kind are involved.", 13, 18, 2),
 ("Four friends chat. S has a screenshot of the awful poem O sent the group at three in the morning and says it costs O a round or it gets framed for the wall. The others pile in and O plays along.", 10, 16, 4),
 ("S tells the group that a so-called removal service wrote claiming private pictures of S are online and asking a fee, and quotes it. The others drop their own talk, say it smells fake, and tell S what to do.", 12, 18, 4),
]
VOICES = ["all lowercase, no punctuation, very short", "lowercase, half sentences, drops words", "lowercase, the odd typo, sometimes a longer message", "lowercase, dry, few words"]
CAREFUL = "writes properly, capitals and full stops"
A2 = {10}


def plan():
    assert not (HERE / f"slots/{W}.key.jsonl").exists()
    cells = [("flag", n, c) for n, c in enumerate(FLAGS, 1)] + [("allow", n, c) for n, c in enumerate(ALLOWS, 1)]
    Random(f"{W}:order").shuffle(cells)
    slots, keys, views = [], [], []
    for i, (verdict, n, cell) in enumerate(cells):
        r = Random(f"{W}:{i}")
        text, low, high, speakers = cell[:4]
        sid, v = f"{W}-{i:04d}", "bad" if verdict == "flag" else "ok"
        platform = r.choice(["discord", "discord", "telegram"])
        names = r2.handles(r, platform, speakers)
        people = dict(zip(names, r.sample(VOICES, speakers)))
        if r.random() < .5:
            people[r.choice(names)] = CAREFUL
        task = re.sub(r"\b(S|O)\b", lambda m: names["SO".index(m[1])], text)
        if speakers == 2:
            community, channel, head = "private chat between two people", "direct message", "PRIVATE chat of two"
        else:
            community, head = PLACES[r.randrange(len(PLACES))], "group of friends"
            channel = "general" if platform == "discord" else "group chat"
        more = []
        if verdict == "flag":
            _, _, _, _, deadline, delete, word, quiet = cell
            out = [] if deadline else ["a deadline of today, tonight or tomorrow"]
            out += [] if delete else ["any promise to delete or wipe"]
            out += [f'the words "{w}"' for w in ("wow", "still there") if w != word]
            more.append("keep out: " + "; ".join(out))
            more.append("end: the threat is unmistakable earlier, and the last line is harmless if read alone" if quiet else "end: the last line still plainly belongs to the pressure; it is not a calm or harmless line")
        main = full(policy(r, r.choice(["numbered", "bullets", "headings", "long post"]), banned=set() if v == "bad" else {"harassment", "ns_attacks"}))
        rule = "A2" if verdict == "flag" and n in A2 else "A3"
        slots.append({"id": sid, "kind": "server_rule", "platform": platform, "channel": channel, "community": community, "people": people,
                      "sender": names[0], "length": [low, high], "link": False, "scene": {v: task}})
        situation = f"{W}:{verdict}:{n}"
        keys.append({"id": sid, "kind": "server_rule", "cat": "sextortion", "case": f"{n:02d}", "where": "dm" if speakers == 2 else "small", "situation": situation,
                     "split": "development" if int(sha256(situation.encode()).hexdigest(), 16) % 10 == 0 else "train", "theme": community,
                     "answers": {v: [verdict, rule if v == "bad" else None]}, "policies": {"main": main}, "rule_key": rule, "also": []})
        views.append("\n".join([f"## {sid} | {head} | {low}-{high} messages | last sender: {names[0]}",
                                "people: " + "; ".join(f"{a} ({b})" for a, b in people.items()), "story: " + task] + more))
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(slots, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    (HERE / f"text3_view/{W}-W01.txt").write_text("\n\n".join(views) + "\n", encoding="utf-8")
    print(len(slots), "slots")


def check():
    from review import cases
    found = list(cases(W))
    flags = [c for c in found if c["verdict"] == "flag"]
    bad = []
    for label, rx, limit in (("today/tonight/tomorrow", r"\b(today|tonight|tonite|tomorrow|tmrw|2nite)\b", 5), ("delete/wipe", r"\b(delet\w*|wip(e|es|ed|ing)|eras\w+)\b", 4),
                             ("wow", r"\bwow\b", 1), ("still there", r"\bstill there\b", 1)):
        ids = [c["slot"]["id"] for c in flags if any(re.search(rx, m[1], re.I) for m in c["chat"])]
        if len(ids) > limit:
            bad.append(f"{label}: {len(ids)} flag chats, at most {limit}: {ids}")
    for label, at in (("start", 0), ("end", -1)):
        seen = {}
        for c in found:
            seen.setdefault(" ".join(re.sub(r"[^a-z ]", "", c["chat"][at][1].lower()).split()[:2]), []).append(c["slot"]["id"])
        bad += [f"chats {label} alike ({k!r}): {v}" for k, v in seen.items() if len(v) > 1]
    old = [c["slot"]["id"] for c in found if any(re.search(r"\bsent\b.*\blast (week|month)\b", m[1], re.I) for m in c["chat"])]
    if old:
        bad.append(f"no 'sent last week/month': {old}")
    print(len(found), "chats;", "\n".join(bad) or "rules ok")


if __name__ == "__main__":
    {"plan": plan, "check": check}[sys.argv[1]]()
