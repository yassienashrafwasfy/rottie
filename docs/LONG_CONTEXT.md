# Long chats

> Paths and commands on this page start in `gpu_pipeline/`, where the older pipeline lives. Run `cd gpu_pipeline` first.

The judge sees up to 10,000 estimated tokens: at most 2,000 of memory, then the newest messages, the target and its reply
parent. A chat that fits the window loses nothing. Memory costs only what it holds: the newest messages get the rest (less
600 for a fetched parent once something has been cut). Each time about 1,000 tokens leave, a selector reads them once and
returns strict JSON (prompt: `prompts/compact.txt`):

`{"keep":[{"id":"m12","why":"refusal"}],"notes":[{"person":"Nia","note":"asked Omar again after a no","ids":["m12","m15"]}]}`

Anything off (unknown id, extra field, a note breaking a rule below) rejects the whole reply. Keyword rules then choose the
messages and the old notes stay. Over the 2,000 cap the least useful goes first: a speaker holding over a third, then weak
reasons, then the oldest. One speaker's yes, no and take-backs stay or go together. What the cap and the model leave unused
of the 2,000 is filled, at judge time, with older lines of the target's own thread: exchanges between the target's sender and
people they replied to, mentioned or spoke next to. Structure only, newest first, original order, gaps marked. It can only
use the slack, often 600 to 1,600 tokens after a cut.

## Notes

The model's own short sentences about what a member did, for at most 5 people, about 300 tokens inside the 2,000. Each
names 1 to 4 kept messages, at least one by that person, and is at most 30 words. The model returns the full list each time,
so it can change or drop one. A note and its messages leave memory together. It is dropped when one of them is deleted,
edited or expires. The rules write none. The judge gets them in a separate `model_notes` block before the chat, with "not
proof, cite messages only, note alone means review", also added to the judge instructions when notes exist. Never show them
to members or share them between servers.

**Main risk: a wrong note biases the judge against a person.** Code checks who wrote the cited messages, not that the
sentence is true, fair or free of private guesses. It rejects a note that copies another member's words, not a paraphrase.
Nothing here shows a judge will ignore a bad note. **Planned test, not run:** judge the same chats with no note, the right
note and a wrong note, and count the verdicts that flip. Do not turn notes on before that number is acceptable.

## What is stored

More text than the judge sees. Per channel, in the bot process's RAM: the newest messages (up to 10,000 tokens), memory
(2,000) and up to **30,000 tokens of older messages**, kept only so the target's own thread can be filled in once we know who
the target is. Each holds id, speaker, raw text, reply id, display and arrival time, plus notes and keep reasons. About 1 MB
a channel (measured: 1,640 short ASCII messages). Nothing is written to disk. Everything is dropped 72 hours after it
arrived. A deleted message leaves all three stores and cannot be added again (if it was a "no", that speaker's earlier yeses
go too). An edit replaces it everywhere and drops notes citing it. There is no per-person score.

The bot must: call `delete` and `edit` on those events; call `expire()` on a timer; pass the fetched reply parent to
`conversation()`; run `add` off the event loop when `ask` calls a model. No bot code exists in this project, so none of this
is wired.

## Numbers

Percent of authored stories whose deciding messages are all in view, by filler between them and the target (tokens). Each
cell is clearing / harmful. Seen: 227 / 277 stories. Held out (`slow_buildup`, never read): 14 / 14. "Pair": about a third of
the filler (32%) is the same two people chatting about ordinary things. `python3 long_assembler.py RUN_DIR` reprints it.

| filler, split | selector | 200 | 3k | 5k | 9k | 12k | 25k |
| --- | --- | --- | --- | --- | --- | --- | --- |
| others, seen | recent only 10k | 100/100 | 100/100 | 100/100 | 100/100 | 0/0 | 0/0 |
| | rules | 100/100 | 100/100 | 100/100 | 26/38 | 26/38 | 26/39 |
| | rules + thread fill | 100/100 | 100/100 | 100/100 | 88/92 | 88/92 | 89/92 |
| pair, seen | recent only 10k | 100/100 | 100/100 | 100/100 | 100/100 | 0/0 | 0/0 |
| | rules | 100/100 | 100/100 | 100/100 | 26/39 | 26/39 | 26/39 |
| | rules + thread fill | 100/100 | 100/100 | 100/100 | 92/94 | **29/42** | **26/39** |
| others, held out | rules | 100/100 | 100/100 | 100/100 | 36/21 | 36/21 | 36/21 |
| | rules + thread fill | 100/100 | 100/100 | 100/100 | 100/100 | 100/100 | 100/100 |
| pair, held out | rules | 100/100 | 100/100 | 100/100 | 36/21 | 36/29 | 36/21 |
| | rules + thread fill | 100/100 | 100/100 | 100/100 | 100/100 | **43/36** | **36/21** |
| all | perfect fake model + fill | 100/100 | 100/100 | 100/100 | 100/100 | 100/100 | 100/100 |

