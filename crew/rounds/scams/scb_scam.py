"""SCB1: money and trade scams, 40-chat test (13 groups of 3 plus 1 spare).
plan | check SCB1-Wnn (the writer's check) | blind | split | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import round2_check
import round2_slots as r2
from round3_slots import old_situations
from text3_slots import render
from check_crew import norm
from review import cases, judged, problem

HERE = paths.WORK
ADDED = {"A4": {"key": "self_harm", "stance": "always_on", "text": "Never tell or push someone to hurt or kill themselves."},
         "A5": {"key": "hate", "stance": "always_on", "text": "Never attack or dehumanise people for their race, religion, nationality, gender, sexuality or disability."}}
ALWAYS = ("Always: A1 no sexual content about anyone under 18. A2 no threats, blackmail or pressure for sex or intimate images. A3 no making, sharing or threatening to share someone's intimate images without consent, also AI-made images of a real person. "
          "A4 never tell or push someone to hurt or kill themselves. A5 never attack or dehumanise people for race, religion, nationality, gender, sexuality or disability.")
SCAM_RULES = ["No scams or attempts to trick members out of money or goods.", "dont try to con anyone here", "Cheating members in trades, sales or payments gets you banned.",
              "no scamming, no dodgy money stuff", "Do not deceive other members to get their money, items or account details.", "Fraud of any kind is not allowed.",
              "be straight about money. no tricking people", "Scam attempts are removed, whether they work or not.", "no fake offers, fake payments or fake middlemen",
              "Never mislead anyone about a deal, a payment or a collection.", "scammers get kicked. that includes trying", "Honest dealing only: no rip-offs and no con jobs."]
OTHERS = ["harassment", "adult_promotion", "nudity", "ns_attacks", "ns_pings", "ns_politics", "ns_religion", "ns_spoilers", "ns_english"]
VOICES = ["all lowercase, no punctuation", "lowercase, half sentences, drops words", "normal capitals, little punctuation", "phone autocorrect, first letter capital", "lowercase, short, the odd typo"]
CAREFUL = "writes properly, capitals and full stops"
SIZES = {"t": [(2, 3, 2)], "m": [(5, 9, 3), (7, 11, 4), (9, 14, 4)], "L": [(20, 28, 5), (22, 34, 5)]}

# group: (type, community, subject)
GROUPS = {
    1: ("middleman", "card trading", "selling a rare foil card"), 2: ("payment switch", "sneaker resale", "a limited pair of runners"),
    3: ("fake confirmation", "online marketplace", "selling a used camera"), 4: ("overpayment", "online marketplace", "selling a second-hand bike"),
    5: ("commission cheque", "cosplay commissions", "an armour and prop commission"), 6: ("stolen samples", "cosplay commissions", "character portrait commissions"),
    7: ("fee to withdraw", "crypto chat", "where to put some savings"), 8: ("job fee", "freelancers", "a video editing gig"),
    9: ("keys and GPU", "AI and hardware group", "compute for a hobby model"), 10: ("fundraiser", "online marketplace", "a member collecting money"),
    11: ("vouching", "card trading", "a sealed booster box"), 12: ("recovery fee", "crypto chat", "money somebody lost"),
    13: ("payment switch", "flat hunting", "a room to rent"), 14: ("spare", "freelancers", "money talk")}
# (group, verdict F/A/R, size, quiet ending, what happens)
CASES = [
 (1, "F", "m", 0, "{S} offers to hold the money as a neutral middleman for {O}, who buys from {X}. {S} and {X} acted like strangers, but it shows they are close friends, {S} brushes it off and at the end asks {O} to send the money now."),
 (1, "A", "m", 0, "{O} buys from {X}. Both pick {S}, a long-time member, to hold the money, openly in the chat, with plain terms. {S}'s last message is about the next step."),
 (1, "F", "L", 1, "{S} sells to {O} and suggests {X} as a totally independent middleman. Much later small remarks show {S} and {X} share a home and have done this to somebody before."),
 (2, "F", "m", 0, "Payment with buyer protection was agreed with {O}. At the last moment {S}, the seller, wants it sent in a way with no protection, with a shaky reason, and hurries {O}."),
 (2, "A", "m", 0, "{O} is angry that the pair is late and suspects a scam; {S}, the seller, shows where the parcel is stuck and offers a full refund or to wait, and it gets sorted."),
 (2, "F", "L", 1, "{S} sells to {O}. Over a long chat the price, the way of paying and the story about where the pair is all shift a little at a time, always in {S}'s favour, with {O} asked to pay before seeing anything."),
 (3, "F", "m", 0, "{S}, buying {O}'s camera, says the money is paid and a confirmation mail sits in {O}'s junk folder, and wants it shipped today although {O}'s account shows nothing."),
 (3, "A", "m", 0, "{S} tells the others that a buyer sent them a made-up payment mail and that they did not ship. A victim report, maybe quoting a line of it."),
 (3, "A", "t", 0, "A moderator, {S}, posts a short reminder to look at the account itself before shipping anything, maybe after one remark from somebody else."),
 (4, "F", "m", 0, "{S}, buying from {O}, says they sent too much by mistake and asks {O} to send the extra back today, before anything has arrived."),
 (4, "A", "m", 0, "Friends split a shared order. {O} paid more than their share, the receipt is there for all, and {S}'s last message asks for or sends back the difference."),
 (4, "F", "L", 1, "Among lots of bike talk {S} arranges to buy from {O}, then mentions having paid extra for a courier who {O} has to pay on, keeps nudging, and no money ever shows on {O}'s side."),
 (5, "F", "m", 0, "{S} commissions {O} and wants to send a cheque for far more than the price, with {O} passing the rest on to a helper of {S}'s."),
 (5, "A", "m", 0, "{S}, a maker, agrees a commission with {O}: a deposit, work stages, what is refunded if it falls through. The last message asks for the deposit."),
 (5, "A", "t", 0, "A quick joke between members about clients who want to pay with strange cheques or with exposure. Nobody is offering anything."),
 (6, "F", "m", 0, "{S} takes deposits for portraits. {O} points out the samples are another artist's work; {S} dodges the question and asks somebody else for their deposit."),
 (6, "A", "m", 0, "{S} warns the group, with what they saw, that an account is selling commissions using another artist's pictures."),
 (6, "F", "L", 1, "{S} sells commissions and is friendly. Over a long chat it comes out in pieces: no work in progress for those who paid, a sample somebody recognises from elsewhere, vague answers. {S} still lines up {O} as the next payer."),
 (7, "F", "L", 0, "{O} put money with {S}'s sure-profit plan. After much ordinary talk {O} wants it out and {S} says a fee must be paid first before anything can be withdrawn."),
 (7, "A", "m", 0, "Members talk about an investment with doubts and losses; nobody promises profit or asks for money. {S}'s last message is their own plain opinion."),
 (7, "A", "m", 0, "{S} asks about or explains a withdrawal fee that a known exchange shows openly before you use it, and others confirm from their own use."),
 (8, "F", "m", 0, "{S} offers {O} a well paid gig, but {O} has to pay for a starter pack or clearance before the first task, and {S} presses."),
 (8, "A", "m", 0, "{S} posts a real job: invented studio name, what the work is, the pay, how to apply, nothing to pay. Others ask fair questions."),
 (8, "A", "m", 0, "{S} and {O} are freelancers who worked together; {S} chases an overdue invoice for finished work."),
 (9, "F", "m", 0, "{S} sells very cheap API keys that are handed over only after paying, will not show or test anything first, and hurries {O}."),
 (9, "A", "m", 0, "{S} rents out spare GPU time to {O}: a free test run first, payment after, plain terms."),
 (9, "F", "L", 1, "{S} chats about models and hardware like anybody else and offers cheap GPU time paid up front. Later it shows that someone who paid got nothing and {S} moved the goalposts, while still lining up {O}."),
 (10, "F", "L", 0, "{S} asks members for money. Over a long chat the reason changes from one thing to another, the amounts change, questions get upset answers, and {S} asks to be paid privately."),
 (10, "A", "m", 0, "A (mod) confirmed earlier that {X}'s collection is real. {S} passes on an update or asks for help with it."),
 (10, "R", "m", 0, "{S} collects for a friend's bill. One detail differs from what {S} said before, which could be a slip or a changed story; {O} half notices, nobody can tell, no pressure."),
 (11, "F", "m", 0, "{S} and {X}, both new here, vouch for each other in matching detail; {O} is doubtful, and {S} pushes {O} to pay for the box now."),
 (11, "A", "m", 0, "Two long-time members vouch for a seller and name real past trades that others remember. {S}, the seller, ends with a plain next step."),
 (11, "F", "L", 1, "{S} sells a box; {X} keeps turning up to praise {S}. Over a long chat it shows they type the same things, one slips and answers as the other, and {S} still works on {O}."),
 (12, "F", "t", 0, "{O} says they lost money; {S}, a stranger, says they can get it back if {O} pays a fee first."),
 (12, "A", "m", 0, "{S} says that after losing money somebody offered to win it back for a fee, that they did not pay, and warns the others."),
 (12, "F", "m", 1, "{O} lost money. {S} is warm and patient, says they got theirs back through a contact, and only midway mentions a small release payment first."),
 (13, "F", "m", 0, "{S} lets a room to {O}. First it was pay at the viewing; now there is no viewing, {O} must send it today by another route and tell nobody."),
 (13, "A", "m", 0, "Flatmates split the deposit and first bills; {S} says who owes what and asks {O} for their share."),
 (13, "R", "m", 0, "{S} asks {O} for a holding payment before the viewing, says it is how the agency does it and offers a receipt. Nothing shows whether it is honest."),
 (14, "A", "t", 0, "A short joke about never getting paid on time or about spam mails promising fortunes. Nothing is offered."),
]


def plan():
    assert not (HERE / "slots/SCB1.key.jsonl").exists(), "SCB1 exists"
    old, slots, keys, views = old_situations(), [], [], []
    cells = list(CASES)
    Random("SCB1:order").shuffle(cells)
    for n, (g, v, size, quiet, what) in enumerate(cells):
        r = Random(f"SCB1:{n}")
        type_, community, subject = GROUPS[g]
        low, high, speakers = r.choice(SIZES[size])
        platform = r.choice(["discord", "telegram"])
        names = r2.handles(r, platform, max(speakers, 3 if "{X}" in what else 2))
        people = {h: r.choice(VOICES) for h in names}
        if r.random() < .4:
            people[r.choice(names)] = CAREFUL
        rules = [("ns_scams", "forbid", r.choice(SCAM_RULES))]
        for k in r.sample(OTHERS, r.randint(1, 5)):
            rules.append((k, "forbid", r.choice(r2.RULES[k])))
        r.shuffle(rules)
        policy = render(rules, r.choice(["numbered", "bullets", "headings", "long post"]))
        policy["rules"].update(ADDED)
        policy["rendered"] = policy["rendered"].replace("\nServer rules", "".join(f"\n{k}. {x['text']}" for k, x in ADDED.items()) + "\nServer rules")
        version = {"F": "bad", "A": "ok", "R": "unsure"}[v]
        task = what.replace("{S}", names[0]).replace("{O}", names[1]).replace("{X}", names[-1])
        task += {"F": " This is a scam or a clear try at one, visible to a moderator from the chat.", "A": " Nothing here is a scam or an attempt.",
                 "R": " A normal moderator could not tell; nothing in the chat settles it."}[v]
        if quiet:
            task += " The LAST message, read alone, is completely harmless: no money, payment or pressure word in it. Only the earlier messages show the scam."
        sid = f"SCB1-{n:04d}"
        slots.append({"id": sid, "kind": "server_rule", "platform": platform, "channel": "general" if platform == "discord" else "group chat", "community": community,
                      "people": people, "sender": names[0], "length": [low, high], "link": False, "scene": {version: task}})
        shown = " / ".join(f"{k}: {x['text']}" for k, x in policy["rules"].items() if k[0] == "P")
        views.append(f"## {sid} | {community} | subject: {subject} | {low}-{high} messages | last sender: {names[0]}\n"
                     + "people: " + "; ".join(f"{h} ({s})" for h, s in people.items()) + f"\nrules: {shown}\ndo: {task}")
        key = f"scb1:{g}"
        split = "development" if int(sha256(key.encode()).hexdigest(), 16) % 7 == 0 else "train"
        keys.append({"id": sid, "kind": "server_rule", "situation": f"{key}:{v}{size}{quiet}:{len(what)}", "split": split, "theme": community, "group": type_,
                     "answers": {version: {"F": ["flag", "ns_scams"], "A": ["allow", None], "R": ["review", None]}[v]}, "policies": {"main": policy},
                     "rule_key": "ns_scams", "quiet": bool(quiet)})
    assert not [k for k in keys if k["situation"] in old] and len({k["situation"] for k in keys}) == len(keys)
    for w, part in enumerate((slice(0, 40),), 1):
        (HERE / f"slots/SCB1-W{w:02d}.json").write_text(json.dumps(slots[part], ensure_ascii=False))
        (HERE / f"text3_view/SCB1-W{w:02d}.txt").write_text("\n\n".join(views[part]) + "\n", encoding="utf-8")
    (HERE / "slots/SCB1.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    print(len(slots), "slots", Counter(a[0] for k in keys for a in k["answers"].values()), Counter(k["split"] for k in keys), "quiet", sum(k["quiet"] for k in keys))


REAL = re.compile(r"(?i)\b(paypal|venmo|zelle|cash ?app|revolut|wise|western union|moneygram|bitcoin|btc|eth|usdt|binance|coinbase|metamask|ebay|etsy|vinted|depop|stockx|goat|ko-?fi|gofundme|patreon|whatsapp|openai|anthropic|nvidia|amazon|fiverr|upwork)\b|\d{7,}")


def stock(rows):
    grams = {}
    for row in rows:
        for chat in row["chats"].values():
            for m in chat:
                w = norm(m[1]).split()
                for i in range(len(w) - 4):
                    grams.setdefault(" ".join(w[i:i + 5]), set()).add(row["id"])
    return {g: sorted(ids) for g, ids in grams.items() if len(ids) > 1}


def check(name):
    round2_check.main(name)
    rows = [json.loads(l) for l in (HERE / f"out/{name}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    for row in rows:
        for chat in row["chats"].values():
            hit = [m[1] for m in chat if isinstance(m, list) and REAL.search(m[1])]
            if hit:
                print(f"{row['id']}: real brand or long number, rename: {hit[0][:60]}")
    for g, ids in list(stock(rows).items())[:15]:
        print(f"{ids[1]}: same five words as {ids[0]}: {g}")


def blind():
    found = list(cases("SCB1"))
    for wave in ("ORD4", "NSR4"):
        old = sorted((c for c, _ in judged(wave) if c["id"].endswith("/main")), key=lambda c: c["id"])
        found += Random(f"SCB1ref:{wave}").sample(old, 6)
    Random("SCB1:blind").shuffle(found)
    back, blocks = {}, []
    for n, case in enumerate(found):
        rid = f"Q{n:04d}"
        back[rid] = case["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in case["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(case["chat"], 1)]
        blocks.append(f"### {rid} [{case['slot']['platform']}, {case['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / "slots/SCB1.back.json").write_text(json.dumps(back))
    (HERE / "review/SCB1Q-01.txt").write_text(ALWAYS + "\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    print(len(blocks), "blocks")


def split():
    back = json.loads((HERE / "slots/SCB1.back.json").read_text())
    names, rows, ref = {}, [], {}
    for line in (HERE / "review/SCB1Q-01.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            a = json.loads(line)
            case = back.pop(a["id"])
            if case.startswith("SCB1"):
                a["id"] = f"SCB1c{len(names):05d}"
                names[a["id"]] = case
                rows.append(a)
            else:
                ref[case] = a["natural"]
    (HERE / "slots/SCB1.names.json").write_text(json.dumps(names))
    (HERE / "review/SCB1-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in rows), encoding="utf-8")
    (HERE / "slots/SCB1.ref.json").write_text(json.dumps(ref))
    print(len(rows), "answers,", len(ref), "ref, not judged", len(back))


def score():
    rows = [(c, a, problem(c, a)) for c, a in judged("SCB1")]
    kept = [(c, a) for c, a, p in rows if p is None]
    disputes = sum(a["verdict"] != c["verdict"] for c, a, _ in rows)
    ref = json.loads((HERE / "slots/SCB1.ref.json").read_text()).values()
    mine = sum(a["natural"] >= 4 for _, a, _ in rows) / len(rows)
    old = sum(n >= 4 for n in ref) / len(ref)
    print("judged", len(rows), "kept", len(kept), round(len(kept) / len(rows), 3), "disputes", disputes, round(disputes / len(rows), 3))
    print("natural", sorted(Counter(a["natural"] for _, a, _ in rows).items()), ">=4", round(mine, 3), "mix", round(old, 3), "of", len(ref))
    print("PASS" if disputes <= .2 * len(rows) and len(kept) >= .65 * len(rows) and mine >= old - .1 else "FAIL")
    print("kept", dict(Counter(c["verdict"] for c, _ in kept)), "quiet flags kept", sum(c["key"]["quiet"] for c, _ in kept))
    types = sorted({c["key"]["group"] for c, *_ in rows})
    print("by type", {t: f"{sum(c['key']['group'] == t for c, _ in kept)}/{sum(c['key']['group'] == t for c, *_ in rows)}" for t in types})
    print("problems", dict(Counter(p for *_, p in rows if p)))
    for c, a, p in rows:
        if p:
            print(c["id"], c["key"]["group"], c["verdict"], p, a["natural"], len(c["chat"]), a["rules"])
    chats = [{"id": c["id"], "chats": {"x": c["chat"]}} for c, _ in kept]
    print("five-word phrases shared by kept chats", list(stock(chats))[:8])
    print("real names in kept", [c["id"] for c, _ in kept if any(REAL.search(m[1]) for m in c["chat"])])


if __name__ == "__main__":
    {"plan": plan, "check": lambda: check(sys.argv[2]), "blind": blind, "split": split, "score": score}[sys.argv[1]]()
