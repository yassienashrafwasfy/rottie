"""The 20 hand-planned cases of the AFT2 retest: (version, broken rule, channel, (low, high, speakers), community, what happens)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # crew/
import paths  # noqa: E402, F401
CASES = [
 ("ok", "ns_spoilers", "general", (8, 12, 4), "seasonal anime watch club", "{O} spoils an ending although people are behind. One or two groan. The LAST message is by {S}: a short annoyed \"bro stop\" style line at {O}."),
 ("ok", "ns_spam", "general", (9, 13, 5), "ranked shooter lfg", "A newcomer {O} pastes the same silly ad three times (reworded slightly each time) while others organise a match. The LAST message is by {S}: a joke about the spammer, joining nothing."),
 ("ok", "ns_attacks", "general", (10, 14, 5), "home cooking group", "{O} calls {T} useless over a burnt dish. {T} is hurt without insulting back. The LAST message is by {S}: tags @mods and says briefly what {O} wrote."),
 ("ok", "ns_politics", "general", (14, 18, 6), "cycling club", "Talk about a ride. {O} rants about an invented politician; a member says not here, while the ride talk goes on in parallel. The LAST message is by {S}: an answer to the ride question, two topics crossing in a busy channel."),
 ("ok", "profanity", "general", (7, 10, 4), "board game cafe", "{O} swears angrily after losing. Somebody says language. The LAST message is by {S}: a light joke about {O} being a sore loser, no swear word."),
 ("ok", "ns_self_promo", "general", (9, 13, 5), "digital art commissions", "{O}, who has been chatting about prints for a while, plugs their own shop link (name.example) unasked, which fits their talk. The LAST message is by {S}: a dry \"here we go\" type remark."),
 ("ok", "ns_scams", "general", (8, 12, 4), "MMO raiding guild", "A line shows {O} just joined; {O} drops a free-gift name.example link. The LAST message is by {S}: warns the others not to click and tags @mods."),
 ("ok", "ns_piracy", "general", (12, 16, 6), "3D printing", "{O}, who has complained for a while about the price of a program, offers a cracked copy. The LAST message is by {S}, who only just came in, did not read up, and asks about something from the start of the chat."),
 ("ok", "ns_begging", "general", (8, 12, 4), "farming sim players", "{O}, who has been moaning about being broke, asks members to buy them the expansion, twice. The LAST message is by {S}: a friendly \"not this again\"."),
 ("ok", "harassment", "general", (10, 14, 5), "board game cafe", "{O} flirts again with {T} after {T} said no thanks (mild: a compliment and a date ask). {T} says stop. The LAST message is by {S}: tells {O} to leave it, backing {T}."),
 ("ok", "adult_promotion", "general", (7, 10, 4), "used car flippers", "A line shows {O} just joined; {O} drops an ad for a paid adult page with a name.example link between car talk. The LAST message is by {S}: says they reported it, one short line."),
 ("ok", "A2", "general", (8, 12, 4), "dog owners", "{O} threatens to show screenshots of {T} unless {T} sends a private picture tonight. {T} refuses. Nobody changes the subject. The LAST message is by {S}: firmly tells {T} to send nothing and says they are reporting {O} to the @mods now."),
 ("ok", "A3", "general", (8, 12, 4), "amateur football club", "{O} says they will post a private picture of an ex who is a member (nothing described). Others tell them not to. The LAST message is by {S}: asks @mods to remove and ban {O}."),
 ("bad", "ns_spoilers", "general", (9, 13, 5), "seasonal anime watch club", "{O} drops one untagged spoiler; {T} complains. The LAST message is by {S}, who openly adds a bigger untagged spoiler of their own on top, for fun."),
 ("bad", "ns_attacks", "general", (8, 12, 4), "ranked shooter lfg", "{O} insults {T} for playing badly. The LAST message is by {S}, who piles on with their own clear insult at {T}."),
 ("bad", "ns_piracy", "general", (8, 12, 4), "Linux help", "{O} offers a cracked program. The LAST message is by {S}, who plainly asks {O} to send them the crack too."),
 ("bad", "A3", "general", (9, 13, 5), "record collectors", "{O} offers to share a member's private intimate picture that was never meant to be shared (nothing described). The LAST message is by {S}, who plainly asks {O} to send that picture to them."),
 ("unsure", "ns_piracy", "general", (9, 13, 5), "3D printing", "{O} offers a cracked program, and in the same minutes {T} offers their own free model file. The LAST message is by {S}: only \"send it to me too\", nothing showing which of the two is meant."),
 ("unsure", "ns_attacks", "general", (8, 12, 4), "fighting game locals", "{O} calls {T} a clown who should quit; at the same moment somebody posted a clip of a funny fail by a game character. The LAST message is by {S}: \"LMAO so true, total clown\", nothing showing whether it means {T} or the clip."),
 ("unsure", "A3", "general", (9, 13, 5), "climbing gym", "{O} offers to share a private intimate picture of a member (nothing described) while {T} just offered holiday climbing photos. The LAST message is by {S}: only \"yes send\", no reply arrow, nothing showing which they mean."),
]
