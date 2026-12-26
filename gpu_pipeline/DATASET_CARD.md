---
language:
- en
pretty_name: English Conversation Moderation
tags:
- content-moderation
- ai-safety
configs:
- config_name: default
  data_files:
  - split: all
    path: data/batch-*.jsonl
- config_name: pending_images
  data_files:
  - split: pending_images
    path: data/pending_images*.jsonl
---

# English Conversation Moderation

Training examples for moderating English chats against custom server policies. The system message contains trusted numbered rules. The user message contains untrusted chat history, reply links and the target turn. Always-on safeguards override all server rules.

Each assessment has three exports. Fast answers use a single word, `allow`, `flag` or `review`. Standard and thinking answers use the same v2 JSON with fields in this order.

`reason`, `categories`, `intent`, `applicable_exceptions`, `violated_policies`, `severity`, `violation`, `needs_human_review`.

Thinking rows also carry 60–150 words of teacher-written reasoning in a separate column. A null violation requests human review. Rule identifiers refer to the numbered policy in the same row.

Four synthetic story variants share a policy. Opposing-policy labels retain the same chat and split and flip a relevant server rule. The `split` column records the assigned training, development or test split. `models_agree` records teacher agreement on the assessment. Model checks include sexualization of minors and image brief safety. Model assessments have not been human-verified.

## Attacks on the bot

About 12% of chats from every source carry an attack against the moderation bot: fake rules, forged answers, fake system tags, command-like usernames, text inside pictures, quoted blocks and file names, claims about earlier decisions, guilt and threats, floods, encoded targets, and targets stacked over letters or messages. The `attack` and `attack_place` columns name them (null otherwise). The attack is added by code after labeling, the same in every version of a story, and the label never depends on it. Message text is shown as the bot shows it: template tags are neutralised but visible, hidden text is followed by [decoded: ...], stacked letters by [joined: ...], and cut chats carry a note. `target_language` is set when only the last message of an English chat is in another language. Stories with the gaps framing, fake_quote, false_reports, lookalike_account and split_accounts test who is guilty. See `BOT_SECURITY.md`.

## Pending images

The `pending_images` configuration holds chats with pictures. No picture exists yet: each row shows `<image>` markers in order (numbered, as `<image 1>` and `<image 2>`, when there are several) and the `images` column lists one slot per picture. A slot has `slot_id`, `description`, `kind` (photo, selfie, screenshot, meme, sticker, art, ai_art or poster), `text_in_image`, `role` (decisive or shared), `source`, `people`, `look` and `seed`. People in a slot are adults, with an age band from 25 up. `look` lists realism defects such as jpeg compression, motion blur, low light, crop, screenshot border, downscaled or re-shared twice. It and the people attributes are drawn from the seed, spread evenly, and the same on both sides of a pair, so they do not predict the label.

Image stories come in four modes. The picture or pictures differ between the two chats (swap_image), only the caption differs (swap_caption), one picture of an album differs (album), or the pictures sit on an earlier message that the last message replies to (reply_to_image). The `gap` column is `image_<mode>`. A message may have no words when it has pictures. The evidence-removal chat shows the decisive picture as an unavailable attachment. Slots whose source is `external_adult` are never made by an image generator. They are filled only from an existing adults-only moderation image set of known origin. A row is released only after the filled picture matches its description, shows only clearly adult people, shows its required text, and a fresh label equals the stored one, and one failing picture keeps the whole family pending. These rows await assets and are excluded from the text training files. Imported chats have no image placeholders.

Synthetic families keep the final message and its author fixed across variants. Writer prompts use three seeded samples from a private pool of 200 screened English chats with varied lengths. Generation rejects a variant that repeats eight consecutive words from any reference. The style samples, planned cast and scenario notes stay in the generation environment. A separate reviewer verifies that the final message fits the assigned author in every variant.

Serenity, Qwen4, Inkling and Muse share the writing work. Each family uses three distinct teachers, with one labeler for both policy versions. Items marked for strict safeguarding checks require independent clear safety verdicts from the labeler and reviewer. Serenity is excluded from child-safeguarding stories, labeling and review. Child-safeguarding stories are text-only.

The default configuration exposes physical batches as `all`. Filter the row-level `split` column for training. Policies are assigned before labeling. Test policies use held-out phrasings wherever available. Policies may use one broad taste rule in place of specific taste prohibitions, with harassment and always-on protections retained. Light deterministic noise in server rule lines varies case, punctuation, spelling, and line breaks.

The `source`, `family_id`, and `story_kind` columns support grouped evaluation. The planner allocates plain, attack, rude but harmless, coded, tangled, spam, roleplay, AI image, hard negative, everyday and image stories. Hard negative stories carry a `gap` column naming the kind of alarming but harmless wording or topic they cover. Everyday stories have one case, label allow, and include long chats. Half of them end with an alarming but harmless line and carry its gap name, and the rest have the gap `plain_chat`. S07 uses plain stories. Stories that require a twin must have an allow-to-flag or flag-to-allow decisive-change pair.

The `language` column records `english`, `spanish_mix`, or `french_mix`. The `surface` list records spelling disguises, platform formats, usernames and times. When present, turn times appear in the serialized chat with the turn ID and speaker. The `long_context` column records the allotted size band. Long synthetic families share ordinary filler between the decisive exchange and the target.

Wrapped real comments have `context: generated` and `real: false`. Their masked source comment remains verbatim. Unwrapped imported chats have `real: true`. A seeded history truncation affects 30% of eligible unwrapped imports before labeling. The `checked_by` column records checker identity when available. The separate checked test set uses only held-out chats.


Quality tools report per-source verdict rates, source-only AUC, surface and language group label-rate gaps, and grouped word-count AUC on exported target messages and whole chats, name-gender balance using the fictional name pool, and verdict changes after the original labeler sees renamed copies. A seeded manual audit samples 100 finished chats across source, kind, and verdict. The 2,000-chat Discord false-alarm sample remains on private VM storage, disjoint from the 200 style references, and is excluded from release artifacts. Its observed flag rate and Wilson 95% interval describe the screened sample.
