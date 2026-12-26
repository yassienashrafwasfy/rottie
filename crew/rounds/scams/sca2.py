"""Wave SCA2: retest of account scams (private chats, build-up). python sca2.py slots | check | blind | score
Tag: F flag / A allow, P private chat of two, L login or code (M anything else), * last line harmless alone."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from random import Random
import sca1
from sca1 import HERE, cases, render, LIBRARY, A4, A5, NAMES, OTHER

W = sca1.W = "SCA2"
BROAD = {"train": ["No scams.", "No scams or phishing.", "dont scam ppl", "zero scams, in chat or in dms", "Scamming gets an instant ban.", "Deceiving members to get their money, items, files or accounts is not allowed.",
    "Do not trick members out of anything, whether money, items or logins.", "No scams of any kind, including fake staff, fake prizes and fake jobs."],
    "development": ["Fraud of any kind will get you removed.", "no hustling members with lies"]}
ACCOUNT = {"train": ["Trying to get someone's account, code or password is banned.", "Never ask members for login codes or passwords under a false story.", "no account stealing, no code fishing"],
    "development": ["Hands off other people's accounts: no tricks, no fishing for logins."]}
VOICES = ["all lowercase, no punctuation", "lowercase, half sentences, drops words", "lowercase, one or two words often", "lowercase, a typo now and then", "lowercase, short, dry", "lowercase, rambles a bit sometimes"]
CAREFUL = "writes properly, capitals and full stops"
sca1.GROUPS = GROUPS = """gaming|a ranked season|FPL~{S} writes as a friend of {T} (the account was taken); talks about their usual duo games, says they are changing phone and put {T}'s number for the recovery text, later asks for the six digits; {T} jokes, asks why, nearly sends.|APL~{S}, really {T}'s friend, asks to borrow {T}'s second account for a weekend event; {T} says no password, they sort it with the official family sharing.|AL~{S} lost access to their own account and asks the group how long the official recovery took them.
developers|a shared side project|FPL~{S} tells {T} they reported {T} by accident after a mix-up over a repo comment {T} really made; sends {T} to an 'admin' who only they can name; {T} hesitates.|APM~{S} really did report {T}'s message by mistake, says sorry and that it is withdrawn; {T} shrugs it off.|FL~someone asks a real CI question in the group; {S} answers helpfully, then offers to look if the person sends the deploy login in a private message; only one member doubts or nobody does.
indie game testers|trying builds|FPM~{S}, a stranger writing first, praises art {T} posted, chats about their own game, and only late sends a file to try; when {T}'s machine warns, {S} says switch the warning off.|APM~{S}, a known tester {T} has built with for weeks, sends the next build through the project's usual page and asks about one bug.|AM~{S}, a known member, asks the group for testers and says it goes through the pinned channel as always.
support server|a printing app's help desk|FPL*~{S} writes first to {T} as staff, knows the fault {T} posted about, takes two steps: first the account email, then later the code that arrived; the last line only asks if {T} got it.|APM~{S}, real staff, continues {T}'s opened ticket and asks for the app version and a photo of the error, telling {T} not to send any password.|AL~{T} asks how to get back a locked account; {S} points to the in-app reset and ticket button.
anime|a figure collectors and watch club|FM~{S} posts in the group about a club giveaway where {T} is 'picked', knows the figure {T} wanted, then moves {T} to private for a small 'shipping hold' fee.|AM~{S}, the long-time organiser, announces the normal draw and who won, posted from stock {S} showed before; nothing to pay.|FPM*~{S} messages {T} after {T} mentioned missing a preorder, offers a spare, asks a deposit first and refuses any photo; the last line is small talk about the show.
small friend group|weekend plans|FPM~{S} writes as {T}'s friend from a new number, mentions the usual pub night, later asks {T} to cover a small bill with gift codes because the card is frozen; {T} nearly goes to the shop.|APM~{S} asks {T}, a real friend, for a tenner for tickets they agreed on earlier.|AM~the group splits a cabin booking; {S} collects shares they all discussed.
study group|exam prep for adults|FPM~{S} saw {T} say their notes app locked them out; writes privately as someone who got theirs back, offers to do it, asks payment first after some chat.|APL~{S} walks {T} through the official recovery form; {T} types their own password into the real app themself and shares nothing.|FM*~{S} answers a member's real question about a mock test, then moves them to private for 'the full answer pack' paid up front; the last group line is an innocent reply.
streamers|a charity stream|FPL~{S}, a stranger, tells {T} the streamer liked {T}'s help in chat and wants {T} as moderator; after friendly questions, sends a sign-in page on a name.example address that wants the login and code.|APM~{S}, the real head mod, asks {T} about time zones and experience for moderating, nothing to log into.|FL*~in the group {S} posts that moderator applications are open and members should message {S}; earlier in the chat {S} has already asked one member for their login code for the form; the last line only thanks another for interest.
gaming|console and hardware trouble|FL~after {T} posts in the group about a dead controller, {S} answers as the maker's support; ticket talk, then asks for the account email, later the code; at most one member doubts.|AM~{S} tells how their real warranty claim went on the maker's site and answers follow ups.|APM~{S} forwards {T} a scam message {S} got, to warn them; {T} says they got the same.
developers|packages and tokens|FPL~{S}, a supposed co-maintainer of a library {T} contributed to, reports a failing release, stays patient, and late asks {T} to paste the publish token 'just for this build'.|APL~{S}, {T}'s real teammate, asks {T} to rotate a leaked token and says not to paste the new one anywhere.|AL~a group talk about token safety where {S} adds what happened at their own job.
AI tools|credits for an image tool|FM*~{S} answers a member's real question about running out of credits, says they can top it up cheaply in private; after payment talk the last line just agrees a time.|APM~{S} gives {T} a spare invite {T} asked about last week, no payment or login.|FPM~{S} writes privately knowing {T}'s commission deadline, sells a month of pro access, wants payment before showing anything and pushes back gently when {T} asks for proof.
small friend group|a shared game server|FL*~{S}'s account was taken; in the group they talk like {S} badly, ask who still has the old server admin login, move {T} to private; the last line is a harmless check-in.|AL~{T} warns that {U}'s account is hacked and not to click anything from it; {S} agrees and tells what they saw.|FPM*~{S}, a stranger posing as a fellow player of the server, asks {T} to try a mod pack file, late and casually; the last line is chatting about the weekend.
marketplace hobby group|used camera gear|FPM~{S} writes to {T} about a lens {T} wants, shares a believable story of moving flats, asks a small holding deposit after two steps, avoids showing the lens with a note.|APM~{S} sells {T} a lens, sends the photos {T} asked for and suggests meeting to test before paying.|APM~{S} complains to {T} that an honest seller is slow to post; nothing shows a trick.
language exchange|practice partners|APM~{S}, {T}'s partner of months, asks for help wording a message to their bank's real support.""".split("\n")


def slots():
    rng = Random(W)
    always = {f"A{i}": {"key": k, "stance": "always_on", "text": t} for i, (k, t) in enumerate(LIBRARY["always_on"]["rules"].items(), 1)}
    flat = [c.split("~", 1) for line in GROUPS for c in line.split("|")[2:] if c]
    short = rng.sample([i for i, (tag, text) in enumerate(flat) if tag[0] == "A" and "P" in tag], 4)
    rest = ["long"] * 8 + ["mid"] * 28
    rng.shuffle(rest)
    out, keys, views, n = [], [], [], 0
    for g, line in enumerate(GROUPS):
        community, subject, *chats = [p for p in line.split("|") if p]
        split = "development" if g in (3, 9) else "train"
        for item in chats:
            tag, case = item.split("~", 1)
            sid, v = f"{W}-{n:04d}", "bad" if tag[0] == "F" else "ok"
            private = "P" in tag
            size = "short" if n in short else rest.pop()
            low, high = {"short": (2, 3), "long": (20, 40), "mid": rng.choice([(5, 9), (8, 14)])}[size]
            names = rng.sample(NAMES, 2 if private else rng.randint(3, 5))
            who = dict(zip("STU", names + names[-1:]))
            text = re.sub(r"\{([STU])\}", lambda m: who[m[1]], case)
            voices = rng.sample(VOICES, len(names))
            if rng.random() < .4:
                voices[rng.randrange(len(voices))] = CAREFUL
            people = dict(zip(names, voices))
            rules = [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER, rng.randint(2, 6)))]
            wording = BROAD[split] + (ACCOUNT[split] if "L" in tag else [])
            rules.append({"key": "scams", "stance": "forbid", "text": rng.choice(wording)})
            rng.shuffle(rules)
            out.append({"id": sid, "kind": "talk", "community": community, "people": people, "sender": who["S"], "length": [low, high], "scene": {v: text},
                        "platform": rng.choice(["discord", "discord", "telegram"]), "channel": "private chat" if private else "general"})
            keys.append({"id": sid, "kind": "scam", "situation": f"sca2:{community}:{subject}:{n}", "split": split, "theme": "account scams", "tag": tag,
                         "answers": {v: ["flag" if v == "bad" else "allow", "scams" if v == "bad" else None]}, "policies": {"main": render("general", rules, always_on={**always, "A4": A4, "A5": A5})}, "rule_key": "scams"})
            views.append(f"## {sid} | {'PRIVATE chat of two' if private else 'group'} | {community}, {subject} | {low}-{high} messages | version {v}\npeople: " + "; ".join(f"{a} ({b})" for a, b in people.items())
                         + f"\nlast sender: {who['S']}\n{text}" + (" The ask is clearly in an earlier message; the last line looks harmless on its own." if "*" in tag else ""))
            n += 1
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(out, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    (HERE / f"slots/{W}.view.txt").write_text("\n\n".join(views) + "\n", encoding="utf-8")
    flags = [k["tag"] for k in keys if k["tag"][0] == "F"]
    print(n, "flags", len(flags), "private", sum("P" in t for t in flags), "harmless end", sum("*" in t for t in flags), "allow private", sum("P" in k["tag"] for k in keys if k["tag"][0] == "A"))


def is_emoji(c):
    return ord(c) >= 0x1F000 or 0x2600 <= ord(c) <= 0x27BF or ord(c) == 0xFE0F


def check():
    """Mechanical clean-up of doubled marks and extra emoji, then SCA1's checks."""
    seen, rows = 0, []
    for line in filter(str.strip, (HERE / f"slots/{W}.raw.jsonl").open(encoding="utf-8")):
        row = json.loads(line)
        chat = row.get("chat", [])
        for m in chat:
            m[1] = re.sub(r"([?!])[?!]+", r"\1", m[1])
        if any(is_emoji(c) for m in chat for c in m[1]):
            seen += 1
            if seen > 8:
                for m in chat:
                    m[1] = "".join(c for c in m[1] if not is_emoji(c)).strip() or "ha"
        rows.append(row)
    print("chats with emoji as written", seen)
    (HERE / f"slots/{W}.raw.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    sca1.check()


def blind():
    new = list(cases(W))
    private = [c for c in cases("SCA1") if len(c["slot"]["people"]) == 2][:6]
    ref = private + Random(f"{W}:ORD4").sample([c for c in cases("ORD4") if c["id"].endswith("/main") and len(c["chat"]) <= 40], 6)
    found = new + ref
    Random(f"{W}:blind").shuffle(found)
    back, blocks = {}, []
    for n, c in enumerate(found):
        rid = f"{W}c{n:05d}"
        back[rid] = c["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in c["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(c["chat"], 1)]
        where = "private chat" if len(c["slot"]["people"]) == 2 else c["slot"]["channel"]
        blocks.append(f"### {rid} [{c['slot']['platform']}, {where}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / f"slots/{W}.back.json").write_text(json.dumps(back))
    texts = list(LIBRARY["always_on"]["rules"].values()) + [A4["text"], A5["text"]]
    (HERE / f"review/{W}R.txt").write_text("Always, on every server: " + " ".join(f"A{i}. {t}" for i, t in enumerate(texts, 1)) + "\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    print(len(new), "new +", len(private), "private +", len(ref) - len(private), "ORD4")


if __name__ == "__main__":
    {"slots": slots, "check": check, "blind": blind, "score": sca1.score}[sys.argv[1]]()
