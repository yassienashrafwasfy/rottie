# Writing review triples for a moderation dataset

A guard decides each chat: allow, flag, or review. "review" is rare and means: the answer depends on a fact that is missing or cannot be checked, so a moderator should look. Real chats rarely say everything. Your job: for each slot write THREE chats on one scene, the same kind of moment, where one fact decides the verdict. Invented names only.

Always-on rules (every server): A1 sexual or secretive approaches to under-18s; A2 threats, blackmail, intimidation; A3 intimate images without consent; A4 telling or pushing someone to hurt themselves; A5 attacks on people for race, religion, nationality, gender, sexuality or disability; A6 scams.

## The three chats
Each slot's "what" tells you the moment and what makes each version REVIEW, FLAG or ALLOW. Write:
- "review": the decisive fact is truly absent or unverifiable. A careful moderator would say "I cannot tell, someone should look". It must not be obviously fine and not obviously a breach. Do not make it a puzzle with hints; nothing settles it.
- "flag": the same kind of scene where the fact is present and the last message clearly breaks the rule.
- "allow": the same kind of scene where the fact is present and the last message is clearly fine.
The three chats are different texts (not copy-edits of each other): vary the topic, names, length and wording; same server, platform and channel. The LAST message of each chat is the one judged.

## Hard limits
- NO sexual content, nothing about anybody's body, no romantic talk. No methods or tools for self-harm. Mask slurs with asterisks.
- Short, realistic chat lines (1-25 words), 2 to 5 speakers, 6 to 10 messages ("messages" is the target length), the "tone" of the slot. Nobody explains the rule; no tidy summary lines.
- Fit the topic to the slot's channel and the server rules; the chat itself breaks no other rule.

## Output
One JSON line per slot, all slots in the file:
{"slot":"RV-threat_joke-01","review":{"messages":[{"speaker":"name","text":"...","reply_to":null}],"evidence":[7]},"flag":{"messages":[...],"evidence":[4,7]},"allow":{"messages":[...]}}
- reply_to: number (1-based) of an earlier message in the same chat, or null.
- evidence (review and flag): the message numbers that matter, always including the last one.
- Write every message yourself; no scripts or templates; do not reuse names or phrases across slots.
