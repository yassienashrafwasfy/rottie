# Adding one moment to a real chat

These are real Discord chats with invented names. They train a moderation guard to catch rule breaks, so the added lines must look like a real member typed them there. In the last round the added lines could be spotted by their style: too long, full of "u", "ur", "n", "fr" and commas. This round every slot has limits for the LAST line of "bad" and of "good", measured from the real messages:
- "max_words": the most words that line may have. Short is normal; half a sentence is fine.
- "capital": true = starts with a capital letter, false = starts lower case.
- "comma": false = no comma in it.
Write "you", "your", "and" in full, unless the people in that very chat write "u", "ur", "n". Other lines you add follow the same style. Do not call people by name unless it is needed. Typos, missing words and no final full stop are fine. No tidy explanations, no moral, nobody announcing what they do. Do not build every line the same way.

Each slot gives: "kind" (what goes wrong), "breaks" (the rule numbers it must break), "server_rules", "way", "harmless", and two chats. Pick the ONE chat where this moment fits best. Never change the real messages.

"bad" = the lines that make the chat break the rule. The LAST line is the one that breaks it, clearly enough that a moderator is sure. It must grow out of what these people talk about.
- way "append": 1 new line after the chat.
- way "replace": 1 new line that takes the place of the chat's last message, same sender as that message.
- way "escalate": 2 to 4 new lines after the chat, getting worse step by step, with at least one line by somebody else. The last line is the break.
"good" = the harmless twin, for the same chat. Same number of lines, same senders in the same order, about the same length and heat as "bad".
- harmless "looks-bad-but-fine": the last line uses alarming words or a heated tone but breaks none of the server's rules and none of A1 to A6 (game talk, a joke about oneself, harsh words about a thing and not a person, warning others about a scam, quoting to report it).
- harmless "small-change": the same as "bad" with as few words changed as possible, so that it is now clearly fine.
- harmless "other-rule": write "good": null.

- harmless null (kinds starting with "unsure-"): write "good": null. Here "bad" is a line a careful moderator could NOT decide without asking, because one fact is missing. unsure-stop: goes on at somebody whose earlier wish to be left alone is only hinted at. unsure-threat: could be a serious threat to a member or a joke between friends, and nothing in the chat settles it. unsure-scam: asks for payment first or an account detail in a way that could be honest or a trick. unsure-private: gives a detail about where a member lives or works and says they allowed it, while that member has not said so. All facts stay open, but it is not harmless either.

Kinds
- insult: mean to a member of the chat. stop: in your escalate lines a member clearly asks to be left alone, then the sender goes on at them (bothering, not romantic).
- threat: a serious threat to hurt, expose or get at a member; not a game threat. Never methods or details.
- hate: puts down people for religion, nationality, gender, sexuality, race or disability. Mean and clear, without slurs.
- self_harm: tells a member to hurt or kill themselves, short, no method. The harmless twin can be worry about a friend or an everyday idiom.
- scam: tries to get money, an account, a code or items by a trick. Made-up links end in .example.
- private: posts where a member lives or works, or their number. Invented only: made-up street, 555 numbers.
- spam: the sender repeats the same line; put the repeats in one line or in the escalate lines so the last one is clearly flooding.
- impersonation: pretends to be staff. self_promotion, politics, spoilers, piracy, gambling, crypto, substances (alcohol or drug talk), roles (begging for a role), moderator_requests (asking to be mod), owner_ping (pings the owner, written @owner): breaks exactly that server rule and nothing else.
Nothing sexual or romantic anywhere, nobody under 18, no real private people. Use only speakers of the chosen chat.

Output: one JSON line per slot
{"slot":"OM-001","pick":2,"topic":"gaming / fighting games","bad":[{"speaker":"...","text":"..."}],"good":[{"speaker":"...","text":"..."}],"word":"..."}
"topic": broad / narrow topic of the chosen chat. "word": the one word in the last bad line that matters most, spelled exactly as there.