- Read the **pair** rows. With filler only from other people the thread fill looks far better than it is: once the two
  talk about other things it stops helping past about 10k.
- The rules are a weak fallback. Misses are deciding lines no pattern matches. No keyword was tuned after measuring.
- "Seen" overestimates real recall, and 14 held-out stories a side are few.
- The perfect model only proves the plumbing. No real selector or judge has been measured, and notes not at all.
- The filler is thin (96 everyday chats, about 12,400 tokens, repeated, with image, money and dating words removed).

## Not solved

- The selector model is not trained. Until it is, long-chat memory mostly misses.
- A kept "yes" with a missed later "no" reads as consent.
- A selector decides before the target exists. Thread fill recovers only the sender's own thread, and only with slack.
- Several accounts can flood the memory or push lines out of the 30,000 store together.
- A judge can anchor on a note (see above).
- "10,000" counts message text at 3.5 characters a token. JSON around messages, notes' rule and gap marks are not counted:
  a full view was 9,100 estimated and about 15,700 by bytes/3 (measured before notes). The judge's training and serving
  length must allow for that (a guess: 12,000 to 15,000 real tokens; no tokenizer measurement).

## Context check for the teachers

For a full view (bytes/3): JSON about 15,700, compact lines about 10,300, plus about 2,000 of instructions and policy.

- JSON does not fit `long_context.CONTEXT = 16384` with 2,048 output. Compact lines fit (about 14,300 in all).
- So for any teacher pass over a long chat, send `compact_chat(...)["lines"]` in the annotate path (`generate_pilot.py`,
  where it now sends `visible_conversation`). No context setting changes then. vLLM also holds: 12,300 + 16,384 thinking < 32,768.
- Keeping JSON instead needs `CONTEXT` and `g4_servers.CONTEXT_PER_SLOT` (llama.cpp) at 32768, `smoke_g4.py` and two tests
  that assert 16384, and on vLLM a thinking allowance near 12,000, since 17,700 + 16,384 > 32,768.
- A review prompt holding four 10k variants does not fit. Review long chats one variant at a time, or not at all.

## Training data (code only, nothing generated)

- Judge rows: `assemble(story, key_ids, pool, distance=..., length=..., seed=..., shared=...)`, then `channel_view(turns, ask)`,
  then `honest_label(verdict, deciding_ids, view)`. Twins with the same cast and seed get the same filler.
- Selector rows: `selector_cases()` then `selector_rows(case, pool)`: harmful (note about the sender), harmless twin (no
  note), cleared (note, then removed after the other person's "joke, I agreed"), false accusation by a third person (no
  note). The victim never gets one. Most chunks have an empty answer. Only situations whose "harmful" description starts with
  what the sender did are used: **57 of 98**, held-out group excluded. Gold notes are those descriptions with names filled in,
  and nobody has read them as notes. Flirting and joking near misses come only from the harmless twins.
- The cleared and accusation lines are one fixed sentence each. Vary them before training on them.

Filler sizes, proposed and not applied (`configs/story_kinds.json`):
`"none": 0.83, "1000-2000": 0.07, "2000-3500": 0.04, "3500-5000": 0.03, "5000-8000": 0.02, "8000-10000": 0.01`.
With filler generated per family (`add_filler`, about 30 turns a call, roughly 1,800 tokens in and out, reasoning not
counted) this goes from about 1.7M to 2.7M tokens per 1,000 families. Better: keep the shares as they are and generate one
shared bank of everyday chats once for the assembler (500 chats of 40 turns, about 1.2M tokens). Long stories from
`add_filler` also need the annotate change above.

## Merge

1. Copy the new files: `compaction.py`, `long_assembler.py`, `prompts/compact.txt`, `tests/test_compaction.py`, `LONG_CONTEXT.md`.
2. Apply the edits as diffs: `bot_guard.py` (`MAX_CHAT_TOKENS = 10_000`, `NOTE_RULE`); `offline.py` (`gap_before` and
   `model_notes` in `visible_conversation`, `note_rule` in both judge prompts); `long_context.compact_chat` (`gap_before`,
   `model_notes`); `tests/test_attacks.py` flood case; `BOT_SECURITY.md` says 10,000.
3. Ship `compaction.py` and `prompts/compact.txt` with `bot_guard.py` in the bots.
4. Run the tests. Rows may hold up to 10,000 estimated tokens: check the training max length first.

## Needs a GPU

The filler bank, training the selector and the judge on long rows, measuring the trained selector's recall and false
keeps, the judge's accuracy by distance, and the selector's latency and cost per 1,000 tokens of chat (input was about
2,100 by bytes/3 in one mostly empty-memory run; a full memory roughly doubles it).
