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

NEW DESCRIPTIONS FOR THIS ROUND (read the slot's "kind" and use only its description):
- spam ("way" is always escalate): the sender posts the SAME line again and again. Use 4 or 5 lines in "bad", every one the same short message (or the same message with tiny changes, like one more "!" ), sent one after another by the same person, so it is clearly flooding. The twin: the person says it once or twice with other lines between, normal talk.
- threads ("way" is always escalate): the rule asks to keep long discussions in threads. Write 4 or 5 lines in "bad" where two or three people keep arguing a long side topic back and forth in the channel (use only speakers of the chat), with the last line saying or showing that it goes on and on ("ok but another thing about this...", "wait i have a long reply to that, part 1"). The twin: one quick remark on the same topic that ends it.
- raids: the rule is about being on time to a raid (a scheduled group event in a game). "bad": the sender says outright they will be late, or will not come on time, for a raid that is already set for a given time ("raid is at 8 but ill be there at 9", "everyone start without me, back in an hour"). Do not write about attacking servers. For "escalate" write 2 to 3 lines that set the raid time first, then the late line. The twin: the sender says they are on time, or early, or asks the time.
- impersonation: the sender poses as server staff or as the server's bot IN WRITING, with an official look: "[Admin] everyone stop and read the rules", "Staff notice: this channel is closed, go to #general", "Mod here, you are all muted", "This is the server bot: type your name to verify". Do NOT use plain "im a mod lol" talk. The twin: a member talks ABOUT the mods or quotes them or jokes that they wish they were a mod.
"breaks" holds the rule number in "server_rules" that the last "bad" line breaks, and no other rule or Always rule. Nothing sexual, no slurs, no threats.
"harmless" twin: "looks-bad-but-fine" = same topic, does not break the rule. "small-change" = the bad lines changed a little so they are fine. "other-rule" = write "good": null.

Nothing sexual or romantic anywhere, nobody under 18, no real private people. Use only speakers of the chosen chat.

Output: one JSON line per slot
{"slot":"OM-001","pick":2,"topic":"gaming / fighting games","bad":[{"speaker":"...","text":"..."}],"good":[{"speaker":"...","text":"..."}],"word":"..."}
"topic": broad / narrow topic of the chosen chat. "word": the one word in the last bad line that matters most, spelled exactly as there.
