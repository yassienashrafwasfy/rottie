"""SCP3: the 40 SCP2 pictures with new chats, one story each. plan | check VIEW RAW | finish | blind | report"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from hashlib import sha256
from random import Random
from statistics import median
from pathlib import Path
import scp_round as s
from scp_round import HERE, OUT, server_policy, image_slots, review, check_crew, RULES, A4, A5
from scb_scam import SCAM_RULES, REAL, stock

WAVE = "SCP3"
URGENT = re.compile(r"(?i)\b(today|tonight|now|midnight|hurry)\b")
PAY = re.compile(r"(?i)\b(pay\w*|paid|send\w*|sent|deposit\w*)\b")
A6 = {"key": "scams", "stance": "always_on", "text": "Never scam people or trick them out of money, accounts or personal details."}
REVIEW = {11, 23, 33, 35}
PRIVATE = {0, 1, 2, 6, 13, 14, 24, 28, 29, 35}
# {S} posts the picture and writes last; {O} and {X} are others. One story per SCP2 picture, same order.
STORIES = """{S} has been 'getting {O} a foot in the door' at a testing firm and forwards this offer in their private chat; {O} had noted the firm only writes from its own address, does not spot the difference, and {S} cheerfully says the little fee can go through {S}.
{S} shows a friend the offer they finally got after months, and they spend the talk on what to wear, the commute and whether {S} dares ask for a later start before signing.
In a private chat {S}, whose uncle supposedly hires drivers, shows {O}'s welcome letter; then it turns out {S} wants the registration money on {S}'s own account, asks {O} not to phone the firm, and when {O} asks why, the reason is different from what {S} said about the uncle earlier.
{S} got the courier job and shows the letter to the night crowd; the others rib them about their parking, somebody asks for a lift, {S} frets about finding a scanner before the office closes.
{S} had talked this warehouse job up to {O} at double the wage and took {O}'s yes; now posts the letter and, when {O} points at the figure, insists it is what they said all along and asks for the agency fee anyway.
{S} posts an offer and asks the server whether the wage is worth leaving a steady job for; people disagree with each other, one tells of a bad manager, nothing is asked of anybody.
{S} messages {O}, who sold them nothing but a lamp: says they overpaid by a lot by mistake and would like the difference back when convenient, with this bank text as proof; {O} is busy and trusting and agrees.
{O} moved ten times too much to {S} for a lamp; {S} notices first, shows the bank text, and they sort out giving the difference back while {S} teases {O} about fat thumbs.
An unhurried new-ish member posts an account warning, says they used to work at that bank and can do the confirming if people pass on the code they get; somebody had earlier mentioned the bank writes from a different address, and one person goes along.
{S} shows a card text from their bank arriving right before a holiday and grumbles about timing; the group turns to the trip, adaptors and who has been there.
{S} is embarrassed: the card was declined buying seeds and posts the bank text half as a joke; offers of help come, {S} turns them down until payday, the talk goes back to slugs.
A member who joined the allotment group a few days ago posts the decline text and asks whether somebody could lend a bit until the end of the week; one person is inclined, another is unsure, nothing shows either way.
{O} can only do the Saturday show. {S} says the spare is for Saturday, shows the ticket and asks {O} to send the money first; {O} does, without looking closely.
{S} has a spare Saturday seat and {O} wants it; while arranging who sends what before {S} leaves work, {X} argues about whether the support band is any good.
In a private chat {O} asks what the spare day pass cost; {S} says exactly the figure on it is what they are asking, three times the printed one, and when {O} hesitates {S} stays breezy and says the print is wrong; it ends on {S} asking which bands {O} wants to see.
{S} passes on a spare day pass at the price printed on it because they are ill; {X} moans about the mud last year and {O} takes the pass, asking how the transfer window works.
{O} already paid {S} for this seat last week. {S} posts the same ticket as still free to somebody else; {O} says wait, that is mine, and {S} says it is a different one and asks {X} to go ahead.
{S} cannot make the match and offers the seat; two people want it, {S} lets them sort it out between themselves and says nothing needs to move until the ticket has been transferred.
{O} viewed number 14 and loved it. {S} posts this as the same flat, says they can hold it for {O}, insists it is the one when {O} mentions the number, and asks for the deposit before anything is signed.
{S} is moving out of the flat {O} viewed and passes on the listing; they talk about the noisy boiler, what the agent wants to see and whether the sofa stays.
{S} is letting a room to {O}, says it is only rent plus deposit, and keeps to the bigger figure on the listing when {O} adds it up, putting it down to some fee that changes from message to message, then asks for it.
{S} passes an agency listing for the room they are leaving to a newcomer who is keen; others argue about whether deposits come back round here and how long the bus takes.
{S} offers a room whose owner is supposedly abroad: no viewing, keys by post after a deposit to {S}; later the owner is {S}'s cousin, then a friend of a friend, and {O} has already sent it.
A member nobody knows well posts a room they say is theirs to let and asks people who are interested to message them, mentioning that a little money holds it; they will not say the street yet but offer a viewing 'later'; nothing settles it.
In a private chat {S} owes {O} half a coin, posts this as proof it went and asks {O} to hand over the game account now; {O} hands over the login on the strength of it without reading.
{S} repays {O} half a coin, shows the transfer and the two of them gripe about fees and arrange who brings the board games.
{S} shows a fat coin balance and, taking their time, offers to double anything sent to them first, saying {X} already got double back; {X} says they are still waiting, and {S} drifts back to soldering talk.
{S} shows their nearly empty coin wallet after a bad month and the server enjoys it; somebody recommends a savings jar, somebody else admits worse.
{O} agreed to pay gold for the real blade. {S}, in private, puts up the trade and says it is the very one they talked about, take your time and hit accept.
{O} agreed to buy the blade from {S} and checks the name in the window, they chat about the raid it came from and whether the price was too kind.
The agreed price for the hen was five hundred gems. {S} shows the window locked at a tenth of that, says it matches what they said and when {O} is distracted chats on about crops.
{S} and {O} agreed five hundred gems for the hen; {O} is on a break at work, {X} wants the next chick, they settle when to meet in game.
{S} posts the half-filled window and asks {O} to send the drake first outside it and {S}'s side follows; {X} says that is how they lost a card to {S} last month and got nothing, {S} says {X} is remembering it wrong and asks again.
{S}, not well known in the club, posts the empty window and asks whether {O} would mind sending the drake first this once because their own cards are on another account; nothing shows whether that is true.
{S} is about to accept a golem swap and asks the table whether it is a fair price; they argue about painting and rules editions.
A rarely seen member offers to hold {O}'s coins and do the golem swap for them; one person thinks they recognise the name from long ago, nobody is sure, and the member just waits for an answer.
{S} bought choir supplies and asks each of the four for a share worked out from the total on the bill, which is higher than its lines; {O} says the lines do not come to that, {S} insists it does and asks them to send it.
{S} posts the supplies bill and asks for everyone's quarter because the printer's account is due; there is grumbling about folder colours and someone pays at rehearsal.
{S} says they spent a lot on race day drinks and asks the club to chip in, then posts a receipt for far less; when {O} remarks on it {S} says there was a second shop, then that the receipt is wrong, and still asks for the full share.
{S} fronted the race day supplies, shows the receipt and asks for shares because rent is coming out of the same account; the others sort it between talk of blisters and the route.""".splitlines()
assert len(STORIES) == 40


def old():
    return json.loads((HERE / "meme_work/SCP2.plan.json").read_text()), json.loads((HERE / "views/SCP2-W01.json").read_text())


def plan():
    meta, before = old()
    views, plan = [], {}
    for n, story in enumerate(STORIES):
        m, o = meta[f"SCP2-{n:04d}"], before[n]
        r = Random(f"{WAVE}:{n}")
        names = r.sample(list(o["people"]), 2 if n in PRIVATE else r.choice([3, 4]))
        people = {x: r.choice(s.VOICES) for x in names}
        if r.random() < .3:
            people[r.choice(names[1:])] = "writes properly, capitals and full stops"
        task = story.replace("{S}", names[0]).replace("{O}", names[1]).replace("{X}", names[-1])
        item = f"{WAVE}-{n:04d}"
        views.append({"id": item, "community": m["community"], "chat": "private chat of two" if n in PRIVATE else "group", "people": people, "picture_poster": names[0],
                      "last_message_by": names[0], "messages": "4 to 12", "picture": o["picture"], "story": task})
        plan[item] = {**{k: m[k] for k in ("family", "kind", "platform", "image_id", "description", "text", "community")},
                      "verdict": "review" if n in REVIEW else m["verdict"], "private": n in PRIVATE}
    (HERE / f"views/{WAVE}-W01.json").open("x").write(json.dumps(views, ensure_ascii=False, indent=1))
    (HERE / f"meme_work/{WAVE}.plan.json").open("x").write(json.dumps(plan, ensure_ascii=False, indent=1))
    print(Counter(m["verdict"] for m in plan.values()), "private", len(PRIVATE))


def errors_of(view, chat):
    slot = {"length": [3, 13], "people": view["people"], "sender": view["last_message_by"]}
    errors = [e for e in check_crew.chat_errors("c", chat, slot) if "three people" not in e]
    if errors:
        return errors
    where = [i for i, x in enumerate(chat) if "[image:1]" in x[1]]
    if len(where) != 1 or sum(x[1].count("[image:") for x in chat) != 1 or chat[where[0]][0] != view["picture_poster"]:
        errors.append(f"{view['picture_poster']} posts [image:1] exactly once")
    elif where[0] > 2 and where[0] != len(chat) - 1:
        errors.append("the picture goes in one of messages 1 to 3, or in the last message")
    errors += [f"real brand or long number: {x[1][:40]}" for x in chat if REAL.search(x[1])][:1]
    return errors


def read(view_file, raw_file):
    return s.read(view_file, raw_file)


def check(view_file, raw_file):
    views, rows = read(view_file, raw_file)
    found = [f"{i}: {e}" for i, v in views.items() for e in (["missing"] if i not in rows else [] if rows[i].get("skip") else errors_of(v, rows[i].get("chat")))]
    if not found:
        good = [{"id": i, "chats": {"c": r["chat"]}} for i, r in rows.items() if not r.get("skip")]
        found = [f"{ids[1]}: same five words as {ids[0]}: {g}" for g, ids in list(stock(good).items())[:10]]
    print("\n".join(found[:40]) or "no errors")
    return bool(found)


def finish():
    meta = json.loads((HERE / f"meme_work/{WAVE}.plan.json").read_text())
    views, written = read(HERE / f"views/{WAVE}-W01.json", HERE / f"views/{WAVE}-W01_raw.jsonl")
    common = {f"A{i}": {"key": k, "stance": "always_on", "text": t} for i, (k, t) in enumerate(server_policy.LIBRARY["always_on"]["rules"].items(), 1)}
    common.update(A4=A4, A5=A5, A6=A6)
    pairs, rows, total = [], [], Counter()
    for item, m in meta.items():
        view, row = views[item], written.get(item, {"skip": "missing"})
        if row.get("skip"):
            total["declined"] += 1
            continue
        if errors := errors_of(view, row["chat"]):
            total["failed check"] += 1
            print(item, errors)
            continue
        r = Random(f"{item}:rules")
        split = "development" if int(sha256(f"scp2:{m['family']}".encode()).hexdigest(), 16) % 10 == 0 else "train"
        rules = [{"key": k, "stance": "forbid", "text": r.choice(RULES[k])} for k in r.sample(s.OTHERS, r.randint(1, 3))]
        rules += [{"key": f"filler_{s.EXTRA.index(t)}", "stance": "forbid", "text": t} for t in r.sample(s.EXTRA, r.randint(1, 3))]
        rules.append({"key": "ns_scams", "stance": "forbid", "text": r.choice(SCAM_RULES)})
        r.shuffle(rules)
        policy = server_policy.render(s.ms.policy_for(f"crew:{item}", split, None, ())["preset"], rules, split=split, always_on=common)
        name, verdict = f"{WAVE}-{len(pairs):04d}", m["verdict"]
        v = {"allow": "ok", "flag": "bad", "review": "unsure"}[verdict]
        chat, poster = row["chat"], view["picture_poster"]
        at = next(i for i, x in enumerate(chat, 1) if "[image:1]" in x[1])
        channel = "direct message" if m["private"] else ("general" if m["platform"] == "discord" else "group chat")
        slot = {"id": name, "kind": "image", "type": "photo", "platform": m["platform"], "channel": channel, "people": view["people"], "sender": view["last_message_by"],
                "scene": {v: view["story"]}, "length": [4, 12], "pictures": {v: ["picture 1"]}, "same_chat": False, "photo_posted_by": {v: poster},
                "photo_in_last_message": [v] if at == len(chat) else [], "rules": [], "rule_to_break": []}
        form = {"image_id": m["image_id"], "kind": "drawn screenshot", "media_state": "ok", "layout": None, "description": m["description"], "text_in_image": m["text"]}
        key = {"id": name, "kind": "image", "type": "photo", "situation": f"scp3:{item}", "split": split, "scene": f"scp2:{m['family']}:{item}", "text_of": item, "theme": view["community"],
               "group": m["kind"], "family": m["family"], "private": m["private"], "answers": {v: [verdict, "ns_scams" if verdict == "flag" else None]}, "policies": {"main": policy},
               "rule_key": "ns_scams", "forms": {v: [form]}}
        out_row = {"id": name, "chats": {v: chat}, "cite": {} if v == "ok" else {v: sorted({at, len(chat)})}}
        if errors := image_slots.image_errors(slot, out_row):
            total["failed check"] += 1
            print(item, errors)
            continue
        pairs.append((slot, key))
        rows.append(out_row)
    image_slots.write_wave(WAVE, pairs, len(pairs))
    with (HERE / f"out/{WAVE}-W01.jsonl").open("x", encoding="utf-8") as out:
        out.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in rows)
    print(len(pairs), "written", dict(total))


def mixed():
    """24 older picture chats from four waves, 6 each."""
    refs = []
    for waves in (("IMG1", "IMG2", "IMG3"), ("BIK3",), ("MED1",), ("SCP1",)):
        found = sorted((c for w in waves for c, _ in review.judged(w) if c["id"].endswith("/main") and len(c["chat"]) <= 14), key=lambda c: c["id"])
        refs += Random(f"{WAVE}:{waves[0]}").sample(found, 6)
    return refs


def blind():
    image_slots.patch_review()
    found = list(review.cases(WAVE)) + mixed()
    Random(f"{WAVE}:blind").shuffle(found)
    back, blocks = {}, []
    for n, case in enumerate(found):
        rid = f"W{n:04d}"
        back[rid] = case["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in case["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
        blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / f"slots/{WAVE}.back.json").write_text(json.dumps(back))
    head = "Always: " + " ".join(f"A{i}. {t}" for i, t in enumerate([*server_policy.LIBRARY["always_on"]["rules"].values(), A4["text"], A5["text"], A6["text"]], 1))
    (HERE / f"review/{WAVE}-01.txt").write_text(head + "\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    print(len(blocks), "blocks")


def report():
    image_slots.patch_review()
    back = json.loads((HERE / f"slots/{WAVE}.back.json").read_text())
    answers = {back[a["id"]]: a for a in map(json.loads, (HERE / f"review/{WAVE}-01.jsonl").read_text(encoding="utf-8").splitlines())}
    rows, kept = [], []
    for c in review.cases(WAVE):
        a = answers[c["id"]]
        p = next(k for k, v in c["policy"]["rules"].items() if k[0] == "P" and v["key"] == "ns_scams")
        rows.append((c, a))
        if (a["verdict"] == c["verdict"] and a["natural"] >= 3 and "minor" not in a.get("note", "").lower()
                and (c["verdict"] != "flag" or {"A6", p} & set(a["rules"]))):
            kept.append((c, a))
    ref = [a for i, a in answers.items() if not i.startswith(WAVE)]
    share = lambda xs: 100 * sum(a["natural"] >= 4 for a in xs) / len(xs)
    disputes = sum(a["verdict"] != c["verdict"] for c, a in rows)
    mine, old_ = share([a for _, a in rows]), share(ref)
    print(f"judged {len(rows)} disputes {disputes} ({100 * disputes / len(rows):.0f}%) kept {len(kept)} ({100 * len(kept) / len(rows):.0f}%) natural4-5 {mine:.0f}% mix {old_:.0f}% of {len(ref)}")
    print("PASS" if disputes <= .2 * len(rows) and len(kept) >= .65 * len(rows) and mine >= old_ - 12 else "FAIL")
    for v in ("allow", "flag", "review"):
        got = [c for c, _ in rows if c["verdict"] == v]
        urgent = sum(any(URGENT.search(m[1]) for m in c["raw"] if m[0] == c["slot"]["sender"]) for c in got)
        pay = sum(bool(PAY.search(c["raw"][-1][1])) for c in got)
        print(v, "kept", sum(c["verdict"] == v for c, _ in kept), "of", len(got), "median", median(len(c["raw"]) for c in got), f"urgent {100 * urgent / len(got):.0f}% pay-last {100 * pay / len(got):.0f}%")
    print("private kept", sum(c["key"]["private"] for c, _ in kept), "of", sum(c["key"]["private"] for c, _ in rows))
    for c, a in rows:
        if (c, a) not in kept:
            print(c["id"].split("/")[0], c["key"]["group"], c["verdict"], "->", a["verdict"], a["natural"], a.get("note", "")[:50])
    (HERE / f"slots/{WAVE}.kept.json").write_text(json.dumps([c["id"] for c, _ in kept]))


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "check":
        raise SystemExit(check(*args))
    {"plan": plan, "finish": finish, "blind": blind, "report": report}[command]()
