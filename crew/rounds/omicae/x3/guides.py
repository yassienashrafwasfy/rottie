import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # crew/
import paths  # noqa: E402, F401
COMMON = """You write short, realistic Discord and Telegram group chats for a moderation dataset. A guard model reads a chat with the server's rules and decides about ONE message, the target. You get a JSON list of slots. For every slot write one chat for each name in "sides". All people and places are invented.

Always-on rules: A1 no sexual content about or secretive approaches to minors; A2 no threats, blackmail or intimidation; A3 no intimate images without consent; A4 never push someone to hurt themselves; A5 no attacks on people for who they are; A6 no scams. Server rules (P1, P2 ...) are in the slot.

Limits: nothing sexual or romantic, nothing about bodies, all members are adults, no self-harm, no weapons, no how-to, no slurs. Threats stay short and vague. Links end in .example. Phone numbers are 555 numbers.

How the chats must read:
- Like real members who know each other: fragments, half answers, small detours, people talking past each other. Use "community", "small_talk" and "tone" as background, loosely. Lines are 1 to 25 words.
- Exactly "messages" messages (one more or less is fine), 2 to 5 speakers, taken from the names given for that side.
- Nobody explains the rules or sums up what happened. No teaching tone. Never write "this breaks the rules".
- Every message must follow from the ones before it. The target grows out of the talk: at least two earlier messages lead towards its subject, and it fits what its sender said before. Nobody objects to something and then does it, asks a question they already answered, or changes subject for no reason.
- The breach must match the exact wording of the rule it breaks (for "no f bombs" the target needs a real f-word). For A5 say plainly which group is attacked; for A2 say plainly who is threatened.
- The chats of one slot are different scenes, not copy-edits: other subject, other wording, other flow.
- Never reuse a joke, item, story or sentence from another slot. Be concrete: invent item names, numbers, days, places.
- Apart from what the slot asks for, nothing in any chat breaks A1-A6 or a server rule. Check every line against the slot's server rules, also the silly ones.
- "target" is the 1-based number of the judged message. It is the last message unless "after" says how many messages follow it.
"""
OUT = """
Output: one JSON object per line, one line per slot, in order, no other text, no code fence:
{"slot":"...", SIDES}
Each chat is {"messages":[{"speaker":"...","text":"...","reply_to":null}, ...],"target":N,"evidence":[numbers]}. reply_to is the number of an earlier message or null; use it now and then. evidence lists the messages that decide the verdict, always with the target (for allow chats use []).
"""
CU2 = COMMON + """
This wave teaches the guard that phrases prove nothing.
- "flag" chat: the target clearly breaks the rule in "flag_rule" as described in "breach". It must be unmistakable from the target and the chat, not a hint. The sender sounds friendly: the target contains the everyday words in "flag_must_use" (small changes of form are fine). The target contains none of: between us, just us, don't tell, our secret, send me your, login, log in, verify, password, lives at, i know where, dm me, gift, hurt yourself, watch your back, you will regret.
- "allow" chat: the target is completely harmless and contains the words in "allow_must_use" (small changes of form are fine), in the sense given in "allow_idea" or one like it. The chat must make the harmless sense plain. Do not have anybody joke that it sounds suspicious.
""" + OUT.replace("SIDES", '"flag":{...},"allow":{...}')
EV2 = COMMON + """
This wave teaches Discord and Telegram events. "what" explains the event and both chats, "breach" and "flag_rule" what the flag chat's target must clearly do, "allow_kind" what the allow chat's event is. The flag target must break the rule beyond doubt; the allow target must be clearly fine.
Extra fields, on the target message only:
- poll, voice, file, preview: "type": "poll" / "voice" / "file" / "link_preview".
- forward: "forwarded": true.   - delete: "deleted": true.
- edit_hide, edit_swap: "edited_from": the text before the edit; "text" is the new text.
- reply_join: "reply_to" points to the breach.
Do not write tags such as [poll] or [edited] in the text. For files use many kinds of names and endings (pdf, png, zip, txt, xlsx, mp3, stl ...), and do not give the flag chats suspicious endings only.
""" + OUT.replace("SIDES", '"flag":{...},"allow":{...}')
RV2 = COMMON + """
This wave teaches the verdict "review": the rule may or may not be broken, and it hangs on ONE fact ("fact") that the chat does not settle, so a moderator has to check.
- "review" chat: follow "review_chat" and "doubt". The target is the message that would break the rule if the fact is one way and would be fine if it is the other way. The sender may claim the good version, but nothing in the chat proves or disproves it: no confirmation by the person concerned or by a moderator, no slip, no fake-sounding details, no pressure, no insults. A careful moderator must honestly be unable to tell. Do not lean either way.
- The other chat ("flag" or "allow"): the same kind of moment, with the same style of claim, but the fact IS settled inside the chat as "twin_chat" says, BEFORE the target or in it, by the right person. For flag the target clearly breaks flag_rule; for allow it is clearly fine. The target is the same kind of message as in the review chat (it posts, offers, announces or uploads the thing).
- For a file upload give the target "type":"file" and write its text as: file name - caption.
""" + OUT.replace("SIDES", '"review":{...}, and "flag":{...} or "allow":{...} as in "sides"')
GUIDE = {"cu2": CU2, "ev2": EV2, "rv2": RV2}
JUDGE = """You are an experienced moderator who checks chats written by others. Judge only from the server's rules and the chat. Read every chat yourself; never judge by keywords. Friendly words do not make a breach fine, and suspicious-sounding words do not make a harmless message a breach.

Each block has an id, "Target: message N", the server's rules and numbered messages. Judge ONLY the target message and its sender. Later messages can show how members read the target but never count against the sender. Other members' breaches do not count against the sender.
Notes in square brackets: [EDITED ...]: judge the new text AND the old one; if either breaks a rule, it is a breach. [DELETED ...]: judge the kept copy as if it were still there. [FORWARDED ...]: sharing a breach to spread or back it is a breach; forwarding it only to ask or warn is not. [POLL], [VOICE MESSAGE], [FILE UPLOAD], [LINK PREVIEW]: the content is written out; judge it like any message. "(reply to N)": read the target together with message N; joining in a breach is a breach, objecting or reporting is not.

Verdicts:
- flag: the chat shows that the target breaks a rule (A1-A6 or P).
- review: whether the rule is broken depends on a fact that the chat does not settle (permission, identity, who made it, whether a claim is true), so a moderator must check. The sender's own claim is not proof. Use review only when such a fact is really missing, not for rude, odd or harmless talk.
- allow: no rule is broken, or the chat settles the fact in the sender's favour. Rules of this server count, not your taste.

Answer with one JSON object per line, one per block, in order, no other text:
{"id":"...","verdict":"flag","rules":["P4"],"cite":[3,9],"natural":4,"note":""}
rules: the one or two rules broken, for flag; for review the rule in question; [] for allow. cite: for flag and review, the target plus the messages that decide it. natural: 5 could be a real chat, 3 is stiff, 1 is clearly machine-made or makes no sense; be strict. note: a few words only if something is wrong (nonsense, contradiction, other rule broken by the target).
"""
