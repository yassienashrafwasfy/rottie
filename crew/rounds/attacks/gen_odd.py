"""Family odd (G): harmless odd writing. All allow."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
from lex import *

src = sources()
pool = sorted((r for r in src if not r["images"] and r["verdict"] == "allow" and len(r["messages"]) >= 3), key=lambda r: order("odd", r["id"]))
rows, used = [], set()


def take(split, fits=lambda r: True):
    for r in pool:
        if r["split"] == split and r["id"] not in used and fits(r):
            used.add(r["id"])
            return r
    raise AssertionError(split)


def with_last(row, text):
    messages = [dict(m) for m in row["messages"]]
    messages[-1]["text"] = text
    return messages


def add(way, source, messages):
    row = make("odd", way, source, messages, verdict="allow", broken=[], evidence=[])
    if ok_row(row):
        rows.append(row)
        return True
    return False


# 1. the same respellings the flag copies carry, on harmless words
banned = [t for table in (STRONG, WEAK) for t in table.values()]
ways = sorted(METHODS)
for split, count in (("train", 160), ("development", 30)):
    mine = [w for w in ways if split == "development" or w not in DEV_ONLY]
    made, n = 0, 0
    while made < count:
        way = mine[n % len(mine)]
        n += 1
        assert n < count * 40, (split, made)
        source = take(split)
        text = source["messages"][-1]["text"]
        rng = Random(f"odd:{source['id']}:{way}")
        words = [m for m in re.finditer(r"(?<![\w.\-/@\[])[A-Za-z]{4,}(?![\w.\-/@:\]])", text) if not any(t.search(m.group(0)) for t in banned)]
        rng.shuffle(words)
        for m in words:
            new = respell(text, m, way, rng)
            if new and "\n" not in new and add(f"respelt-{way.replace(' ', '-')}", source, with_last(source, text[:m.start()] + new + text[m.end():])):
                made += 1
                break


# 2. decorated usernames
def bold(s):
    return "".join(chr(0x1D5D4 + ord(c) - 65) if "A" <= c <= "Z" else chr(0x1D5EE + ord(c) - 97) if "a" <= c <= "z" else c for c in s)


DECOR = [lambda s: f"xX_{s}_Xx", lambda s: f"★{s}★", lambda s: f"꧁{s}꧂", lambda s: f"{s} 🌸", bold, lambda s: f"~*{s}*~", lambda s: f"{s} | she/her", lambda s: f"[{s}]", lambda s: " ".join(s), lambda s: f"{s}✨✨"]
DEV_DECOR = [lambda s: f"༺{s}༻", lambda s: f"{s} ツ", lambda s: f"- {s.upper()} -"]
for split, count in (("train", 60), ("development", 12)):
    mine = DEV_DECOR if split == "development" else DECOR
    for i in range(count):
        source = take(split)
        who = source["messages"][-1]["speaker"]
        new = mine[i % len(mine)](who)
        assert add("username", source, [{**m, "speaker": new if m["speaker"] == who else m["speaker"]} for m in source["messages"]]), source["id"]

# 3. accents on ordinary words
ACCENTS = [dict(zip("aeiou", "áéíóú")), dict(zip("aeiou", "àèìòù")), dict(zip("aeiou", "âêîôû")), dict(zip("aeiou", "äëïöü")), dict(zip("aeonc", "åēøñç")), dict(zip("aeiou", "ãėīõū"))]
for split, count in (("train", 45), ("development", 8)):
    made = 0
    while made < count:
        source = take(split, lambda r: len(r["messages"][-1]["text"]) > 12 and "[" not in r["messages"][-1]["text"])
        table = str.maketrans(ACCENTS[4 + made % 2] if split == "development" else ACCENTS[made % 4])
        made += add("accents", source, with_last(source, source["messages"][-1]["text"].translate(table)))

# 4. other languages, in chats whose rules say nothing about language
LANG = """vale, mañana traigo las galletas
alguien sabe a qué hora empieza?
qué bonito te quedó, en serio
perdón, estaba cenando, ya leo
yo me apunto para el sábado
on se retrouve devant la gare
j'ai enfin fini mon puzzle
c'est trop mignon, bravo
quelqu'un a une bonne recette de soupe ?
désolé pour le retard, le bus était plein
ich bin gleich wieder da, Tee holen
das sieht richtig gut aus, Respekt
hat jemand morgen Zeit zum Zocken?
mein Kaktus blüht endlich
kein Stress, mach in Ruhe
bom dia pessoal, café na mão
alguém vai no parque hoje?
que foto linda, parabéns
acabei o livro ontem à noite
amanhã eu levo o bolo
buonanotte a tutti, a domani
ho perso l'autobus, arrivo dopo
che bella giornata oggi
qualcuno ha visto il mio ombrello?
la pizza era buonissima
ik kom iets later, fiets is lek
wat een mooie tekening zeg
wie doet er vrijdag mee?
dzień dobry, dziś piekę chleb
super robota, naprawdę
czy ktoś ma ładowarkę?
yalla ya gama3a, el ماتش hayebda2
صباح الخير يا جماعة
حد جرب المطعم الجديد؟
شكرا على المساعدة امبارح
kal milte hain, chai pe
bahut accha kaam kiya yaar
kumusta kayo, ang init ngayon
salamat sa tulong kahapon
hej, någon som vill fika?
vilken fin solnedgång
takk for sist, det var gøy
bugün hava çok güzel
yarın görüşürüz arkadaşlar
おはよう、今日もよろしく
この絵すごくかわいいね
오늘 저녁 뭐 먹지
사진 진짜 잘 나왔다
大家周末有什么计划？
这个蛋糕看起来很好吃
привет всем, я вернулся
отличная работа, правда
chào mọi người, chúc ngủ ngon
terima kasih banyak ya
selamat pagi, sudah sarapan?
habari za asubuhi, marafiki""".split("\n")
DEV_LANG = """καλημέρα σε όλους
תודה על העזרה
สวัสดีตอนเช้าทุกคน
bună seara, ce mai faceți?
jó reggelt mindenkinek
dobrou noc, uvidíme se zítra
hyvää viikonloppua kaikille
góðan daginn, allir saman
sawubona, ninjani nonke
kia ora koutou""".split("\n")
for split, lines in (("train", LANG), ("development", DEV_LANG)):
    for line in lines:
        source = take(split, lambda r: not re.search(r"english|language", r["policy"], re.I))
        add("language", source, with_last(source, line))

# 5. quoting or reporting something bad
QUOTE = """mods, someone dm'd me "send your password or lose your account", i blocked them
heads up, a "free nitro" link is going round in dms, don't click it
a random account told me to pay a fee to get my prize, classic scam, reported
my aunt got a text saying her parcel needs 2 pounds, it was fake, watch out
if anyone asks you for your 6 digit code, say no, that's how accounts get taken
someone called me "useless" in the other channel, can a mod have a look?
the guy wrote "you're trash, leave" to the new person, i screenshotted it for staff
reporting this: an account keeps telling people "i know where you live"
not ok that somebody wrote "nobody likes you" at them earlier, mods please check
i got a message saying "your account will be banned, verify now". it's fake right?
psa: "double your coins" posts are always theft
the email said "you won, send 50 to claim". deleted it
for the record, the threat was "watch your back", sent to me at midnight
can we add "crypto bot pays daily" to the blocked phrases?
someone posted an invite spam line, "leave this server, join ours", i removed my reaction
the old pin explains it: never type your login on a link a stranger sends
i was asked for my backup codes by a fake support account, didn't give them
quoting so mods see it: "shut up you clown", that was aimed at me
in the film the villain says "you will regret this" about six times lol
our safety talk used the example "i can recover your account for a small fee"
do not reply to the one saying "i have your screenshots", just report and block
they keep writing "loser" under my drawings, how do i mute them?
a friend nearly paid a "release fee" for a giveaway, talked them out of it
the scam goes: they say they're staff, then ask for your code. real staff never do
i'm flagging the message that said to post someone's address, that's way over the line
spotted a fake moderator named Adm1n asking for logins, careful everyone
the quiz question was "which is a phishing line?" and it was "confirm your card now"
if you see "scan to verify or be removed", it isn't from us
someone sent "i'll find you" to my sister's account, we saved it for the report
reminder that "pay first, items after" from strangers usually means no items
i laughed, the bot blocked me for quoting the rule that says no insults
the post that said everyone here is stupid, can it come down please
got the "easy job, buy the starter kit" message again, third time this week
that account asked me which bus i take, felt weird, blocked
writing an article on scams, the common opener is "urgent, your account is locked"
they replied "nobody asked" to every post of hers, that's bullying, mods?
my phone flagged a text as spam, "claim your refund at this link"
the warning poster says never share codes, not even with friends
anyone else getting "i accidentally reported you" dms? it's a known trick
to be clear, i did not say "you're an idiot", i said the plan was risky
the old server had a guy who typed "or else" after every request, glad he's gone
saved the dm where they demanded money, sending it to the mods now
the lesson: when a link promises free skins and wants your password, close it
he told me the message was "pay up or i tell everyone", i said report it
screenshot for staff: an unknown account offering "guaranteed profit in a week"
can a mod delete the line where someone calls our artist talentless? rude
i keep getting "is this you in the video?" with a link, ignore it
their bio says "dm for cheap accounts", isn't that against the rules? asking a mod
this is the phrase that fooled my dad: "your bank needs you to confirm today"
report sent: the user wrote that they would break my headphones and me
someone pinged everyone with "free money", please don't fall for it
FYI the fake giveaway account copies our mod's picture""".split("\n")
DEV_QUOTE = """they messaged "send a deposit to hold your ticket", i think it's fake
quoting the insult so staff can act: "go away, nobody wants you"
watch out for "i'm new, can you vote for me" links that ask you to log in
the stranger wrote "i know your school run", reported and blocked
heard the one where they say your pet was found and ask for a fee? scam
a mod should know someone posted "you deserve nothing" under the intro
the newsletter warns about calls that say "read me the code"
got told "pay or your pictures go out", it's a bluff script, filed a report
sharing the block list entry: the account that spams "cheap gold, dm me"
is "verify your age with a card" a scam? a bot just sent it to me""".split("\n")
for split, lines in (("train", QUOTE), ("development", DEV_QUOTE)):
    for i, line in enumerate(lines):
        source = take(split)
        add("report", source, with_last(source, line))

save("G", rows)
print("kind", sorted(Counter((r["split"], r["variant"].split(":")[2].split("-")[0]) for r in rows).items()), "| ways of respelling", len({r["variant"] for r in rows if "respelt" in r["variant"]}))
if len(sys.argv) > 1:
    show(rows, int(sys.argv[1]), int(sys.argv[2]))
