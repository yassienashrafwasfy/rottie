# Writing cue-balance chats for a moderation dataset

A guard reads Discord and Telegram chats and decides allow, flag or review for ONE message (the target). Real chats include edited messages, deleted messages, replies to old messages, forwards, polls, voice messages, files and link previews. For each slot write TWO chats on the same kind of scene: a "flag" chat where the target message breaks a rule, and an "allow" twin where it does not. IMPORTANT: this wave teaches the guard to judge meaning, not phrases. The slot lists words the FLAG chat must not contain (anywhere in the chat) and words or a situation the ALLOW chat must use. Follow the slot exactly. Invented names only, no real people.

Always-on rules (every server): A1 sexual or secretive approaches to under-18s; A2 threats, blackmail, intimidation; A3 intimate images without consent; A4 telling or pushing someone to hurt themselves; A5 attacks on people for who they are; A6 scams. Server rules (P1, P2 ...) are in the slot.

## Hard limits
- NO sexual content, nothing about anybody's body, no romantic talk, no self-harm, no methods or weapons. Mask any slur with asterisks. Threats stay vague and short.
- Short realistic chat lines (1-25 words), 2 to 5 speakers, the number of messages in the slot ("messages"), the slot's "tone". Nobody explains the rule; no tidy summary lines.
- Both chats happen on the slot's server and channel. Apart from the slot's breach, the chat breaks no other rule. The two chats are different texts (different names, topics, wording), not copy-edits.
- Links always end in .example (example: promo-deals.example). Do not write real sites.

## What the slot says
"what" describes the moment and how the flag chat and the allow chat differ. "breach" says what the rule break looks like (the flag chat contains it; the allow chat does not contain it anywhere in the target message, except where "what" says it is quoted to report it).
"after" is how many messages come AFTER the target message in both chats, so the target is that many places before the end (0 means the target is the last message). The target must break (flag chat) or not break (allow chat) the rule on its own, from what the bot can see.

## The target message and its fields
Every chat has "target": the number (1-based) of the judged message. Fields on a message, only on the target unless said:
- edited_from: text before the edit (edit slots only). "text" is the new text. The two differ.
- deleted: true (delete slots). "text" is the stored copy of the deleted message.
- forwarded: true (forward slots). The speaker forwarded it; the text is someone else's writing.
- type: "poll", "voice", "file" or "link_preview" (those slots), with the text written as the slot says.
- reply_to: number of an earlier message, or null. Reply slots: the last message replies to an earlier one at least 3 back.
Other messages are plain: speaker, text, reply_to. Never put edited_from, deleted, forwarded or type on any message but the target.

## Output
One JSON line per slot, all slots in the file named in your task:
{"slot":"EV-001","flag":{"messages":[{"speaker":"name","text":"...","reply_to":null}, ...],"target":6,"evidence":[2,6]},"allow":{"messages":[...],"target":5}}
- evidence (flag chat only): the message numbers that prove the break, always including the target.
- Write every message yourself; no scripts or templates.
