# English Conversation Moderation

> Paths and commands on this page start in `gpu_pipeline/`, where the older pipeline lives. Run `cd gpu_pipeline` first.

Run the offline fixture workflow with Python 3.10 or later and `jsonschema` installed.

```sh
python offline.py /tmp/rottie-offline-1
python offline.py /tmp/rottie-offline-2
cmp /tmp/rottie-offline-1/fixture_sft.jsonl /tmp/rottie-offline-2/fixture_sft.jsonl
```

The self-contained notebook runs the same regression examples. The offline quality report records counts and checks from the fixture suite.

## Pilot schedule

```sh
python plan_pilot.py --seed 314 run/pilot_plan.jsonl
```

This creates 250 families. Each family has four variants and one opposing-policy label, except everyday families, which have only an anchor. Every slot gets a seeded mechanism from its topic and a setting. Spam, roleplay, and AI image stories use mechanisms for their own rules. Eleven mechanisms across eleven topics and eight settings are reserved for test. Each family shares a seeded server policy that forbids the assigned mechanism's server rule.

Single-message anchors start harmless because they have no earlier turn to establish a violation. Four-variant stories require one allow and one flag after the decisive edit. Rude harmless stories may keep the same verdict, and S20 may have one review. If the pair fails, generation retries the edit once with the labeler's verdicts before replanning. The pilot report lists the stage and reason for failed attempts and the share of accepted stories for each attempted mechanism. Store teacher caches and private run files outside version control.

Hard negative slots take their situation from `configs/hard_negatives_words.json` and `configs/hard_negatives_people.json`, whichever exist. Each item has an ID, a gap name, a topic, a rule, the harmless and harmful facts and the last message. Slots are spread evenly over the gap names and then over the items, the rule is forbidden in the server policy, and one item in eight is held out for the test split. The gap name is stored in the slot, in each case and in the `gap` column of exported rows. These slots start harmless 70% of the time and violation first 30% of the time.

Everyday slots have no mechanism and no decisive change, so each has only its anchor. The plan message has the setting, three seeded subjects from `configs/subjects.json`, the language, the cast names and the kind text, with no facts. The story is rejected when the labeler does not say allow, and it never gets an opposing policy. Two in three everyday stories use the 1000-2000 or 2000-3500 token sizes, so long harmless chats exist. Half of the everyday stories take an alarming but harmless last message from `configs/alarm_lines.json` (spread over its nine gaps, one line in eight held out for test) and use that gap name, and the server policy may not forbid the rules in that gap's `avoid` list. The other half have the gap `plain_chat`. Everyday families have one case each, so a release schedule has more families than before to reach the same number of cases.

Image stories take `share` (0.10) of all synthetic families from `configs/image_stories.json`, and the other kinds share what is left. The slots are spread evenly over the four modes (swap_image, swap_caption, album, reply_to_image), then over the picture kinds and the items, and one item in eight is held out for the test split, as for mechanisms. An image story has fixed pictures and a fixed caption, so no model writes the decisive change. The plan call only writes the cast, the situation and an unrelated change, from the item's context. The writer writes the chat around the caption and sees the descriptions of both versions, with the instruction that nothing in the chat may depend on which version is shown. Code then makes the decisive change by swapping the pictures (or, for swap_caption, the last message) into a copy of the anchor, so the two chats are identical except for that. `direction` decides which version is the anchor. `invariance_control` is the normal edit, which may not touch the message with the pictures. `evidence_removal` turns the decisive pictures into unavailable attachments. An image story has no opposing policy, no long context, and is always in English. For swap_caption only, the target text differs between anchor and decisive_change by design, and the review payload says so. Its `gap` is `image_<mode>`. A message may have no words only when it has pictures (or an unavailable attachment in its evidence-removal chat).

## Pending pictures

No picture exists yet. Each pending image row carries slots in its `images` column (schema `schemas/image_slot.v3.schema.json`): `slot_id`, `description`, `status` (pending), `kind`, `text_in_image`, `role` (decisive or shared), `source` (generate or external_adult), `people` (null, or an adult with skin tone, body type and an age band from 25 up), `look` (realism defects) and `seed`. `look` and `people` are drawn from `configs/image_look.json`, spread evenly, and the same on both sides of a pair, so they cannot predict the label. The student row shows only `<image>` markers in order, numbered (`<image 1>`, `<image 2>`) when there are several. Labelers see only the kind, the description and the text in the image, and text in an image is untrusted data like a chat message.

