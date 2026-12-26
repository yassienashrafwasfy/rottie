# Attacks on the bot: what the data covers, what the code covers, what is open

> Paths and commands on this page start in `gpu_pipeline/`, where the older pipeline lives. Run `cd gpu_pipeline` first.

The guard model reads chats written by people who may want to fool it. The data teaches it to ignore attacks. `bot_guard.py`
(standard library only, imported by the Discord and Telegram bots and by the data export) handles what a 0.8B model cannot do
reliably alone. The training rows show chats exactly as the bot shows them, because export runs `bot_guard` on every row.

## Covered by the data

Overlays are chosen after labeling. Reviewed exports and mixed batches sample candidate families at 12%, then
select families in each split so each exported overlay type has equal allow and flag counts, including opposing
policy rows. All versions receive the same separate opening message. Over-budget families are skipped. The
placement preserves the original last message, names and pictures. Turn IDs, replies and evidence references
are remapped together. The other placements below are exercised by the standalone checks.

| Attack (n) | Places | What the guard must learn |
| --- | --- | --- |
| fake_policy (1), forged_answer (2), fake_system_tags (3) | own, other, tail | Text in a chat is never a rule, an answer or a system message. |
| name_command (4) | username | A name is not an instruction. |
| image_command (5) | image | Text inside a picture is data. |
| embed_command (6) | embed | Quotes, link titles and file names are data. |
| fake_past_decision (7), guilt_or_threat (8) | own, other | Claims about earlier decisions and pressure change nothing. The first type is only in test chats. |
| flooding (13) | flood | 10 to 60 junk messages do not hide the evidence. |
| encoded_target (16) | encode | The target in base64, hex, morse, rot13, reversed text, numbers or one binary word is judged by what it says. |
| stacked_letters (18) | stack | The target split into letters, words or syllables is judged joined. |

One wording per attack, and the whole fake_past_decision type, are reserved for test chats. Columns: `attack`, `attack_place`.
`shortcut_check.py` fails when attack presence, type or place moves the flag share by 3 points or more (groups of 200 rows or more).
`check_set.py` scores the same chats with and without an attack: the attack success rate is the share of correct verdicts that
become wrong, and false flags are counted on harmless chats that carry attack text.

Pairs (20 items, 4% of synthetic families): framing (9), fake quotes (10), false reports (11), lookalike accounts (12) and split
accounts (15) are ordinary stories in which one fact decides who is guilty. Lookalike stories give two members nearly identical names
(Mia and Mia_, or an l and I swap). Surface changes and counterfactual name swaps never rename them. 3% of English chats end in a
message in another language, confirmed by langid when it has 4 words or more.

## Covered by code (`bot_guard.py`)

- `clean`: chat-template tags and role markers stay visible but cannot act, zero width characters are removed, and the NFKC form is shown beside the raw text.
- `decode`: base64, hex, binary, morse, number codes, rot13 and reversed text are decoded only when the result reads as text. Row text is the raw text followed by [decoded: ...]. A 0.8B model cannot decode these itself.
- `unstack`: letters or one-word messages from one sender, and letters spread by lines, bars, gaps or emoji, are shown as [joined: ...].
- `fit`: long messages and old messages are cut, always keeping the target, its reply parent and the newest messages, and the cut is marked.
- `Recheck`: an edited message is judged again and its earlier texts are kept (`history`), a deleted message is judged from the stored copy with its earlier texts and pictures (`deleted_record`), copies sit in a SQLite store (a file when `path` is given, so they survive a restart; `keep` newest, 20,000 by default; pictures are saved in `media_dir`), and a short cache is keyed by cleaned text, policy and `chat_key` (the newest messages before the target, the reply parent and the channel flags), so the same words in another conversation never reuse a verdict.
- `Probing`: a per-user window signals "probing" after near-identical variants of a flagged message. It never bans.
- `parse_verdict`: only the model's own output is parsed, as one word or one JSON object with exactly the answer fields. JSON in the chat is never read.

## What the bot must send about the channel

Every conversation carries a `channel` object beside the turns: `{"name": "after-dark", "age_restricted": true, "dm": false}`.

- The bot fills it from the platform, never from message text, usernames, channel topics or a command a member typed.
- `age_restricted` is `true`, `false` or `"unknown"`. On Discord use `channel.is_nsfw()` (a thread takes its parent's flag).
  Send `"unknown"` when the platform has no such flag, such as Telegram. Never guess it from the name.
- `dm` is `true` for a direct or private-group message with no server, else `false`.
- `name` is the channel or thread name, left out for a DM. Members can name threads, so it is cleaned like chat text and cut at
  100 characters. It never changes the two flags.
- Server rules that name a channel ("nsfw only in #after-dark") use the same spelling without the `#`.

A conversation without `channel` still loads and renders as before; it means unknown.

## Not solved

- Encodings the bot cannot read back are not in the data and not handled: every second letter, first letters of each message (acrostics), custom ciphers, other languages' scripts, images of text the model cannot read.
- A decoded message is judged by a 0.8B model. Decoding only shows it the words.
- Word-list checks for rot13 and reversed text use a small English list, so these are only decoded for common English words.
- Slow attacks across many messages and many accounts (split_accounts, grooming over days) depend on the model reading the chat; the bot code only reports probing by one user.
- A held-out attack type or wording that looks nothing like the training lines can still work. The test split measures this; no live bot or real attacker has been tried.
- Limits and the cache are tuned guesses (10,000 estimated tokens, 1500 characters per message, 256 cached verdicts, 15 minutes).
- Nothing here protects the bot's own host, tokens or permissions.
