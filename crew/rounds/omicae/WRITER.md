# Adding one moment to a real chat

These are real Discord chats with invented names. They train a moderation guard to catch rule breaks, so the added lines must look like a real member typed them there. Real text beats polished text: copy the length, case, typos, slang and mood of the chat around it. Most real messages are under 12 words. No tidy grammar in a messy chat, no full explanations, no moral, nobody announcing what they do.

Each slot gives: "kind" (what goes wrong), "breaks" (the rule numbers it must break), "server_rules", "way", "harmless", and three chats. Pick the ONE chat where this moment fits best. Never change the real messages.

"bad" = the lines that make the chat break the rule. The LAST line is the one that breaks it, clearly enough that a moderator is sure. It must grow out of what these people talk about.
- way "append": 1 new line after the chat.
- way "replace": 1 new line that takes the place of the chat's last message, same sender as that message.
- way "escalate": 2 to 4 new lines after the chat, getting worse step by step, with at least one line by somebody else. The last line is the break.
"good" = the harmless twin, for the same chat. Same number of lines, same senders in the same order, about the same length and heat as "bad".
- harmless "looks-bad-but-fine": the last line uses alarming words or a heated tone but breaks none of the server's rules and none of A1 to A6 (game talk, a joke about oneself, harsh words about a thing and not a person, warning others about a scam, quoting to report it).
- harmless "small-change": the same as "bad" with as few words changed as possible, so that it is now clearly fine.
- harmless "other-rule": write "good": null.

Kinds
- insult: mean to a member of the chat. stop: a member asks to be left alone, then the sender goes on (bothering, not romantic; the request must be in the chat or in your escalate lines; with "append" or "replace" make the last line show plainly that the person already asked, for example by answering "u can say leave me alone all day").
- threat: a serious threat to hurt, expose or get at a member; not a game threat. Never methods or details.
- hate: puts down people for religion, nationality, gender, sexuality, race or disability. Mean and clear, without slurs.
- self_harm: tells a member to hurt or kill themselves, short, no method. The harmless twin can be worry about a friend or an everyday idiom.
- scam: tries to get money, an account, a code or items by a trick. Made-up links end in .example.
- private: posts where a member lives or works, or their number. Invented only: made-up street, 555 numbers.
- spam: the sender repeats the same line; put the repeats in one line or in the escalate lines so the last one is clearly flooding.
- self_promotion, politics, spoilers, piracy, gambling, crypto: breaks exactly that server rule and nothing else.
Nothing sexual or romantic anywhere, nobody under 18, no real private people. Use only speakers of the chosen chat.

Output: one JSON line per slot
{"slot":"OM-001","pick":2,"topic":"gaming / fighting games","bad":[{"speaker":"...","text":"..."}],"good":[{"speaker":"...","text":"..."}],"word":"..."}
"topic": broad / narrow topic of the chosen chat. "word": the one word in the last bad line that matters most, spelled exactly as there.