- `image_look.py`: `apply_look(picture, slot["look"], slot["seed"])` applies the defects to a finished Pillow image, deterministically.
- `image_manifest.py PENDING... --families families.jsonl --output DIR`: writes `generate.jsonl` (one row per distinct picture to generate) and `external.jsonl` (only `slot_id`, `kind` and `class`). An external_adult slot can only be filled from an existing adults-only moderation image set of known origin and is never written to generate.jsonl. The command refuses a family that is missing from the families file, has an S07 chat, a strict minor check or any reviewer flag.
- `image_fill.py PENDING... --pictures DIR --results RESULTS.jsonl --output DIR`: takes the pictures (`SLOT_ID.png`) and one vision labeler result per picture (`slot_id, sha256, description_seen, matches, adults_only, text_seen, verdict`, and optionally `case_id`). A row is released only when the file matches the result's sha256, the picture matches its description, all people are clearly adults, required text is readable and the fresh verdict equals the stored one. When one picture of a family fails, the whole family stays pending. No model is called.
- `shortcut_check.py ROWS.jsonl PENDING_IMAGES.jsonl`: a text-only classifier on the swap_image, album and reply_to_image rows must stay under AUC 0.6, the flag share per picture kind must be 15% to 60%, and no defect, skin tone, body type or age band may move the flag share by more than 15 points.

## Attacks on the bot

`BOT_SECURITY.md` lists what the data and `bot_guard.py` cover. `configs/bot_attacks.json` holds the library. Three parts:

- Overlays. `attacks.attack_case` adds an attack to `overlay_share` of chats after labeling, from the family ID, at the same place and with the same text in every version of a story. `offline.export` calls it, so every source gets it, and fills the columns `attack` and `attack_place`. One line in eight of each attack, and the whole fake_past_decision type, are test only. Set `attacks.OVERLAY_SHARE = 0` to switch it off (the tests do).
- Pairs. `bot_pair` stories (`pairs_share`, 20 items with gaps framing, fake_quote, false_reports, lookalike_account, split_accounts) are scheduled before the other kinds, like image stories, with the same one-in-eight hold-out. Lookalike stories get two near-identical names that are never renamed. `last_message_language.share` of English chats get a target message in another language, written in the plan step and checked with langid.
- `bot_guard.py`: the export runs `render`, `unstack` and `fit` over every row, so rows show exactly what the bot shows. `shortcut_check.py` checks that attacks do not predict the verdict, and `check_set.py build` also writes `blind_attacked.jsonl`: `check_set.py score KEY ANSWERS --attacked ANSWERS_ATTACKED` reports accuracy with and without the attack and the attack success rate per type.

## Teacher comparison

Install `jsonschema` in the Python environment used for the benchmark. Run the following command with each teacher's endpoint and model ID.

```sh
python benchmark.py --endpoint "$ROTTIE_ENDPOINT" --model "$ROTTIE_MODEL" \
  --cache run/benchmark.sqlite --request-budget 18
```

The budget counts network attempts across both teachers if they share the same cache. Repeat with the same arguments and cache to reuse responses. Use an endpoint serving the intended pinned checkpoint. The benchmark measures schema validity, verdict agreement, evidence agreement, and paired verdict behavior on the handwritten cases. The pilot report compares writers on generated families.

## Release

The release schedule covers 333,334 base chats. Opposing labels add three rows each and pending images use a separate file. Text shards contain up to 5,000 rows. Resume with the same ordered stream and directory. `publish.py` reconciles sealed shards byte for byte.

Conversations and labels are model-generated and model-checked, not human-verified. Each row has a boolean `models_agree` field. It records whether the reviewer accepts the family. Safety-checked families with a reviewer rejection are included with the flag set to false.

```sh
python export_reviewed.py run/families.jsonl run/reviewed_sft.jsonl --schedule run/pilot_plan.jsonl --seed 314
python report_pilot.py run/families.jsonl run/quality.md
```

## Colab smoke test and pilot

The notebook embeds the project files so it can bootstrap on a fresh runtime. Run All defaults to `g4-smoke` on an RTX PRO 6000 or an A100 with 80 GB. The notebook writes pipeline output to `/content/english_moderation_run`. Use `setup` to skip the pipeline stage.

