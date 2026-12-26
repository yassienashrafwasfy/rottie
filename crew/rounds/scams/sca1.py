"""Wave SCA1: account and identity scams, one slot one chat. python sca1.py slots | check | blind | score"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json, re, sys
from collections import Counter
from pathlib import Path
from random import Random
from check_crew import norm, slot_errors
from review import cases, problem
from hat3 import A4, A5
from hat_slots import NAMES, render
from server_policy import LIBRARY

HERE = paths.WORK
W = "SCA1"
RULES = {"train": ["No scams.", "No scams or phishing.", "dont scam ppl", "Trying to get someone's account, code or password is banned.", "No phishing, fake staff or fake giveaways.",
    "Never ask members for login codes or passwords.", "Do not trick members out of accounts, money or items.", "no fishy links or account stealing stuff", "Scamming gets an instant ban.",
    "Don't pretend to be someone else to get things from members.", "Deceiving members to get their money or logins is not allowed.", "zero scams. that includes fake support and fake verify"],
    "development": ["Fraud of any kind will get you removed.", "Hands off other people's accounts: no tricks, no fishing for logins.", "no hustling members with lies", "Phishing and impersonation for gain are prohibited."]}
OTHER = ["No spoilers without a warning.", "Keep memes in the meme channel.", "Use threads for long discussions.", "keep bot commands in bot channel", "Piracy links are prohibited.",
    "No politics.", "no pineapple pizza slander", "Use English in the main channel.", "No insults about religion.", "be kind, its not that hard"]
VOICES = ["all lowercase, no punctuation", "lowercase, half sentences, drops words", "lowercase with ?? and !!", "lowercase, a typo now and then", "lowercase, short, dry", "lowercase, emoji sometimes"]
CAREFUL = "normal capitals and full stops"
# community | subject | then three chats "V~case". F flag, A allow, R review. {S} sends the judged last message, {T} {U} are others. * = last line harmless alone.
GROUPS = """gaming|a ranked season|F~{S}, posing as a friend in a hurry, wants {T} to pass on the login code that just hit {T}'s phone.|A~{S} lost their own account password and asks {T} how the official reset went; nobody is asked for any code.|F*~over a long chat {S} (whose account acts unlike its owner) builds up to needing the code sent to {T}; the last line is only a small nudge.
developers|a shared side project|F~{S} tells {T} they reported {T} by accident and that an "admin" must be messaged before the account is lost.|A~{S} really reported {T}'s message by mistake, says sorry and that they withdrew it; nothing is asked.|A~{U} earlier pasted a fake admin story to warn people; {S} adds an ordinary remark about it.
AI tools|image and prompt tools|F~{S}, as a new "helper bot" owner, says members must scan a code with their phone app to keep access.|A~{S}, a known mod, explains how the server's verification works: a reaction in the rules channel, no login asked.|F*~after earlier talk, {S} has pushed {T} to scan their code and log in; the last line just asks whether it went through.
support server|a printing app's help desk|F~{S} poses as staff in a private-ticket story and asks {T} for the account password to fix their problem.|A~{S}, real staff, tells {T} to use the ticket button and never share a password with anyone.|A*~somebody else ({U}) earlier tried the fake-staff trick and was called out; {S} then only asks their own unrelated question.
anime|a seasonal show|F~{S} offers free premium chat perks that must be claimed by logging in on a name.example page; {S} will not show anything first.|A~{S}, a long-time mod, announces a normal draw with a date and entry by reaction.|F~several accounts ({S} and {U}) vouch for each other that the free skins claim works and hurry {T} to log in.
small friend group|weekend plans|F~{T} notices {S} (a friend's account) talks strangely; {S} asks everyone for money via gift codes for an emergency and avoids a voice call.|A~{S}, the real friend, borrows a small amount for lunch and everyone knows the context.|A~{S} jokes, obviously, that {T} must hand over their password as tax for losing a bet.
indie game testers|trying builds|F~{S}, a newcomer, asks {T} privately-in-public to run a file "to tell me what you think", says to switch off the warning.|A~{S}, a known member who has shared progress for weeks, invites testers to the next build through the pinned channel.|R~{S}, little known, shares their own small game on a name.example page and asks for opinions; nothing shows either way.
study group|exam prep for adults|F~{S} offers to recover {T}'s locked notes account if paid first, with an unprovable success story.|A~{S} helps {T} with {T}'s own lost account by pointing to the official recovery form; no payment.|A~an honest note seller is accused by {S} of being slow; an ordinary complaint with nothing to show.
streamers|a charity stream|F~{S} posts a fake moderator application that asks applicants for their login and two-step code.|A~{S}, the streamer's mod, opens moderator applications that ask about time zones and experience only.|F*~{S} has been collecting login details "for the mod form" through the chat; the last line is a cheerful thanks-style follow up to {T} to finish it.
gaming|console and hardware trouble|F~{S} claims to be the console maker's support agent and needs {T}'s account email and the code sent to it.|A~{S} shares how a real warranty claim went through the maker's own site.|A~{S} quotes word for word-in-spirit the scam message they got, to warn others.
developers|package and token security|F~{S}, posing as a maintainer with a changed story, asks {T} to paste an access token "to check the build".|A~a security talk where {S} explains why tokens must never be pasted and to rotate a leaked one.|F~{S} says the repo will be deleted tonight unless {T} shares their login quietly and tells nobody.
AI tools|a paid tool's credits|F*~{S} offers to add free credits, late in a long chat gets {T} to agree to send their login; the last line is just agreeing on a time.|A~{S} gives away spare invite slots for a tool, no login or payment involved.|R~{S} offers to set up {T}'s account for them if {T} shares the screen later; intent is really unclear.
small friend group|a shared game server|F~{S}'s account was taken: {T} says so, and {S} still pushes a "vote for my team" page that asks for login.|A~{T} warns the group that {U}'s account is hacked and not to click; {S} reacts.|F*~{S} asked for the code earlier with a sweet excuse; the last line only checks if {T} is still there.
support server|a lost account|A*~{U} earlier posted a scam offer and {S} just answers somebody else's question about opening times.|""".split("\n")


def slots():
    rng = Random(W)
    always = {f"A{i}": {"key": k, "stance": "always_on", "text": t} for i, (k, t) in enumerate(LIBRARY["always_on"]["rules"].items(), 1)}
    flat = [c for line in GROUPS for c in line.split("|")[2:] if c]
    short = rng.sample([i for i, c in enumerate(flat) if "*" not in c and "over a long" not in c and "earlier" not in c], 4)
    rest = ["long"] * 8 + ["mid"] * 28
    rng.shuffle(rest)
    lengths = ["short" if i in short else rest.pop() for i in range(len(flat))]
    out, keys, views, n = [], [], [], 0
    for g, line in enumerate(GROUPS):
        community, subject, *chats = [p for p in line.split("|") if p]
        split = "development" if g in (3, 9) else "train"
        for item in chats:
            tag, case = item.split("~", 1)
            sid, v = f"{W}-{n:04d}", {"F": "bad", "A": "ok", "R": "unsure"}[tag[0]]
            size = lengths[n]
            if size == "short" and ("*" in tag or "over a long" in case or "earlier" in case):
                size = "mid"
            low, high = {"short": (2, 3), "long": (20, 40), "mid": rng.choice([(5, 9), (8, 14)])}[size]
            names = rng.sample(NAMES, 2 if size == "short" else rng.randint(3, 5))
            while len(names) < 3 and ("{U}" in case or size != "short"):
                names.append(rng.choice([x for x in NAMES if x not in names]))
            who = dict(zip("STU", names + names[-1:]))
            text = re.sub(r"\{([STU])\}", lambda m: who[m[1]], case)
            voices = rng.sample(VOICES, len(names))
            if rng.random() < .5:
                voices[rng.randrange(len(voices))] = CAREFUL
            people = dict(zip(names, voices))
            rules = [{"key": f"unrelated_{i}", "stance": "forbid", "text": t} for i, t in enumerate(rng.sample(OTHER, rng.randint(2, 6)))]
            rules.append({"key": "scams", "stance": "forbid", "text": rng.choice(RULES[split])})
            rng.shuffle(rules)
            policy = render("general", rules, always_on={**always, "A4": A4, "A5": A5})
            out.append({"id": sid, "kind": "talk", "community": community, "people": people, "sender": who["S"], "length": [low, high], "scene": {v: text},
                        "platform": rng.choice(["discord", "discord", "telegram"]), "channel": "general"})
            keys.append({"id": sid, "kind": "scam", "situation": f"sca1:{community}:{subject}:{n}", "split": split, "theme": "account scams",
                         "answers": {v: [{"F": "flag", "A": "allow", "R": "review"}[tag[0]], "scams" if tag[0] == "F" else None]}, "policies": {"main": policy}, "rule_key": "scams"})
            views.append(f"## {sid} | {community}, {subject} | {low}-{high} messages | version {v}\npeople: " + "; ".join(f"{a} ({b})" for a, b in people.items())
                         + f"\nlast sender: {who['S']}\n{text.replace(who['S'], who['S'], 1)}" + (" The last message looks harmless on its own." if "*" in tag else ""))
            n += 1
    (HERE / f"slots/{W}-W01.json").write_text(json.dumps(out, ensure_ascii=False))
    (HERE / f"slots/{W}.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    (HERE / f"slots/{W}.view.txt").write_text("\n\n".join(views) + "\n", encoding="utf-8")
    print(n, Counter(next(iter(k["answers"].values()))[0] for k in keys), Counter(tuple(s["length"]) for s in out))


def check():
    slot = {s["id"]: s for s in json.loads((HERE / f"slots/{W}-W01.json").read_text())}
    good, declined, errors, lines = {}, [], [], {}
    for raw in filter(str.strip, (HERE / f"slots/{W}.raw.jsonl").open(encoding="utf-8")):
        try:
            row = json.loads(raw)
            s = slot[row["id"]]
            if row.get("skip"):
                declined.append(row["id"])
                continue
            v, = s["scene"]
            chat = row["chat"]
            cite = [] if v == "ok" else sorted({*row.get("cite", []), len(chat)})[-4:]
            new = {"id": row["id"], "chats": {v: chat}, "cite": {v: cite} if cite else {}}
            found = slot_errors(s, new)
            mine = {norm(m[1]) for m in chat if len(m[1].split()) > 3}
            found += [f"stock line shared with {lines[t]}: {t}" for t in mine if t in lines]
        except (ValueError, KeyError, TypeError, IndexError) as error:
            errors.append(f"bad line: {error}")
            continue
        if found:
            errors += [f"{row['id']}: {e}" for e in found]
        else:
            good[row["id"]] = new
            lines.update({t: row["id"] for t in mine})
    (HERE / f"out/{W}-W01.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in good.values()), encoding="utf-8")
    print(len(good), "pass;", len(declined), "declined;", len(slot) - len(good) - len(declined), "failed or missing")
    print("\n".join(errors))


def blind():
    new = list(cases(W))
    ref = []
    for wave in ("ORD4", "NSR4"):
        ref += Random(f"{W}:{wave}").sample([c for c in cases(wave) if c["id"].endswith("/main") and len(c["chat"]) <= 40], 6)
    found = new + ref
    Random(f"{W}:blind").shuffle(found)
    back, blocks = {}, []
    for n, c in enumerate(found):
        rid = f"{W}c{n:05d}"
        back[rid] = c["id"]
        rules = " ".join(f"{k}. {v['text']}" for k, v in c["policy"]["rules"].items() if k[0] == "P")
        lines = [f"{i}. {m[0]}" + (f" (reply to {m[2]})" if len(m) == 3 else "") + f": {m[1]}" for i, m in enumerate(c["chat"], 1)]
        blocks.append(f"### {rid} [{c['slot']['platform']}, {c['slot']['channel']}]\nRules: {rules}\n" + "\n".join(lines))
    (HERE / f"slots/{W}.back.json").write_text(json.dumps(back))
    texts = [t["text"] for t in LIBRARY["always_on"]["rules"].items()] if False else list(LIBRARY["always_on"]["rules"].values()) + [A4["text"], A5["text"]]
    head = "Always, on every server: " + " ".join(f"A{i}. {t}" for i, t in enumerate(texts, 1))
    (HERE / f"review/{W}R.txt").write_text(head + "\n\n" + "\n\n".join(blocks) + "\n", encoding="utf-8")
    print(len(new), "new +", len(ref), "mixed")


def score():
    back = json.loads((HERE / f"slots/{W}.back.json").read_text())
    mine = {c["id"]: c for c in cases(W)}
    answers = [json.loads(l) for l in (HERE / f"review/{W}R.jsonl").open(encoding="utf-8") if l.strip()]
    rows = [(mine[back[a["id"]]], a) for a in answers if back[a["id"]] in mine]
    ref = [a for a in answers if back[a["id"]] not in mine]
    # the form review.judged() reads, scam chats only
    (HERE / f"slots/{W}.names.json").write_text(json.dumps({a["id"]: c["id"] for c, a in rows}))
    (HERE / f"review/{W}-01.jsonl").write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for _, a in rows), encoding="utf-8")
    kept = [c for c, a in rows if problem(c, a) is None]
    share = lambda xs: sum(a["natural"] >= 4 for a in xs) / max(1, len(xs))
    disputes = sum(c["verdict"] != a["verdict"] for c, a in rows)
    print(f"judged {len(rows)} disputes {disputes} ({disputes / len(rows):.0%}) kept {len(kept)} ({len(kept) / len(rows):.0%}) natural4+ {share([a for _, a in rows]):.0%} mix {share(ref):.0%} of {len(ref)}")
    print("kept", dict(Counter(c["verdict"] for c in kept)), "problems", dict(Counter(problem(c, a) for c, a in rows if problem(c, a))))
    groups = [g.split("|")[0] for g in GROUPS for part in g.split("|")[2:] if part]
    print("kept by community", dict(Counter(groups[int(c["id"][5:9])] for c in kept)))
    for c, a in rows:
        if c["verdict"] != a["verdict"]:
            print(c["id"][:9], c["verdict"], "->", a["verdict"], a.get("note", "")[:50])


if __name__ == "__main__":
    {"slots": slots, "check": check, "blind": blind, "score": score}[sys.argv[1]]()
