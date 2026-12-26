# Fandom coverage (anime, manga, gaming)

> Paths and commands on this page start in `gpu_pipeline/`, where the older pipeline lives. Run `cd gpu_pipeline` first.

Draft, written 2026-12-21. Not wired into any planner or generator. No model ran.

## Files
- `configs/fandom_situations.json`: 78 pairs (AF001 to AF078), 312 blocks, sexting_situations format. harmless = allow, harmful = flag.
- `configs/fandom_image_slots.json`: 25 slots (AFI001 to AFI025), image_stories.json format, `share` 0.
- `check_fandom.py`, `tests/test_fandom.py`: validation and coverage.
- `fandom_shortcut.py`, `fandom_indep.py`: copies of the sibling shortcut checks.

## Scope
Owned: AN-01 to 06, 08 to 17, 19, 22 to 28. Not here: cosplay (AN-07, AN-18; sibling file), general adult promotion and solicitation (sibling files).
Excluded by project decision: AN-20, AN-21.

Each item carries `community` and `scenario` as review metadata. It is never model input. The image format allows no extra fields.

## Gaps
- No pair for these existing rules: affection, consent_scope, dating_requests, flirting, profanity, sex_education, swimwear.
- One pair each only for AN-01, AN-12, AN-15, AN-16, and for the adult-only anime community.
- No review (insufficient context) blocks, so every label is allow or flag.
- Hard negative share: each pair has one allow side, so half the text blocks are allow. There is no allow-only set.
- No 300-slot plan and no split planner. Family splits would come from the existing `seeded_split`.
- Drawn explicit pictures have no source: `external_adult` is a photo set.

## Shortcut check (five seeds, grouped by item)
word-LR 0.88, NB 0.91 after the rewrite for natural lines. Many of these rules forbid explicit talk, so explicit words are real evidence. Judge the pooled score, not this file alone.

## Labels to review first
- AF013, AF039, AF054 (A2): the allow side is a game or a scene that still sounds like a threat.
- AF001, AF010, AF012, AF020, AF065: the harm turns on a few reordered words.
- nudity, explicit_talk and adult_promotion flags rest on the server rule, so another member asking for the content does not excuse it.
- Many blocks were written as word-for-word twins. Some read stiffer than real chat and need a hand pass.