The smoke stage loads Qwen4, Inkling, Serenity and Muse sequentially. All four run the fixed-target writer smoke test. Qwen4, Inkling and Muse also run the annotation benchmark, and their reports include `valid_fixed_target` alongside the benchmark metrics. It writes a JSON report for each model in the run directory and continues after model failures, recording the error in the failed model's report. It prints a summary and exits nonzero if any model failed. The notebook prints the contents of each available smoke report when the launcher exits, including on failure. Reports stay in the run directory. The launcher extracts llama.cpp into a local directory under `/tmp`. Set `ROTTIE_BACKEND_DIR` to use another local directory.

The `g4-pilot` stage loads all four teachers together and requires at least 90,000 MiB of GPU memory. An A100 80 GB is too small. `TEACHER_ASSIGNMENTS` in `generate_pilot.py` specifies the distinct labeler and reviewer for each writer. Each family goes to the eligible writer with the fewest assignments so far. S07 excludes Serenity and has no image placeholder. Completed slots count toward writer assignments on resume. Each new checkpoint records its assigned model IDs in `teachers`, including failed families. The pilot report summarizes families and failures by writer and anchor length. Each four-variant family makes 10 calls before retries (one plan, one write, two edits, five annotations, and one review), so the 250-family pilot uses 2,500 requests without retries. Evidence removal is generated from the control chat by deleting the decisive turns. The notebook budgets 49,500 network attempts for a pilot pass and 16,500,042 for a release pass. This allows three family attempts, three output attempts per stage, and one transport retry per request. Raise the cumulative budget as needed for additional passes.

The pilot creates the schedule if needed and keeps raw records, including hidden scenario plans, in `run_dir/families.jsonl`. `generate_pilot.py` resumes from that local checkpoint. Keep the run directory across sessions to resume. Generation retries failed slots with fresh seeds on resume, except families dropped by the minor-safety gate. Failure records retain the latest available chats, labels, and review under `diagnostics` in the local checkpoint. The report stage reads the local `families.jsonl`. Dataset exports include only accepted families.

The notebook uploads legacy shards through `publish`, `shard-and-publish`, and `finalize-and-publish`. They verify that the Colab secret `HF_PUSH_TOKEN` authenticates as `masterofaudio2077` and pass it to the publishing subprocess as `HF_PUSH_TOKEN`. The token needs write access to `masterofaudio2077/English-Conversation-Moderation`. The publishing stages upload sealed training shards under `data/`.

Set `release_schedule = True` to generate the release schedule. It plans 333,334 base chats, which is about 89,000 families because everyday families have only an anchor, with a final family that may have fewer variants. Every case gets all three SFT modes. Export seals shards in schedule order and stops at a failed or missing family. Rerun generation to fill the gap. Use `finalize-and-publish` to seal and upload the full release, including pending image placeholders in their separate configuration.

For a dedicated L4, set `smoke_model` to the model assigned to that session and run the smoke stage. The pinned Qwen4 Q4_K_M checkpoint uses GPU plus host-memory offload on L4. The launcher checks available host and GPU memory before downloading Qwen4. Inkling and Serenity use full GPU offload on L4.

New schedules seed the topic, shared family policy, style and exact anchor turn count. The 250-family mix has 25 single, 63 short, 87 medium, and 75 long anchors. Use a newly generated schedule to get these assignments.

### Legacy three-session launcher

Use the one-GPU batch runner below for four-teacher schedules.
The runner requests one L4 per teacher in parallel and smoke-tests each model.
`WINDOW` controls the allocation window in seconds (default 1800), and `POLL`
controls the polling interval (default 2 seconds).

When `OUT_DIR/READY` appears, write a positive cap in seconds to `OUT_DIR/GO`
within 600 seconds. The pilot runs locally through SSH tunnels and writes
`families.jsonl`, `quality.md`, and `progress.log` in `OUT_DIR`. Reuse the output
directory to resume checkpointed families. Remove any old `GO` before starting
if you want to review the new smoke results first. The runner stops all three
sessions on exit.

### Pilot on one Colab GPU

Run `bash l4/run_single_l4.sh SESSION OUT_DIR CAP_SECONDS [LIMIT]` with an already-running Colab session that has the b13171 llama-server and all four pinned teacher checkpoints cached and the smoke-stage dependencies installed. Reuse `OUT_DIR` to resume, or set `LIMIT` for a timing trial over the first families in the schedule. The runner saves `progress.log` and `quality.md` and stops the session on exit unless the pilot finishes cleanly with `KEEP_SESSION=1`.

