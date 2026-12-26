# crew: the current dataset pipeline

A **wave** is one batch of chats with a name, such as `A14`. Code writes its slots (what each chat must contain), writers fill them, a blind reviewer judges them, and code keeps the chats where the plan and the reviewer agree.

## Run it yourself

You can use these scripts to make your own dataset. Steps marked **Claude** need your own Claude access, for example Claude Code or an API key. No key comes with this repository. Everything else is plain code on your machine.

Setup, from the repository root, with Python 3.12 or later:

```sh
pip install -r requirements-test.txt
```

All commands run from the repository root. `DATA` below is `run/expand/crew`, or `$ROTTIE_DATA/expand/crew` if you set `ROTTIE_DATA`. Pick a new wave name each time, here `W1`.

1. **Plan.** `python crew/make_slots.py W1 10 10` writes 10 slot files of 10 chats each to `DATA/slots/`. Never run it twice for one wave.
2. **Write (Claude, Haiku).** Start one writer per slot file with `PROMPT_WRITER.txt`, filling in `WAVE` and `NN` (01 to 10). The guide is `WRITER.md`. Output goes to `DATA/out/W1-WNN.jsonl`.
3. **Check.** `python crew/check_crew.py DATA/slots/W1-W01.json DATA/out/W1-W01.jsonl` for each file.
4. **Blind.** `python crew/review.py blind W1` writes the chats without the answers to `DATA/review/`.
5. **Review (Claude, Sonnet).** Give `PROMPT_REVIEWER.txt` to a fresh reviewer that has not seen the slots. The guide is `REVIEWER.md`.
6. **Score.** `python crew/review.py score W1` shows where the reviewer and the plan differ.
7. **Build.** `python crew/export_crew.py DATA/export W1` writes `train.jsonl` and `development.jsonl` there, keeping only the chats both agree on. Name several waves to merge them.

If you use Claude Code, `RUN_WAVES.md` is the instruction for one coordinator that does steps 1 to 6.

Optional:

- **Extra rows:** add `--extras` in step 7 for long chats, changed spellings and attempts to give the bot orders. Long chats that need a summary wait for one (**Claude**, `PROMPT_SUMMARY.txt`, see `long_crew.py`).
- **Reasons (Claude):** `reasons.py` with `PROMPT_REASONS.txt` and `PROMPT_REASONS_REVIEW.txt`. Rows without one stay empty.
- **Picture chats:** `image_slots.py`, `photo_slots.py`, `cosplay_slots.py`, `bikini_slots.py` or `manga_slots.py` plan them, each with its own `PROMPT_WRITER_*.txt`. Photo and panel waves need your own pictures and labels under `ROTTIE_DATA/image_pool`. None come with this repository.
- **Upload:** `push_crew.py` builds Parquet files and a dataset card, and uploads only with `--push`. It replaces the files of the dataset with your build, needs the image pool and is set to the author's Hugging Face account, so change `OWNER` first.

## Other files

- `image_form.py build` writes `image_forms_v4.json`, the picture situations that `image_slots.py` uses. It is made from `gpu_pipeline/configs/` the first time it is needed and is ignored by git.
- `rule_styles.py` and `rule_swaps.py` rewrite server rules in other styles and make copies of a chat under other rules.
- `picture_type.py` sorts pictures into types, `dataset_report.py` counts what a build holds, and `evaluate_suites.py` scores a model on test suites.
- [rounds/](rounds/README.md) has the scripts of single rounds, sorted by topic.
- `paths.py` holds every folder the scripts use.

## Models

- Writer: Claude Haiku 5.5 (Claude Opus 5.6 wrote some picture chats).
- Reviewer: Claude Sonnet 5.6, blind to the intended verdict.

## What stays private

Everything under the data folder: slots, keys, names files, writer output, review files, reasons, exports, downloaded photos and panels, and their labels. `run/` is ignored by git. Some tests need earlier private waves and are skipped without them.

The private test sets, the raw files of earlier rounds, the answer keys and the photos are not published.
