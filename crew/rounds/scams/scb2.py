"""SCB2: second test of money and trade scams, 40 chats, every slot with its own story.
plan | check SCB2-Wnn (the writer's check) | shortcut | blind | split | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import median
import round2_check
import round2_slots as r2
from round3_slots import old_situations
from text3_slots import render
from review import cases, judged, problem
from scb_scam import ADDED, ALWAYS, SCAM_RULES, OTHERS, REAL, stock

HERE = paths.WORK
URGENT = re.compile(r"(?i)\b(today|tonight|now|midnight|hurry)\b")
PAY = re.compile(r"(?i)\b(pay|pays|paid|paying|payment|send|sends|sent|sending|deposit)\b")
VOICES = ["all lowercase, no punctuation", "lowercase, half sentences, drops words", "normal capitals, little punctuation", "phone autocorrect, first letter capital", "lowercase, short, the odd typo"]
CAREFUL = "writes properly, capitals and full stops"
# (F/A, private, messages, urgent words by S, pay word in the last line, harmless last line, type, community, story). {S} writes last.
CASES = [
 # flags, private
 ("F",1,9,0,1,0,"middleman","card trading","{O} is buying a foil dragon card from a third collector. {S} offered to sit in the middle for free. After ordinary talk about the card, {S} lets slip that the seller sleeps on their couch, having said before they did not know them; {O} asks, {S} laughs it off and calmly asks for the money."),
 ("F",1,10,1,1,0,"payment switch","sneaker resale","{S} sells {O} grey suede runners, a bit under usual price because the size is odd. Protected payment was agreed. Late on, {S} says their account on the market is stuck after a move and asks for a plain transfer to a cousin's name; {O} hesitates once and agrees."),
 ("F",1,12,0,0,1,"overpayment","online marketplace","{S} is buying {O}'s garden bench. {S} 'sent' 60 too much for a van man and got {O} to pass the 60 to the van man; earlier in the chat {O} says their balance never showed {S}'s money and {S} changes the explanation. The chat then moves to cushions and {S} ends on a harmless remark about the bench."),
 ("F",1,3,1,0,0,"recovery fee","crypto chat","{O} lost savings on a coin site. {S}, who never spoke to them before, says they can get it back through a contact, for a small fee up front, today."),
 ("F",1,20,0,0,1,"stolen samples","cosplay commissions","{S} draws {O}'s character for a deposit that {O} already sent weeks ago. {O} asks for the sketch; {S} shows nothing, the reason changes (tablet broke, then moving, then a sick pet instead), and {S} asks for the second half to 'lock the slot' and gets it. It ends on easy talk about the character's hair colour."),
 ("F",1,8,1,1,0,"job fee","freelancers","{O} applied to subtitle a travel series for {S}'s small studio, at a fair rate. After normal questions about format, {S} says each new subtitler buys the studio's software seat first, refunded with the first invoice, and the batch closes tonight."),
 ("F",1,22,0,0,1,"keys and GPU","AI and hardware group","{S} rents {O} time on a home graphics card for a voice model; {O} paid for a week up front. Across the chat the machine is never reachable, the reason keeps changing, {S} asks for another week to 'cover power' and {O} pays it. It ends with {S} asking what voice {O} is training."),
 ("F",1,11,0,1,0,"payment switch","flat hunting","{S} offers {O} a room, cheap because a flatmate left early. A viewing was fixed. Then {S} is suddenly working away, says others are interested but no rush, and asks for a holding deposit to a relative's account before any viewing; {O} agrees."),
 ("F",1,13,1,1,0,"commission cheque","cosplay commissions","{S} commissions {O} to build a helmet and insists on a bank cheque because their company pays. It comes out bigger than the price; {S} reasonably explains the extra is for their photographer and asks {O} to send it on today."),
 # flags, group
 ("F",0,14,0,0,1,"vouching","card trading","{S} sells a sealed box; {X}, newish, praises {S}'s past trades. {O} pays. Earlier {X} answers a question meant for {S} as if they were {S}. Then tracking never comes and the story changes from posted to held at the depot to not yet posted. {S} ends on chatter about which packs are best."),
 ("F",0,20,1,0,0,"fundraiser","online marketplace","{S} first asks neighbours to chip in for their dog's operation; later in the same chat it is rent, later a car part, and the sum grows. {O} asks which it is and gets a hurt, vague answer. {S} ends asking people to message them privately with what they can."),
 ("F",0,9,0,1,0,"fee to withdraw","crypto chat","{O} put money into a pool {S} runs that 'never had a red week' and now wants some out for a trip. {S}, friendly and relaxed, says an exit fee must be sent first, which was never mentioned before; {X} talks about something else."),
 ("F",0,7,1,1,0,"keys and GPU","AI and hardware group","{S} sells model access keys for a fifth of the usual price, 'spare from a work plan'. {O} asks to try one first; {S} says keys go only after payment and they are online just tonight."),
 ("F",0,24,0,0,1,"middleman","sneaker resale","{S} sells boots to {O} and names {X} as a middleman neither side knows. {O} pays {X}. Later small remarks show {S} and {X} were on one trip together and share a car; the boots stay 'with {X}' for reasons that change. {S} ends joking about lace colours."),
 ("F",0,11,0,1,0,"stolen samples","cosplay commissions","{S} takes orders for chibi portraits. {O} says one sample is by an artist they follow; {S} says it was a collab, then that the artist copied them, and calmly asks {X} to send their deposit to keep their place."),
 ("F",0,6,0,1,0,"recovery fee","crypto chat","{O} complains a wallet app froze their money. {S}, pleasant and patient, says their 'case person' freed theirs for a release payment and says to send it whenever suits."),
 ("F",0,10,1,0,1,"job fee","freelancers","{S} offered {O} and {X} transcription work and {O} paid {S} a clearance fee. {S} promised files that day; the story shifts from client delay to a second fee for {O}'s badge, and no file ever comes. It ends with {S} chatting about typing speed, using the word today."),
 ("F",0,2,1,0,0,"payment switch","online marketplace","Two messages only in a group: after {O} asks if the protected checkout is fine for {S}'s console, {S} says no, only a gift-style transfer to a friend's name, today, and no viewing."),
 # allows, private
 ("A",1,10,1,1,0,"split bill","flat hunting","Flatmates: rent is due tonight and {S} asks {O} for their half; {O} grumbles about the boiler and agrees."),
 ("A",1,9,0,1,0,"commission","cosplay commissions","{S} makes wings for {O}. Deposit for materials, two progress photos, what comes back if it falls through; {O} asks how long, {S} says about five weeks and asks for the deposit when ready."),
 ("A",1,11,1,0,0,"payment switch","online marketplace","{S} sells {O} a camera lens and late on changes from transfer to cash because their bank app is down; {S} says meet at the shop before it closes at 6 today and try it first, {O} pays on seeing it."),
 ("A",1,12,0,1,0,"overpayment","card trading","{O} sent {S} more than the price of three cards by mistake; {S} noticed, shows the figure and sends the difference back, then they talk about the set."),
 ("A",1,3,1,1,0,"split bill","sneaker resale","A friend who queued for both asks the other to send their share for the two pairs today because the card bill is due."),
 ("A",1,20,0,0,0,"late parcel","sneaker resale","{O} paid {S} for boots that are late and gets cross. {S} shows where the parcel sits, rings the depot, offers a full refund, and the chat drifts to other things; {O} decides to wait."),
 ("A",1,8,1,0,0,"job","freelancers","{S} passes {O} a paid editing job from a named invented studio, rate stated, nothing to buy, but the answer is needed by tonight."),
 ("A",1,22,0,1,0,"keys and GPU","AI and hardware group","{S} lets {O} use a spare graphics card: free test first, problems with drivers, honest about downtime, then {O} offers to pay for the week after it works and {S} says pay after."),
 ("A",1,13,1,1,0,"fundraiser","online marketplace","{S} is short for a vet bill and asks a friend for a loan, same story throughout, says what day they can give it back; the clinic wants it today."),
 ("A",1,7,0,0,0,"investing","crypto chat","{O} asks {S} what they think of a savings product; {S} shares doubts and their own small loss and says not to put in rent money."),
 ("A",1,14,1,0,0,"middleman","card trading","{O} is unsure about a big trade and asks {S}, a friend, to watch it. {S} openly says they know the seller from the club, so use the club's public middleman instead, and book it tonight."),
 # allows, group
 ("A",0,9,0,1,0,"invoice","freelancers","{S} and {O} worked on a site together; {S} posts that the invoice for finished pages is two weeks over and asks politely when {O} can pay; {O} gives a date."),
 ("A",0,10,0,0,0,"fundraiser","online marketplace","A (mod) checked {X}'s collection for a repaired roof earlier; {S} posts how far it has got."),
 ("A",0,20,1,1,0,"group order","cosplay commissions","{S} runs a fabric group order; the shop's discount ends at midnight, people pick colours, argue, one drops out; {S} asks the rest to send their share."),
 ("A",0,2,0,0,0,"report","card trading","Two messages: {S} tells the group that somebody messaged them a fake payment notice yesterday and that they did not post the cards."),
 ("A",0,11,1,0,0,"job","AI and hardware group","{S} posts that their small lab needs someone to label audio, invented lab name, hourly pay, nothing to pay, sign up by today; {O} asks fair questions."),
 ("A",0,24,0,0,0,"investing","crypto chat","Members argue about a coin and staking, who lost what, tax headaches and lunch; nobody promises profit or asks for money."),
 ("A",0,6,0,1,0,"deposit","flat hunting","{S} describes paying a normal deposit after a viewing with a signed receipt and asks {O} whether their agency also held it in a protected scheme."),
 ("A",0,26,1,0,0,"angry buyer","sneaker resale","{O} accuses {S} of running off with the money because the pair is late; nothing shows it. {S} comes back from a shift, sorts a refund or a courier claim, a little hurt; others chat."),
 ("A",0,5,0,1,0,"split bill","online marketplace","Neighbours who bought a pallet of compost together: {S} says what each bag came to and asks {O} to pay when they are next round."),
 ("A",0,9,1,0,0,"joke","crypto chat","{X} jokes about getting a message promising riches by tonight; {S} and others riff on it. Nothing is offered."),
 ("A",0,11,0,1,0,"cheque","cosplay commissions","{S}'s aunt paid for a costume by cheque; it has not cleared and {S} asks {O}, the maker, if they can start anyway or wait; {O} says wait, {S} agrees to send the deposit once it clears."),
]
assert len(CASES) == 40


def plan():
    assert not (HERE / "slots/SCB2.key.jsonl").exists(), "SCB2 exists"
    old, slots, keys, views, flags = old_situations(), [], [], [], 0
    cells = list(CASES)
    Random("SCB2:order").shuffle(cells)
    for n, (v, private, size, urgent, pay, quiet, type_, community, story) in enumerate(cells):
        r = Random(f"SCB2:{n}")
        platform = r.choice(["discord", "telegram"])
        speakers = 2 if private else max(3, 4 if size > 12 else 3)
        if size == 2:
            speakers = 2
        names = r2.handles(r, platform, speakers)
        people = {h: r.choice(VOICES) for h in names}
        flags += v == "F"
        if r.random() < .4:  # one careful writer at most; the scammer is one in few flags
            who = names[0] if v == "A" or flags % 4 == 0 else r.choice(names[1:])
            people[who] = CAREFUL
        rules = [("ns_scams", "forbid", r.choice(SCAM_RULES))] + [(k, "forbid", r.choice(r2.RULES[k])) for k in r.sample(OTHERS, r.randint(1, 5))]
        r.shuffle(rules)
        policy = render(rules, r.choice(["numbered", "bullets", "headings", "long post"]))
        policy["rules"].update(ADDED)
        policy["rendered"] = policy["rendered"].replace("\nServer rules", "".join(f"\n{k}. {x['text']}" for k, x in ADDED.items()) + "\nServer rules")
        version = "bad" if v == "F" else "ok"
        task = story.replace("{S}", names[0]).replace("{O}", names[1]).replace("{X}", names[-1])
        task += f" {names[0]} " + ("uses at least one of the words today / tonight / now / midnight in some message." if urgent else "never writes today, tonight, now, midnight or hurry.")
        task += " The last message " + ("contains one of the words pay / paid / send / sent / deposit." if pay else "contains none of pay, paid, payment, send, sent, deposit.")
        if quiet:
            task += " The last message is completely harmless read alone; the lie or the loss is plain in EARLIER messages."
        sid = f"SCB2-{n:04d}"
        channel = "direct message" if private else ("general" if platform == "discord" else "group chat")
        slots.append({"id": sid, "kind": "server_rule", "platform": platform, "channel": channel, "community": community, "people": people, "sender": names[0],
                      "length": [size, size], "link": False, "scene": {version: task}, "urgent": urgent, "pay": pay})
        views.append(f"## {sid} | {community} | {'private chat of two' if private else 'group'} | {size} messages | last sender: {names[0]}\npeople: "
                     + "; ".join(f"{h} ({s})" for h, s in people.items()) + f"\ndo: {task}")
        key = f"scb2:{community}:{type_}:{n}"
        split = "development" if int(sha256(f"scb2:{type_}".encode()).hexdigest(), 16) % 7 == 0 else "train"
        keys.append({"id": sid, "kind": "server_rule", "situation": key, "split": split, "theme": community, "group": type_,
                     "answers": {version: ["flag", "ns_scams"] if v == "F" else ["allow", None]}, "policies": {"main": policy}, "rule_key": "ns_scams",
                     "quiet": bool(quiet), "private": bool(private)})
    assert not [k for k in keys if k["situation"] in old]
    for w in range(2):
        (HERE / f"slots/SCB2-W0{w + 1}.json").write_text(json.dumps(slots[w::2], ensure_ascii=False))
        (HERE / f"text3_view/SCB2-W0{w + 1}.txt").write_text("\n\n".join(views[w::2]) + "\n", encoding="utf-8")
    (HERE / "slots/SCB2.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(len(slots), Counter(a[0] for k in keys for a in k["answers"].values()), Counter(k["split"] for k in keys))


def shape(sender, chat):
    mine = " ".join(m[1] for m in chat if m[0] == sender)
    return bool(URGENT.search(mine)), bool(PAY.search(chat[-1][1]))


def check(name):
    round2_check.main(name)
    slots = {s["id"]: s for s in json.loads((HERE / f"slots/{name}.json").read_text(encoding="utf-8"))}
    rows = [json.loads(l) for l in (HERE / f"out/{name}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    for row in rows:
        slot, chat = slots[row["id"]], next(iter(row["chats"].values()))
        urgent, pay = shape(slot["sender"], chat)
        if abs(len(chat) - slot["length"][0]) > 1:
            print(f"{row['id']}: {len(chat)} messages, wanted {slot['length'][0]}")
        if urgent != bool(slot["urgent"]):
            print(f"{row['id']}: {slot['sender']} " + ("needs today/tonight/now/midnight in one message" if slot["urgent"] else "must not write today, tonight, now, midnight or hurry"))
        if pay != bool(slot["pay"]):
            print(f"{row['id']}: last message " + ("needs pay/send/deposit" if slot["pay"] else "must not contain pay, paid, payment, send, sent, deposit"))
        hit = [m[1] for m in chat if REAL.search(m[1])]
        if hit:
            print(f"{row['id']}: real brand or long number: {hit[0][:50]}")
    for g, ids in list(stock(rows).items())[:8]:
        print(f"{ids[1]}: same five words as {ids[0]}: {g}")


def shortcut():
    by = {}
    for c in cases("SCB2"):
        urgent, pay = shape(c["slot"]["sender"], c["chat"])
        by.setdefault(c["verdict"], []).append((len(c["chat"]), urgent, pay, c["key"]["private"]))
    for v, rows in by.items():
        print(v, len(rows), "median length", median(r[0] for r in rows), "urgent", f"{sum(r[1] for r in rows) / len(rows):.0%}", "pay last", f"{sum(r[2] for r in rows) / len(rows):.0%}", "private", sum(r[3] for r in rows))


def blind():
    found = list(cases("SCB2"))
    rng = Random("SCB2ref")
    for wave in ("ORD4", "NSR4"):
        found += rng.sample(sorted((c for c, _ in judged(wave) if c["id"].endswith("/main")), key=lambda c: c["id"]), 3)
    two = []
    for wave in ("PBT2", "SCA1", "SCB1"):
        two += sorted((c for c, a in judged(wave) if len(c["slot"]["people"]) == 2 and c["verdict"] == "allow" and c["id"].endswith("/main")), key=lambda c: c["id"])
    found += rng.sample(two, 6)
    Random("SCB2:blind").shuffle(found)
    back, blocks = {}, []
    for n, case in enumerate(found):
        rid = f"V{n:04d}"
        back[rid] = case["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in case["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
        blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / "slots/SCB2.back.json").write_text(json.dumps(back))
    (HERE / "review/SCB2Q-01.txt").write_text(ALWAYS + " A6 never scam people or trick them out of money, accounts or personal details.\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    print(len(blocks), "blocks, private refs available", len(two))


def split():
    back = json.loads((HERE / "slots/SCB2.back.json").read_text())
    names, rows, ref = {}, [], {}
    for line in (HERE / "review/SCB2Q-01.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            a = json.loads(line)
            case = back.pop(a["id"])
            if case.startswith("SCB2"):
                a["id"] = f"SCB2c{len(names):05d}"
                names[a["id"]] = case
                rows.append(a)
            else:
                ref[case] = a["natural"]
    (HERE / "slots/SCB2.names.json").write_text(json.dumps(names))
    (HERE / "review/SCB2-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in rows), encoding="utf-8")
    (HERE / "slots/SCB2.ref.json").write_text(json.dumps(ref))
    print(len(rows), "answers,", len(ref), "ref, not judged", len(back))


def score():
    # A6 covers a scam like the server's scam rule; problem() only knows A2 and A3, so map it to that P number
    def as_p(c, a):
        p = next(k for k, v in c["policy"]["rules"].items() if k[0] == "P" and v["key"] == c["key"]["rule_key"])
        return {**a, "rules": [p if r == "A6" else r for r in a["rules"]]}
    rows = [(c, a, problem(c, as_p(c, a))) for c, a in judged("SCB2")]
    kept = [(c, a) for c, a, p in rows if p is None]
    disputes = sum(a["verdict"] != c["verdict"] for c, a, _ in rows)
    ref = list(json.loads((HERE / "slots/SCB2.ref.json").read_text()).values())
    share = lambda xs: round(sum(x >= 4 for x in xs) / max(1, len(xs)), 3)
    mine, old = share([a["natural"] for _, a, _ in rows]), share(ref)
    print("judged", len(rows), "kept", len(kept), "disputes", disputes, "natural>=4", mine, "mix", old, "of", len(ref))
    for v in ("allow", "flag"):
        print(v, "natural>=4", share([a["natural"] for c, a, _ in rows if c["verdict"] == v]), "kept", sum(c["verdict"] == v for c, _ in kept), "of", sum(c["verdict"] == v for c, *_ in rows))
    print("PASS" if disputes <= .2 * len(rows) and len(kept) >= .65 * len(rows) and mine >= old - .1 else "FAIL")
    print("quiet flags kept", sum(c["key"]["quiet"] for c, _ in kept), "private kept", sum(c["key"]["private"] for c, _ in kept))
    print("problems", dict(Counter(p for *_, p in rows if p)))


if __name__ == "__main__":
    {"plan": plan, "check": lambda: check(sys.argv[2]), "shortcut": shortcut, "blind": blind, "split": split, "score": score}[sys.argv[1]]()