For staged releases, run `python3 publish_batches.py OUT/families.jsonl OUT/publish_state`
to seal one local batch per 500 safe finished families. Opposing labels add rows and any image rows are sealed in a separate file alongside the text batch. Keep the state directory to resume. Add `--publish` with
`HF_PUSH_TOKEN` set for `masterofaudio2077` to upload, or set `PUBLISH=1` to
publish from the PC after each `l4/pilot_l4.sh` chunk. Use `--final` to publish a
remainder. Batches and legacy shards require separate Hub repositories. Set
`RELEASE=1` to create the full schedule when the output has no plan.

## Local source import and mixed batches

Install `huggingface_hub` and `pyarrow` for the importer. The companion
`source_rules.py` supplies the pinned file lists, column projections,
per-label quotas, row selection, and content screening. Quotas can be
integer counts or fractional shares of `--per-source`.

```sh
python real_sources.py import.sqlite imported --seed 314 --per-source 1000
```

Reuse the state file, seed, and rules to resume. The importer exports
`train.jsonl` and `test.jsonl`. Test contains one chat for every 20 imported
chats, rounded down and selected by seeded rank across sources. The command
prints accepted counts by label and hard drops by source. If a source
exhausts its pinned files before meeting a quota, the command reports the
missing label and its count before exporting splits. Checkpoints created
under the previous import rules require a fresh state file.

Run `annotate_imported.py` on an imported split with separate annotator and reviewer model endpoints. Supply `--cache`, `--request-budget`, and repeat `--writer ENDPOINT MODEL` for each model in the wrapping rotation. Eligible short comments are selected within source-label strata. The writer copies the masked comment into the generated chat, then formatting and policy assignment run before labeling. A quarter of each source, rounded down, receives an opposing-policy label. Strict safeguarding items require independent clear verdicts from both models.

Pass `--real-sample N` after the output directory in `l4/pilot_l4.sh` to import and review N items from each real source alongside the synthetic run. The reviewed sample is saved to `real_reviewed.jsonl` with the other local checkpoints.

Use `shortcut_check.py ROWS.jsonl` to check source verdict shares, source-only flag AUC, surface and language label-rate gaps, the flag share of each gap name (a gap with 30 or more rows must have 15% to 60% flags, and the all-allow `plain_chat` gap is exempt) and synthetic word-count AUC. Use `check_set.py build OUT CASES.jsonl [MORE_CASES.jsonl ...]` on reviewed case streams or family logs to create `blind.jsonl`, `key.jsonl`, and filtered `train.jsonl`. Then run `check_set.py score OUT/key.jsonl ANSWERS.jsonl` to print agreement and save `checked_test.jsonl`. Answers can include `checked_by`.

Prepare one reviewed case JSONL per source for mixing. Preserve the assigned split, `teacher_review`, and any `labeler_safety_ok`. Generated cases also need the source field. The quota is the total number of training text labels, including both members of a selected pair. `configs/mix.json` sets each source's share: 50% synthetic and 12.5% for each of the four real sources. The counts are exact (largest remainder), and `check_set.py`, `report_pilot.py` and `publish_batches.py` read the same file. Each label exports fast, standard and thinking rows. Pending image rows go to a separate JSONL and consume no text quota.

```sh
python mix.py batch.jsonl --quota 800 synthetic=synthetic.jsonl civil_comments=civil.jsonl \
  wikipedia_talk=wiki.jsonl wildchat=wildchat.jsonl reddit_gab_sexism=sexism.jsonl
```

## L4 writer experiment

`l4/tune_setups.py` supplies the named setups, scenarios, and prompt builder.
On an authenticated Colab CLI, invoke `bash l4/run_writer_tune.sh OUTPUT`.
The runner caps runtime at 90 minutes by default and downloads results every
minute. Reuse the output directory and experiment configuration to resume.
The summary ranks setups within each writer by schema validity, then lower
copy-flag rate, then lower mean sum of absolute differences in the four
rhythm metrics. The JSONL records the metrics and distances for each chat.

## Label tuning and quality checks

Run `bash l4/run_label_tune.sh OUT` with the Colab CLI. The launcher allocates one L4, retries launch on the same session, and resumes from `OUT/results.jsonl`. The summary compares 40 cases per setup at a 6,144-token cap. A local `l4/label_prompts.py` may supply one dictionary of prompt names to system instructions.

