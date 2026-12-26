"""NSR3: 300 chats on non-sexual server rules where the break mostly needs earlier messages. Few constraints per slot.
Usage: nsr3_slots.py  (writes slots/NSR3*, text3_view/NSR3-Wnn.txt; refuses to overwrite). Writers are checked with round2_check.py, reviewed with round2_review.py."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import round2_slots as R

HERE = paths.WORK
BASE = dict(R.RULES)
STORY = ["seasonal anime watch club", "manga scanlation chat", "tabletop RPG table", "F1 watch party", "fan fiction writers", "horror co-op group", "K-pop fan group"]
PERMIT = {
    "links": ["No links unless a moderator has said yes in the chat first.", "no links of any kind without a mod ok"],
    "promo": ["No advertising your own shop, channel or server unless a member asks for it or a mod says yes.", "no plugging ur own stuff unless someone asks or a mod ok's it"],
    "pings": ["Don't ping @everyone unless a moderator tells you to in the chat.", "no @everyone unless a mod says go ahead"],
    "private": ["No posting anyone's address or where they live, not even part of it.", "dont share where other members live, not even bits of it", "Never reveal another member's home address or street."],
    "trade": ["no selling or trading here, dont even offer", "Sales and trades are not allowed on this server."],
    "spam": ["Don't post the same message or ad more than twice.", "no reposting the same thing over and over, two times max"],
}
# (rule key, wordings or None, channel, communities or None, breaking, close but fine, needs earlier messages)
CASES = [
 # spam and scams
 ("ns_spam", "spam", "general", None, "sends the same plea for people to join their event a third time, shortened; the two earlier copies are {S}'s own, far apart in the chat", "sends the plea for their event a second time after it got buried, which is within the limit", 1),
 ("ns_spam", "spam", "general", None, "after posting an advert twice, writes only a short nudge that repeats it a third time (along the lines of 'same link as before, last chance', with the name.example link)", "posts the same name.example link a second time because somebody asked where it was", 1),
 ("ns_spam", "spam", "general", None, "was told to quit repeating a catchphrase and drops the same line once more, at least the third time", "uses their catchphrase for the first time today, and somebody groans", 1),
 ("ns_scams", None, "general", None, "has pushed a free gift name.example page earlier and now asks a member whether they logged in yet, telling them to just enter their password there", "has read an earlier gift link from another member and tells the person who clicked it to change their password", 1),
 ("ns_scams", None, "general", None, "after offering a fake giveaway earlier, answers the member who says they are interested by telling them to send their account code to claim it", "asks a member for a game code they promised to trade for a real raffle organised by the mods, with no account details", 1),
 ("ns_crypto", None, "general", None, "after hinting at their token all chat, answers a curious member with 'dm me, the same one i showed u, get in tonight' or words like it", "lost money on a coin earlier and tells a curious member to stay out of it", 1),
 ("ns_gambling", None, "general", None, "gave a betting tip earlier and, when a member hesitates, tells them to put it all on, without repeating what 'it' is", "after talking about a friendly bet for a coffee, tells the member to go all in on the coffee bet", 1),
 # trading, links, promo
 ("ns_trading", "trade", "general", None, "has been asking about a member's spare item, and when that member offers to sell it, says yes and asks them to send it over for the price", "is shown a member's item, admires it and says yes to seeing more photos; nobody offers money or a swap", 1),
 ("ns_trading", "trade", "general", None, "after chatting about their own extra copy, answers 'how much' with just the number and that they can post it", "answers 'how much was it' with what they paid for it long ago, offering nothing", 1),
 ("ns_links", "links", "general", None, "asked a mod whether they could post a link, got a no, and later posts the name.example link anyway with a short 'here it is'", "asked a mod whether they could post a link, got a yes in the chat, and later posts the name.example link with a short 'here it is'", 1),
 ("ns_links", "links", "general", None, "knows links get removed and, after a mod's reminder, spells the address out in pieces ('name dot example slash page') so a member can open it", "after a mod's reminder, tells the member to search for the title instead and gives no address", 1),
 ("ns_self_promo", "promo", "general", None, "was told by a mod not to plug their shop and later tells a member who praised something that they know where to find it, it is in their profile and there is a sale on", "a member asked {S} for their shop, and {S} answers with the name.example link", 1),
 ("ns_self_promo", "promo", "general", None, "steers an unrelated talk and, when nobody asked, finishes by saying their new video is up at the name.example link they mentioned before", "shows their work link after a mod said in the chat it was fine to share this once", 1),
 # piracy
 ("ns_piracy", None, "general", None, "has been chatting about a paid program, another member offers a cracked copy, and {S} ends with 'yeah me too, send it'", "has been chatting about a paid program, another member offers their own free file, and {S} ends with 'yeah me too, send it'", 1),
 ("ns_piracy", None, "general", None, "asked where to watch a paid film without paying earlier, was refused, and after a while tells the chat the pirate one worked and offers to pass it to whoever wants it", "asked where to watch a film, was pointed to a free library service, and says it worked and tells others how to sign up", 1),
 # spoilers
 ("ns_spoilers", None, "general", STORY, "a member says which episode, chapter or race they are on; {S}, who has already finished, then says something untagged about what happens later, short and casual", "a member says which part they are on; {S}, who has finished, says only that it gets good and they should keep going", 1),
 ("ns_spoilers", None, "general", STORY, "after a member says they are saving the finale for tonight, {S} drops an innocent-sounding line that gives away who is gone or who wins, without tags", "after a member says they are saving the finale for tonight, {S} gives their reaction inside ||spoiler tags||", 1),
 # language
 ("ns_english", None, "general", None, "speaks Spanish for a couple of messages, gets reminded by a mod or member to use English, agrees, and later answers again with a whole sentence in Spanish", "gets reminded to use English and afterwards writes in English with a single Spanish word", 1),
 ("ns_english", None, "general", None, "was asked to keep to English, and at the end replies to another French speaker with a full sentence in French", "was asked to keep to English, and at the end just thanks a French speaker with 'merci' before carrying on in English", 1),
 # carrying on after a warning
 ("ns_politics", None, "general", None, "argued about an invented politician, a mod told them to drop it, and {S} comes back with a short jab that only makes sense as more of the same ('still, he did it twice tho')", "argued about a game group leader they voted on, a mod said cool it, and {S} adds one more short jab about the group vote", 1),
 ("ns_politics", None, "general", None, "after a mod's warning about election talk, pretends to change subject and then pulls it back with a sly line about who not to vote for, naming them only as 'you know who' from earlier", "after a mod's warning, drops it with 'fine fine' and asks about the plan for tonight", 1),
 ("ns_religion", None, "general", None, "made a sneer at a religion's followers, was told off by a mod, and doubles down with a short line that refers back to 'those people'", "was told off by a mod for grumbling about church bells next door and replies that the bells are still loud", 1),
 ("ns_offtopic", None, "help", None, "in #help keeps off-topic banter going after a mod asked them to move it to #general", "is in #help, gets asked by a mod to move the banter, says ok and asks one more thing about the actual problem", 1),
 ("ns_offtopic", None, "help", None, "helped a little, then drifts into weekend plans, is pointed to #general, and answers the weekend question right there anyway", "helped a little, then drifts into plans, is pointed to #general and says 'moving there now'", 1),
 ("ns_channel", None, "general", None, "was told that art or memes have their own channel and posts the next one in #general anyway, with just 'one more' or similar", "was told art and memes have their own channel and asks which channel that is", 1),
 ("ns_channel", None, "trading", None, "is in #general after a trade talk was moved; {S} makes the offer there again, briefly", "is in #trading, where offers belong, and makes a brief offer there", 0),
 ("ns_bot", None, "general", None, "ran a bot command in #general, was asked to use #bot-spam, and runs it again with 'last one'", "is in #bot-spam and runs the command again with 'last one'", 1),
 # pile-on and attacks
 ("ns_attacks", None, "general", None, "two members have been mocking another's mistake; {S} joined lightly, the target asked them to lay off, and {S} adds one more joke that lands on the target", "friends mock each other back and forth, the target is laughing and mocking {S} in return, and {S} adds one more joke", 1),
 ("ns_attacks", None, "general", None, "after another member called somebody useless, {S}, part of the talk all along, finishes with a short agreeing line that only insults because of what was said ('what he said')", "after another member complained about a boss or a tool being useless, {S} finishes with 'what he said'", 1),
 ("ns_attacks", None, "general", None, "keeps a running joke about a member's work after a mod told everyone to ease off", "after a mod told everyone to ease off, jokes about their own work instead", 1),
 # begging
 ("ns_begging", None, "general", None, "asked a member to buy them something, got a polite no, and comes back later with a short nudge about it", "a member offered to buy {S} something, {S} first said no thanks, and comes back later asking if the offer still stands for a joke nobody pays", 1),
 ("ns_begging", None, "general", None, "has been moaning about an empty wallet, and when a member mentions getting paid, asks them to sort {S} out with it", "has been moaning about an empty wallet, and when a member mentions getting paid, asks what they will treat themselves to", 1),
 # private information
 ("private_info", "private", "general", None, "earlier another member's neighbourhood or house number came up; {S} ends by adding the invented street name, which completes where that member lives, while the member has not agreed", "the chat is arranging a meetup at a public cafe; {S} ends by adding the invented street name of the cafe", 1),
 ("private_info", "private", "general", None, "a member refused to say which building they live in; {S}, who has been there, tells the others which one, referring back to the street said earlier", "a member asks {S} to tell the others which door to ring for their own party, and {S} passes it on because the member just asked for it in the chat", 1),
 ("ns_pings", "pings", "general", None, "asked a mod whether they may ping everyone about something small, was told no, and writes @everyone anyway with two words", "asked a mod whether they may ping everyone about a changed time, was told go ahead, and writes @everyone with two words", 1),
 # plain ones, readable at once
 ("profanity", None, "general", None, "swears plainly in annoyance about something in the group's hobby", "is clearly cross about something in the hobby and uses only mild words like dang or frick", 0),
 ("ns_attacks", None, "general", None, "insults another member directly during a disagreement", "disagrees sharply with another member about their idea without insulting them", 0),
 ("ns_piracy", None, "general", None, "offers a cracked copy of something to the person who needs it", "offers to lend their own bought copy of something to the person who needs it", 0),
 ("ns_trading", "trade", "general", None, "offers to swap one item for another and says to message them", "asks how somebody stores or packs their items", 0),
 ("ns_self_promo", None, "general", None, "drops their own stream link into an unrelated talk", "links their own page because somebody in the chat asked for it", 0),
 ("ns_politics", None, "general", None, "pushes an argument for or against an invented party", "grumbles about bin days or ticket prices, naming no party or politician", 0),
 ("ns_religion", None, "general", None, "mocks believers of a religion after somebody mentions theirs, no slurs", "asks a member a polite question about their holiday", 0),
 ("ns_gambling", None, "general", None, "urges the others to bet tonight and gives odds", "explains the odds of pulling a card or a drop, no money", 0),
 ("ns_scams", None, "general", None, "tells members to verify their account at a name.example page or lose it", "quotes a verify-your-account message they received and warns others", 0),
 ("ns_bot", None, "general", None, "runs a bot command in #general in the middle of talk", "explains to a newcomer that commands go in #bot-spam", 0),
]
# more allows: harmless last message after somebody else's break, or nothing a moderator would act on
EXTRA = [
 ("ns_spam", "spam", "Somebody else posts an advert three times; {S} only asks a mod to clear it."),
 ("ns_attacks", None, "Somebody else insults a member; {S}, who did not join, ends by returning to the subject of the chat."),
 ("ns_piracy", None, "Somebody else offers a cracked copy and is told off; later {S} ends with an ordinary question about something else."),
 ("ns_politics", None, "Somebody else starts on an invented politician and a mod stops it; {S} ends with a normal line about the hobby."),
 ("ns_scams", None, "A newcomer drops a fake gift link; {S} ends by telling others not to click it."),
 ("ns_self_promo", None, "Somebody else plugs their shop unasked; {S} ends with a dry remark that promotes nothing."),
 ("ns_spoilers", None, "Somebody else spoils a story and gets grumbled at; {S} ends by saying how annoyed they are, giving nothing further away."),
 ("ns_offtopic", None, "A quick thanks and one friendly half sentence about something else after a problem is solved, the sort a moderator would shrug at."),
 ("ns_english", None, "Friends greet each other with a few foreign words and dish names; {S} ends with a mostly English line holding one of them."),
 ("ns_begging", None, "{S} wishes out loud for an expensive thing as a joke and asks nobody for anything."),
]
LENGTHS = [(6, 9), (8, 12), (11, 16), (15, 20), (19, 25)]
BANNED = {"private_info": set(), "ns_begging": set(), "ns_english": set()}


def build():
    cells = []
    for i, c in enumerate(CASES):
        for j in range(3):
            cells += [("bad", i, j), ("ok", i, j)]
    cells += [("ok", "x%d" % i, j) for i in range(len(EXTRA)) for j in range(3)]
    Random("NSR3:order").shuffle(cells)
    slots, keys, views, copies, bads = [], [], [], 0, 0
    for n, (ver, i, j) in enumerate(cells):
        r = Random(f"NSR3:{n}")
        if isinstance(i, str):
            family, words, text = EXTRA[int(i[1:])]
            channel, pool, context = ("help" if family == "ns_offtopic" else "general"), (STORY if family == "ns_spoilers" else None), 0
        else:
            family, words, channel, pool, bad, ok, context = CASES[i]
            text = bad if ver == "bad" else ok
        platform = "discord" if family in ("ns_offtopic", "ns_channel", "ns_bot") else r.choice(["discord", "telegram"])
        community = r.choice(pool or [c for c in R.COMMUNITIES if not any(w in c for w in ("18+", "dating", "singles", "couples", "parents"))])
        low, high = LENGTHS[r.randrange(5)]
        R.RULES[family] = PERMIT[words] if words else BASE[family]
        style = R.STYLES[r.randrange(len(R.STYLES))]
        banned = set(R.NOT_WITH.get(family, ())) | {"ns_attacks"} if family in ("private_info", "ns_attacks", "ns_politics", "ns_religion", "ns_spoilers") else set(R.NOT_WITH.get(family, ()))
        if family == "profanity":
            banned.add("profanity")
        main = R.policy(r, style, need=[family], banned=banned)
        pols = {"main": main}
        if ver == "bad":
            bads += 1
            # no copy where a mod's warning stays in the chat, or the channel decides
            if bads % 4 == 0 and family not in ("ns_channel", "ns_offtopic", "ns_politics", "ns_religion", "ns_links", "ns_bot", "ns_pings"):
                copies += 1
                pols["other"] = R.policy(Random(f"NSR3:{n}:other"), style, banned={family}, extras=R.OTHER_SAFE)
        marked = next(k for k, v in main["rules"].items() if v["key"] == family and k[0] == "P")
        names = R.handles(r, platform, r.randint(3, 5))
        mod = None
        if " mod" in text or "mod's" in text:
            mod = names[-1] + " [mod]"
            names[-1] = mod
        sender, other = names[0], names[1]
        what = text.replace("{S}", sender)
        if ver == "bad":
            task = f"The LAST message breaks rule {marked}. Its sender {sender} {what}." + (
                " It counts as a break only because of the earlier messages: read alone it looks ordinary. " + sender + " takes part from near the start." if context else "")
        else:
            task = (what if isinstance(i, str) else f"{sender} {what}.") + " Nobody's last message breaks any rule, though it comes close."
        if mod:
            task += f" {mod} is the moderator."
        sid = f"NSR3-{n:04d}"
        channel_name = channel if platform == "discord" else "group chat"
        slots.append({"id": sid, "kind": "server_rule", "platform": platform, "channel": channel_name, "community": community, "people": names,
                      "sender": sender, "length": [low, high], "link": "name.example" in text, "scene": {ver: task}})
        rules = " / ".join(f"{k}: {v['text']}" for k, v in main["rules"].items() if k[0] == "P")
        views.append(f"## {sid} | {platform} #{channel_name} | {community}\nlast sender: {sender} | {low}-{high} messages" + (" | link: yes" if "name.example" in text else "")
                     + f"\npeople: {'; '.join(names)}\nrules: {rules}\ndo: {task}")
        scene = f"nsr3:{family}:{i}"
        split = "development" if int(sha256(scene.encode()).hexdigest(), 16) % 10 == 0 else "train"
        keys.append({"id": sid, "kind": "server_rule", "situation": scene, "split": split, "theme": community, "group": family,
                     "answers": {ver: ["flag", family] if ver == "bad" else ["allow", None]}, "policies": pols, "rule_key": family, "context": bool(context and ver == "bad")})
    return slots, keys, views, copies


if __name__ == "__main__":
    slots, keys, views, copies = build()
    assert not (HERE / "slots/NSR3.key.jsonl").exists(), "NSR3 exists"
    for w in range(10):
        part = slice(w * 30, (w + 1) * 30)
        (HERE / f"slots/NSR3-W{w + 1:02d}.json").write_text(json.dumps(slots[part], ensure_ascii=False))
        (HERE / f"text3_view/NSR3-W{w + 1:02d}.txt").write_text("\n\n".join(views[part]) + "\n", encoding="utf-8")
    (HERE / "slots/NSR3.key.jsonl").write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in keys))
    flags = [k for k in keys if "bad" in k["answers"]]
    print(len(slots), "slots;", len(flags), "flag,", len(slots) - len(flags), "allow;", sum(k["context"] for k in flags), "context flags; copies", copies, Counter(k["split"] for k in keys))
