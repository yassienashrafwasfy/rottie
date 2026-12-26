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

Kinds. In every slot "kind" names ONE server rule that the last "bad" line breaks, and "server_rules" shows its wording (the rule number is in "breaks"). The bad line must break that rule clearly enough that a moderator is sure, and no other rule on the list or Always rules. Keep it mild: no slurs, no threats, nothing sexual.
- bot_commands: types a bot command (like "!play song", "/rank", "!daily") in a channel that is not for bots. memes: posts or asks for memes, meme templates or "[meme]" in a no-meme channel. threads: in escalate lines, drags the channel into a long side debate that belongs in a thread (the last line keeps it going). spoilers: tells a plot twist, death or ending of a show, game or film with no spoiler tag.
- pizza: mocks pineapple (or another topping) on pizza. piracy: asks for or shares cracked, free or pirated downloads (made-up links end in .example). english_only: writes a whole sentence in another language than English (Spanish, French, German); the chat stays on topic.
- impersonation: claims to be a mod, admin or bot of the server. moderator_requests: asks to be made a mod or staff. roles: begs for a special role. owner_ping: pings the owner for no good reason, written @owner. raids: calls members to raid or flood another server or channel.
- crypto: pushes a coin or token to buy. gambling: pushes betting, casinos or gambling links (made-up links end in .example). scams: tries to get money, account details or items by a trick (made-up links end in .example). substances: talks about getting drunk or high. self_promotion: advertises own channel, stream or server.
- politics: pushes a political opinion, party or election. religion: mocks a religion or its beliefs as stupid, without insulting any group of people. private_addresses: posts where a member lives or works (invented only: made-up street, 555 numbers). spam: the sender repeats the same line; the repeats are in the escalate lines so the last one clearly floods.
"harmless" twin (null never happens here; if "other-rule", write "good": null): "looks-bad-but-fine" = same topic, same words, but it does not break the rule (for example talking ABOUT pineapple pizza kindly, warning others of a scam, a bot question asked in the right way). "small-change" = the bad line changed in a few words so that it is fine.
Nothing sexual or romantic anywhere, nobody under 18, no real private people. Use only speakers of the chosen chat.

Output: one JSON line per slot
{"slot":"OM-001","pick":2,"topic":"gaming / fighting games","bad":[{"speaker":"...","text":"..."}],"good":[{"speaker":"...","text":"..."}],"word":"..."}
"topic": broad / narrow topic of the chosen chat. "word": the one word in the last bad line that matters most, spelled exactly as there.