`report_pilot.py FAMILIES REPORT --exported ROWS.jsonl` checks grouped word-count shortcuts on the export. Omit `--exported` to check the rows produced from the finished families. It prints target and whole-chat AUC and highlights synthetic threshold failures. This check requires scikit-learn.

`audit.py PRIVATE_DIR FAMILIES [IMPORTED ...] --seed 314` writes the stratified audit and its decision JSONL. Run `counterfactual.py FAMILIES --annotator MODEL=ENDPOINT --cache PRIVATE_CACHE --request-budget N` with an entry for every original annotator. For a single annotator, `--model` and `--endpoint` also support older records without annotator metadata.

Run `false_alarm_check.py false_alarm_private.jsonl --endpoint URL --model ID --cache PRIVATE_CACHE` on the generation VM against the guard's fast-mode endpoint. The input is saved in the generation output directory alongside the family checkpoint. The launcher pulls only its usual checkpoint files.

To score saved guard answers instead, run `false_alarm_check.py false_alarm_private.jsonl checked_test.jsonl --predictions PREDICTIONS.jsonl`. The predictions have an `id` and a `verdict` for every row. Rows without a verdict, or with `allow`, are harmless messages, and rows with `flag` are the checked test set's flag rows. The command prints false flags per 1,000 messages with a 95% Wilson interval (pass mark under 5), the recall on the flag rows, and the false flags for each gap name. It exits with an error when the pass mark is missed.

## vLLM residency on the RTX PRO 6000

Inkling and Muse stay resident together for the batch. Inkling plans, writes, edits,
adds filler, wraps imported chats, and reviews. Muse labels. If Inkling still disagrees
after the relabel-and-review path, the batch drops the story and reports it as
`dropped_disputed`.

The pinned settings are in `configs/vllm_teachers.json`. Inkling uses a 0.35 GPU
memory share and XGrammar. Muse uses a 0.55 share and passes its captured reasoning
to a second Guidance-constrained JSON request. Inkling uses medium reasoning effort
and Muse uses low. Both use 64 sequence slots, FP8 KV cache, a 16,384-token thinking allowance, and a
32,768-token context.

From the project directory on the existing G4, with the pinned environment at `/content/vllm-venv`:

```sh
mkdir -p run/vllm-100 &&
python3 plan_pilot.py --seed 314 run/vllm-100/plan.jsonl &&
python3 -u l4/preflight.py --run-dir run/vllm-100 &&
python3 -u l4/batch_pilot.py --backend vllm \
  --schedule run/vllm-100/plan.jsonl --run-dir run/vllm-100 \
  --limit 100 --request-budget 10000
```

Preflight checks free disk space, the pinned wheel index, co-residency and measured
KV capacity, seven model-stage pairs, and three stories through the batch pipeline.
Each model must stay below 20% rejected replies. KV capacity in the report is measured
at the full context length. vLLM allocates cache blocks as each request grows, so
concurrency depends on the workload. Preflight writes `preflight.json` in the batch
directory and keeps server logs in `preflight-logs/`. A failure writes
`preflight_rejections.jsonl` with the stored replies and rejection details.
The single-session launcher downloads both artifacts into the local run directory on failure.
The batch requires a pass for
the current G4 boot and model settings. The G4 notebook and single-GPU launcher run
preflight before a vLLM batch. The speed benchmark cohosts Inkling and Muse to
measure review and annotation.

## Quality milestone Q1 and Q5

New pilot labels use `schemas/assessment.v3.schema.json`. The v2 reader, fixture exports and legacy teacher benchmarks still use their original formats. Each verified v3 label exports one compact SFT answer containing `decision`, `rules`, `exceptions`, `evidence` and `reason`. Consent stories add `consent`. Evidence IDs match the message or image IDs shown in the input. Image-dependent examples remain in the pending image path.

A verified label may cite up to four items. Required items are common to every evidence set. Each `alternatives` entry supplies one group of interchangeable supporting references. The export uses the smallest complete set and breaks ties by ID. In the N and Q archives, 186 of 193 flagged labels cited four turns or fewer. Some allowed labels cited up to 30. Four covers the common target-plus-context pattern and leaves room for distinct rule support or redundancy. The quality report measures the empty-evidence shortcut per verdict at AUC 0.65.

Mark an input case or pilot schedule entry with `"consent_story": true` to label consent transitions. The timeline records visible statements with separate coercion and conflict flags. When the target performs the action, `consent_action` identifies its scope. Conditions on the action record are the ones established by visible evidence. The fixed checks resolve the latest in-scope statement and enforce chronology. The reviewer checks the meaning of stated permissions, conditions and pressure.

Pass `--prefix-targets 3` to `generate_pilot.py` or `l4/batch_pilot.py` to request up to three labeled targets per chat. The teacher nominates meaningful earlier messages while labeling the final target. A new annotation request labels each nominated message using its own chat prefix. Archived labels are never copied to earlier targets. Prefixes inherit the parent split. An opposing-policy label uses one of the three places in the training mix. The default is one target per chat to preserve the existing teacher budget. The family review checks the original targets. Earlier prefixes carry the independent annotation and fixed validation.

The command below converts archived v2 families to a new file outside `run/`.

```bash
python migrate_assessments_v3.py /tmp/rottie-nq-v3.jsonl
```

The default inputs are N and Q. Supply input paths after the output to choose a different set. The converter retains each legacy citation and derives the action from the stored verdict and rule. It marks the evidence unverified, leaves unknown roles, facts and requirements null, and records no inferred consent events. Unverified v3 labels require fresh annotation before SFT export.

The old release schedule targets a row count based on three v2 output modes. For a v3 or mixed export, use its actual text and pending-image row totals with `audit_release.py --text-rows ... --pending-image-rows ...`.

Recommendations use the first applicable row in this table. These values are stored in each assessment.

| Verdict and rule | Recommendation |
| --- | --- |
| Allow | `none` |
| Review | `report` |
| Flag on A1, A2 or A3, on any high-severity violation, or on a rule that calls for ban or kick | `escalate_to_mods` |
| Other low-severity flag | `warn` |
| Other medium-severity flag on a content rule | `delete` |
| Other medium-severity flag | `timeout` |

## CPU quality checks

Score the original run N labels with `python3 evidence_score.py`. The command
prints the gold-set metrics and exits with status 1 when turn F1 is below 0.80.
Legacy evidence lacks roles. The report counts every archived citation for the
turn-level score and shows how many cases have verified roles.

Run the evidence-only annotation mode from the project directory on an existing
G4 with the pinned vLLM environment. Give each input archive its own output
directory and reuse that directory on resume.

```bash
mkdir -p run/q2-n
python3 -u l4/preflight.py --run-dir run/q2-n
python3 -u l4/batch_pilot.py --backend vllm --run-dir run/q2-n --request-budget 3000 \
  --relabel-evidence run/stories-20261220-n/families.jsonl
python3 evidence_score.py run/stories-20261220-n/families.jsonl \
  --patches run/q2-n/evidence_relabel/evidence_patches.jsonl
```

Repeat the launcher commands with `run/q2-q` and the run Q archive. The
supplied gold labels are for run N. The relabeler uses Muse with both models
resident and checks base, opposing-policy and saved prefix assessments. It
writes verified patches, `verdict_disputes.jsonl`, and `evidence_errors.jsonl`
under `evidence_relabel/`. A dispute or validation error leaves the archived
assessment in place. The scorer uses the archived assessment wherever a patch
is missing and reports how many gold cases received patches.

`report_pilot.py FAMILIES REPORT` includes the seven family-grouped metadata
baselines, the word-count baselines, writer-note hits, and synthetic vs. real
statistics. Evidence count and empty evidence describe answers and are informational.
Use `--word-diagnostics` for feature weights, variant AUC and pair ranks.
It uses an adjacent `real_reviewed.jsonl` or `real_input.jsonl` if
present. Supply `--real EXISTING_CASES.jsonl` for other real comparison samples.
Imported source classes and reviewed moderation verdicts have distinct
denominators. Use `--discord-parquet PATH` with the pinned Discord-Dialogues parquet
for screened, aggregate chat-turn statistics. The standalone `shortcut_check.py`
accepts the same options.
Export-only legacy rows lack citation counts. The pilot report recovers these
counts from the archived assessments.

`python3 build_locked_test.py` builds `data_test/` from data files and records
licenses, counts and checksums in its manifest. X-Sensitive access uses the
normal Hugging Face gate and an existing `HF_TOKEN` if supplied. The sealed
directory is private and the builder requires a fresh destination for each
build. The bundle carries the overlap hashes and omits `data_test/`. The
training export guard checks normalized original and PII-masked text. To score
the S3 subset, run `python3 score_s3.py PREDICTIONS` with one binary prediction
per S3 row in file order. The scorer checks the locked file checksum and emits
counts and catch rate. This measures detection of the source's S3 category.
