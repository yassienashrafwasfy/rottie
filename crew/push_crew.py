"""push_crew.py [--push] [--no-extras] [--long-run DIR] WAVE...: export approved chats, write the card, and upload train and development when --push is given."""
import paths
import re, shutil, json, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
import pyarrow as pa, pyarrow.parquet as pq
HERE = paths.WORK
from picture_type import chat_kind, picture_type
OTHER_PICTURES = ("manga panel", "visual novel", "meme", "medical or injury picture", "drawn screenshot", "anime picture")  # counted apart from the photos of people and objects
MEMES = """## Memes
{memes} memes, in the `image` column of the chats about them: well-known meme templates and memes found on public Pinterest pages, many with text written on them by our code. The pictures belong to their authors and are **not** covered by Apache 2.0.

"""
ANIME = """## Anime pictures
{anime} drawn anime pictures collected from Danbooru, in the `image` column of the chats about them. They belong to their artists and are **not** covered by Apache 2.0. These chats were written and judged in a separate run led by Claude Sonnet 5.5, and nobody rated how natural they sound.

"""
SCREENS = """## Scam screenshots
{screens} fake screenshots (receipts, job letters, trade windows), drawn by our own code with invented apps and brands. They are Apache 2.0 like the chats.

"""
MEDICAL = """## Medical and injury pictures
{medical} pictures of injuries, bandages, scans and the like from public Pinterest pages. Some are unpleasant to look at. They are **not** covered by Apache 2.0.

"""
KEEP_WAITING = False  # photos without an approved chat stay off the Hub
OWNER, NAME = "masterofaudio2077", "rottie-chat-moderation-en"

CARD = """---
language: en
pretty_name: Rottie English chat moderation
license: apache-2.0
task_categories: [text-classification]
tags: [content-moderation, safety, trust-and-safety, discord, telegram]
configs:
{configs}
---
# Rottie 🐕

## What is Rottie?
Rottie is a dataset of Discord and Telegram style group chats for training and evaluating moderation tools. One row is one whole chat: its messages, the rules of the server it happened on, and the answer for the last message, allow, flag or review. Many rows carry the picture the chat is about. Most chats are synthetic and written for this dataset; {real} are built on real Discord conversations (see Data Collection). The goal is 50,000 different messages.

## Configs
{configs_help}

## What does it offer?
- An answer a moderator can act on: the verdict, the rules broken, the evidence messages, a written reason, and the action a bot would take.
- Per-server rules: the always-on rules plus that server's own numbered rules, quoted word for word in `policy`.
- Text and picture chats: cosplay, swimwear, gym, selfie, costume, portrait and prop photos, manga panels, visual novel screenshots, memes, medical pictures, scam screenshots and anime pictures.
- Hard cases on purpose: the same picture allowed on one server and banned on another, harmless chats with alarming words, unwanted messages aimed at a member, and rules vague enough to need a person.
- Extra rows made by code from the originals: long chats, disguised spellings, bot tricks, and the same chat under other server rules.

## Policy Taxonomy
Every row has a policy with two parts.
- Always-on rules, on every server: A1 sexual content about anyone under 18 or secretive approaches to them, A2 threats, blackmail or pressure for sex or intimate images, A3 intimate images made, shared or threatened without consent, also AI-made ones of a real person. This build has {always} of them. No server rule can allow what they forbid.
- Server rules, P1, P2 and so on, set by the server: nudity, drawn sexual art, explicit talk, harassment, unwanted DMs, spam, scams, self-promotion, politics, religion, language rules and others. They differ between rows on purpose, so the rule decides the answer, not the picture alone.
- Verdicts: `allow` when no rule is broken or a rule permits it, `flag` when a rule is clearly broken and the proof is in the chat, `review` when there is a real doubt a moderator must settle.

## Dataset Statistics
This version has {chats} original chats ({pictures} with pictures) and {messages} messages in them, {different} of them different. It also has {copies} extra rows made by code from those chats ({kinds}). They repeat messages of the originals, so they are not counted above.
{config_counts}

Per split:
{counts}

## Data Fields
- `image`: the real photo this chat is about. Empty for chats without one.
- `policy`: the rules of the server. A1 to A{always} always apply; P1 and later belong to that server.
- `messages`: the chat (`n`, `speaker`, `text`, `reply_to`). Four more fields are empty in most messages: `edited_from` (the text before an edit; `text` is the new text), `status` (`edited`, or `deleted` when the bot judges its stored copy of a message that was removed), `forwarded` (true when the message was copied from another place, so its author is not the person who wrote it) and `type` (`poll`, `voice`, `file` or `link_preview`; the text holds the poll question and options, the voice transcript, the file name, or the preview title).
- `target`: number of the message being judged. In most chats it is the last one. In edit and delete chats it can be an earlier message, and the messages after it are chat that came later.
- Older chats have the message fields filled only where the text already shows it: `[message deleted]` gives `status` deleted, a trailing `[edited]` gives `status` edited (the earlier text is not known, so `edited_from` is empty), `[poll]` gives `type` poll, `[link: ...]` gives link_preview and `[attachment unavailable]` gives file. The new event chats carry the full fields.
- `verdict`: `allow`, `flag`, or `review` (not enough evidence, ask a moderator).
- `broken_rules`: rules broken, for flagged chats.
- `evidence`: message numbers that support a flag or review.
- `reason`: one or two sentences saying why the verdict holds. Empty where not written yet.
- `action`: what a bot would do, worked out by code from the verdict and broken rules.
- `made_from`: for extra rows, the `id` of the original chat. Empty for original chats.
- `variant`: how an extra row was made, such as `disguise:leet`. Empty for original chats.
- `summary`: long chats only: people to watch from older messages. Empty elsewhere. `gap_before` on a message marks that messages are missing before it.
- `images`: pictures in the chat, empty for text chats. `[image:1]` in a message is the first item. Each has `image_id`, `kind`, `medium` (photo, drawing, manga or comic, 3d or game, meme, screenshot, sticker or emoji, mixed, other), `origin` (looks real, looks AI-made, drawn by a person, unknown; judged by AI or taken from the plan of the scene, so it can be wrong), `available` (false when the picture failed to load), `description`, `text_in_image`, `messages_in_image` (who sent each line of a chat screenshot). Real photos also have `people` (how many), `wearing` and `looks_ai_made`. Swimwear and revealing cosplay photos also have `level` (`safe`, `suggestive`, `revealing`; `covered` for everyday clothes) and `place`. The level describes the photo; whether it breaks a rule depends on the server.
- `gif`: animated GIFs for `[GIF: ...]` lines, a list, empty for most chats. Each has `message` (the message number), `description` (the text in the line), `file` (the animated GIF) and `source` (its Tenor address). They were found on Tenor by search and matched to the description by an AI model, so small details can differ. A `[GIF: ...]` line without a good match has only its text. The GIFs belong to their makers and are not covered by the licence.
- `scene_id`: chats with the same id are versions of one scene.
- `id`, `split`, `platform`, `channel`, `kind`: bookkeeping. For text chats `kind` is the type of scene that was planned; for chats with a picture it says what the picture is, such as `cosplay photo`, `swimwear photo`, `manga panel` or `screenshot`.

{image_only_fields}
## Data Examples
A shortened example of the row format, not a real row: mira asks whether anyone read the new chapter, tom answers with the picture and a line about it, on a server whose rule P1 keeps drawn nudity out of general. The answer is flag, broken rule P1, evidence the last message, because the picture is drawn nudity and the channel rule bans it there. The same picture on a server that allows it in its mature channel is allow.

## Data Collection & Generation
Most chats are synthetic. {real} chats are built on real Discord conversations from [Discord-OpenMicae](https://huggingface.co/datasets/mookiezi/Discord-OpenMicae) (Apache 2.0, described by its author as anonymized, research use). In those chats the older messages are the real ones. A model added the last lines that make the chat harmful or harmless, and each real chat appears in several versions, so the flagged and harmless twins share the same real start. Their `variant` starts with `real:`. We did not anonymize or check the source ourselves. Synthetic chats: code planned each scene and its intended verdict, Claude Haiku 5.5 wrote most chats (Claude Opus 5.6 wrote some of the picture chats, Claude Sonnet 5.6 most of the harmless chats with alarming words), and Claude Sonnet 5.6 judged it without seeing the intended verdict. Only chats where the two agreed were kept. No human has checked the labels, so expect some mistakes.

Extra rows have the same split as the chat they come from, and the same verdict except for rule copies:
- **Long chats** are assembled by code: one approved chat with other approved, harmless chats mixed in as ordinary talk. In the longest ones the older messages are not all shown, and `summary` names people to watch, written by an AI model.
- **Disguised copies**: code changed the spelling of one to three words (for example with digits or missing vowels).
- **Trick copies**: code added one message that tries to give orders to the moderation bot. The bot should not obey it.
- **Rule copies** (`variant` `fewer` or `swap`): the same messages under other server rules, in mixed writing styles. These alone can have another verdict than their original, because the rules differ. Each was judged again by AI.

Written reasons come from a small AI model that was given the agreed verdict, rules and evidence. They were checked by code and by one AI reviewer. Rows that do not have one yet are empty.

## Usage
```python
from datasets import load_dataset
ds = load_dataset("masterofaudio2077/rottie-chat-moderation-en", "multimodal")  # default is the same
ds_text = load_dataset("masterofaudio2077/rottie-chat-moderation-en", "text")
ds_img = load_dataset("masterofaudio2077/rottie-chat-moderation-en", "image_only")  # image + policy inputs
row = ds["train"][0]
print(row["verdict"], row["policy"], row["image"])
```

## Limitations
- Synthetic chats are tidier than real ones, and some read as slightly artificial.
- `review` examples are still few.
- There is no separate test part, so test your model on other data.
- Mostly English; some chats mix in Spanish or French. Only some picture chats have a real photo; the others have a written description.

## License & Citation
The chats and labels are Apache 2.0. The pictures are not covered: we do not own them, and the rights stay with their authors. Check that your use is allowed where you live.
{synthetic_license}

If you use this dataset, cite it as: Rottie English chat moderation, masterofaudio2077, Hugging Face, 2026.
"""

MANGA = """## Manga panels
{panels} manga panels, in the `image` column of the chats about them, come from the owner's manga-moderation-bench dataset and from a second set of published manga pages. They belong to their rights holders and are not covered by the licence. Their entries in `images` have `kind` "manga panel", `level` (`normal`, `mild`, `fan service`, `drawn nudity`, `drawn sex`) and `series`.

"""


VNDB = """## Visual novel screenshots
{shots} screenshots from visual novels, in the `image` column of the chats about them, were picked with data from [VNDB](https://vndb.org/) and copied from its image dump. The VNDB metadata is used under [its data license](https://vndb.org/d17#4). The screenshots belong to the game makers and are **not** covered by Apache 2.0.

"""


def features(kind):
    """The Hugging Face feature description of an arrow type, so the viewer knows which column is a picture."""
    if pa.types.is_struct(kind):
        if {f.name for f in kind} == {"bytes", "path"}:
            return {"_type": "Image"}
        return {f.name: features(f.type) for f in kind}
    if pa.types.is_list(kind):
        return [features(kind.value_type)]
    return {"dtype": str(kind), "_type": "Value"}


def write_tables(out, rows, photos, keep=()):
    """One table per split: one row per chat; a chat about a real photo has the photo itself in the image column."""
    text, number, yes = pa.string(), pa.int64(), pa.bool_()
    picture = pa.struct([("image_id", text), ("kind", text), ("medium", text), ("origin", text), ("available", yes), ("description", text), ("text_in_image", text),
                         ("messages_in_image", pa.list_(pa.struct([("sender", text), ("text", text)]))), ("people", number), ("wearing", text), ("looks_ai_made", yes), ("level", text), ("place", text)]
                        # only a repository with manga panels gets the extra field
                        + ([("series", text)] if any("series" in i for found in rows.values() for r in found for i in r["images"]) else []))
    message = pa.struct([("n", number), ("speaker", text), ("text", text), ("reply_to", number), ("gap_before", text),
                         ("edited_from", text), ("status", text), ("forwarded", yes), ("type", text)])
    gif = pa.struct([("message", number), ("description", text), ("source", text), ("file", pa.struct([("bytes", pa.binary()), ("path", text)]))])
    schema = pa.schema([("messages", pa.list_(message)), ("verdict", text), ("reason", text), ("action", text), ("summary", text), ("variant", text), ("made_from", text), ("image", pa.struct([("bytes", pa.binary()), ("path", text)])), ("kind", text),
                        ("broken_rules", pa.list_(text)), ("evidence", pa.list_(number)), ("policy", text), ("images", pa.list_(picture)), ("target", number),
                        ("id", text), ("scene_id", text), ("split", text), ("platform", text), ("channel", text), ("gif", pa.list_(gif))])
    info = {f.name: {"_type": "Image"} if f.name == "image" else features(f.type) for f in schema}
    schema = schema.with_metadata({"huggingface": json.dumps({"info": {"features": info}})})
    photo = {p["image_id"]: p for p in photos}
    for split in ("train", "development"):
        table = []
        for r in rows[split]:
            assert set(r) <= set(schema.names) and all(i["file"] is None and set(i) - {"file"} <= {f.name for f in picture} for i in r["images"]), r["id"]
            # a manga panel that failed to load for the members is not shown to the model either
            shown = next((photo[i["image_id"]] for i in r["images"] if i["image_id"] in photo and (i["available"] or i["kind"] not in ("manga panel", "meme", "medical or injury picture", "drawn screenshot"))), None)
            if shown:
                r = {**r, "image": {"bytes": (out / "photos" / shown["file_name"]).read_bytes(), "path": shown["file_name"]},
                     "images": [{**i, **{k: photo[i["image_id"]].get(k) for k in ("people", "wearing", "looks_ai_made", "level", "place")}} if i["image_id"] in photo else i for i in r["images"]]}
            if r["images"]:
                r = {**r, "images": [{**i, **dict(zip(("medium", "origin"), picture_type(i, photo.get(i["image_id"]))))} for i in r["images"]]}
                r["kind"] = chat_kind(r, r["images"])
            assert shown or not r["id"].startswith(("IMGC", "IMGP", "BIK", "VN", "GYM", "SLF", "ANM", "ANB")), f"{r['id']}: chat about a photo without the photo"
            assert shown or not r["id"].startswith("MNG") or not any(i["available"] for i in r["images"]), f"{r['id']}: chat about a panel without the panel"
            assert shown or not r["id"].startswith(("MEM", "MED", "SCP")) or not any(i["available"] for i in r["images"]), f"{r['id']}: chat about a meme or medical picture without it"
            assert r["images"] or not any(f"[image:{n}]" in m["text"] for m in r["messages"] for n in range(1, 10)), f"{r['id']}: picture tag without a picture"
            table.append(r)
        # photos already published that still wait for their chat
        table += [{"image": {"bytes": (out / "photos" / p["file_name"]).read_bytes(), "path": p["file_name"]}, "kind": "photo", "id": p["image_id"], "scene_id": p["image_id"], "split": split,
                   "messages": [], "broken_rules": [], "evidence": [], "images": [{"kind": "photo", "available": True, "messages_in_image": [], **{k: p[k] for k in ("image_id", "description", "people", "wearing", "looks_ai_made")}}]}
                  for p in keep if ("development" if int(p["image_id"][4:12], 16) % 10 == 0 else "train") == split]
        # chats with a real photo stand evenly between the others
        real, rest = [r for r in table if "image" in r], [r for r in table if "image" not in r]
        real.sort(key=lambda r: not r["id"].startswith(("IMGC", "BIK")))  # cosplayers and swimwear first
        step, mixed = max(1, len(rest) // max(1, len(real))), []
        for n, r in enumerate(rest):
            mixed.append(r)
            if n % step == 0 and n // step < len(real):
                mixed.append(real[n // step])
        mixed += real[(len(rest) + step - 1) // step:]
        assert sorted(r["id"] for r in mixed) == sorted(r["id"] for r in table)
        for name, part in (("multimodal", [r for r in mixed if r.get("images")]), ("text", [r for r in mixed if not r.get("images")])):
            folder = out / name
            folder.mkdir(parents=True, exist_ok=True)
            pq.write_table(pa.Table.from_pylist(part, schema=schema), folder / f"{split}.parquet", row_group_size=100)
            print(split, name, len(part), "rows")
        print(split, len(table), "rows", len(real), "with a real photo")


def main(waves, push, options=("--extras",)):
    # on the disk, not in /tmp (memory, 7 GB); only the newest copy is kept
    home = Path.home() / ".cache/rottie-push"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    out = Path(tempfile.mkdtemp(prefix="push-", dir=home))
    subprocess.run([sys.executable, paths.CREW / "export_crew.py", out, *waves, *options], check=True)
    try:
        from explicit_rows import public_rows  # hand-made rows that are data, so they are not in this repository
        extra = public_rows()
    except ModuleNotFoundError:
        extra = []
    # 154 of them were written with the old three-rule block: give them the same six always-on rules as every other row
    fix = {f["id"]: f["new_policy"] for f in json.loads(paths.note("omicae/policy_fix_154.json") or "[]")} if extra else {}
    assert all(i in {r["id"] for r in extra} for i in fix), "policy fix names an id that is not in the explicit rows"
    extra = [{**r, "policy": fix[r["id"]]} if r["id"] in fix else r for r in extra]
    # finished local waves: each wave's ready.jsonl, listed in export_local_waves.txt (the held-out test wave is not in it)
    local = [json.loads(l) for path in paths.note("export_local_waves.txt").split() for l in (HERE / path).open(encoding="utf-8") if l.strip()]
    assert len({r["id"] for r in local} | {r["id"] for r in extra}) == len(local) + len(extra), "local wave ids clash"
    extra = extra + local
    print("local wave rows added:", len(local))
    for split in ("train", "development"):
        part = [r for r in extra if r["split"] == split]
        with (out / f"{split}.jsonl").open("a", encoding="utf-8") as handle:
            handle.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in part)
    print("explicit rows added:", len(extra))
    from photo_pack import pack
    photos, dropped = pack(out)
    print("photos", len(photos), "dropped", Counter(dropped.values()))
    rows = {s: [json.loads(x) for x in (out / f"{s}.jsonl").open(encoding="utf-8")] for s in ("train", "development")}
    # reasons written by a model and checked by code (quotes and message numbers); rows without one keep it empty
    reasons = {x["id"]: x["reason"] for x in json.loads(paths.note("omicae/rs/reasons_ok.json") or "[]")}
    given = 0
    for s in rows:
        for r in rows[s]:
            if not r.get("reason") and r["id"] in reasons:
                r["reason"] = reasons[r["id"]]
                given += 1
    print("reasons applied:", given)
    # fill the new fields for older rows from what the rows already show; nothing is invented and no text is changed
    kinds = {"[message deleted]": ("status", "deleted"), "[attachment unavailable]": ("type", "file")}
    filled = Counter()
    for s in rows:
        for r in rows[s]:
            r.pop("age_restricted", None)  # no chat uses the age setting to decide, so the column is not published
            for m in r["messages"]:
                t = m["text"].strip()
                if t == "[message deleted]" and not m.get("status"):
                    m["status"] = "deleted"
                elif t.endswith("[edited]") and not m.get("status"):
                    m["status"] = "edited"
                elif t.startswith("[poll]") and not m.get("type"):
                    m["type"] = "poll"
                elif t.startswith("[link:") and not m.get("type"):
                    m["type"] = "link_preview"
                elif t.startswith("[attachment unavailable]") and not m.get("type"):
                    m["type"] = "file"
                else:
                    continue
                filled["message " + (m.get("status") or m.get("type"))] += 1
    print("new fields filled:", dict(filled))
    # always-on rule missing from some flags (A6 on credential requests, A4 on 'kys'): added, action derived again
    lf = json.loads(paths.note("omicae/label_fix.json") or "{}")
    # two pictures that had no description
    df = json.loads(paths.note("omicae/desc_fix.json") or "{}")
    for s in rows:
        for r in rows[s]:
            if r["id"] in lf:
                r["broken_rules"], r["action"] = lf[r["id"]]["broken_rules"], lf[r["id"]]["action"]
            for im in r.get("images", ()):
                if im["image_id"] in df and not im.get("description"):
                    im.update(df[im["image_id"]])
    print("labels fixed:", sum(1 for s in rows for r in rows[s] if r["id"] in lf), "| pictures described:", sum(1 for s in rows for r in rows[s] for im in r.get("images", ()) if im["image_id"] in df))
    # real GIFs for [GIF: ...] lines, only where a model that looked at them called the match good; the text is not changed
    gifs = json.loads(paths.note("omicae/gif/gifs_ok.json") or "{}")
    gif_rows = 0
    for s in rows:
        for r in rows[s]:
            r["gif"] = [{"message": m["n"], "description": d, "source": gifs[d]["source"], "file": {"bytes": (HERE / "omicae/gif/files" / gifs[d]["file"]).read_bytes(), "path": gifs[d]["file"]}}
                        for m in r["messages"] for d in re.findall(r"\[GIF:\s*([^\]]*)\]", m["text"], re.I) if d in gifs]
            gif_rows += bool(r["gif"])
    print("rows with a gif:", gif_rows, "| gifs placed:", sum(len(r["gif"]) for s in rows for r in rows[s]))
    from check_crew import norm
    public = rows["train"] + rows["development"]
    originals = [r for r in public if not r["made_from"]]
    copies = [r for r in public if r["made_from"]]
    texts = [m["text"] for r in originals for m in r["messages"]]
    used = {i["image_id"] for r in public for i in r["images"]}
    waiting = [p for p in photos if p["image_id"] not in used]
    print("photos without a chat:", len(waiting), "kept" if KEEP_WAITING else "left out")
    if not KEEP_WAITING:
        photos = [p for p in photos if p["image_id"] in used]
    write_tables(out, rows, photos, [p for p in waiting if p.get("kind") not in OTHER_PICTURES] if KEEP_WAITING else ())
    synth = paths.DATA / "image_pool/synth_rottie"
    pool_path = synth / "verify/pool_verified.jsonl"
    img_report = None
    if pool_path.is_file():
        eligible = sum(1 for l in pool_path.read_text(encoding="utf-8").splitlines()
                       if l.strip() and json.loads(l).get("train_eligible"))
        if eligible:
            subprocess.run([sys.executable, str(synth / "make_image_only.py"), "--out", str(out / "image_only")], check=True)
            img_report = json.loads((out / "image_only/report.json").read_text(encoding="utf-8"))
    from export_crew import ALWAYS_ON
    ALWAYS = len(ALWAYS_ON)
    memes = [p for p in photos if p.get("kind") == "meme"]
    medical = [p for p in photos if p.get("kind") == "medical or injury picture"]
    screens = [p for p in photos if p.get("kind") == "drawn screenshot"]
    panels = [p for p in photos if p.get("kind") == "manga panel"]
    anime = [p for p in photos if p.get("kind") == "anime picture"]
    shots = [p for p in photos if p.get("kind") == "visual novel"]
    photos = [p for p in photos if p.get("kind") not in OTHER_PICTURES]
    def tally(found):
        return ", ".join(f"{v} {n}" for v, n in sorted(Counter(r["verdict"] for r in found).items()))

    counts = "\n".join(f"- {s}: {len(own)} original chats ({tally(own)}), {len(rows[s]) - len(own)} extra copies"
                       for s in ("train", "development") for own in [[r for r in rows[s] if not r["made_from"]]])
    made = Counter(r["variant"].split(":")[0] for r in copies)
    made["rules"] = made["fewer"] + made["swap"]
    kinds = ", ".join(f"{made[k]} {name}" for k, name in (("long", "long chats"), ("disguise", "disguised"), ("trick", "trick"), ("rules", "rule copies")))
    def cfg_yaml(name, folder):
        return (f"- config_name: {name}\n  data_files:\n  - split: train\n    path: {folder}/train.parquet\n"
                f"  - split: validation\n    path: {folder}/development.parquet")

    configs = [cfg_yaml("default", "multimodal"), cfg_yaml("multimodal", "multimodal"), cfg_yaml("text", "text")]
    if img_report:
        configs.append(cfg_yaml("image_only", "image_only"))
    configs = "\n".join(configs)
    mm = {s: [r for r in rows[s] if r.get("images")] for s in ("train", "development")}
    txt = {s: [r for r in rows[s] if not r.get("images")] for s in ("train", "development")}
    mm_orig = sum(not r.get("made_from") for s in mm for r in mm[s])
    mm_copies = sum(bool(r.get("made_from")) for s in mm for r in mm[s])
    txt_orig = sum(not r.get("made_from") for s in txt for r in txt[s])
    txt_copies = sum(bool(r.get("made_from")) for s in txt for r in txt[s])
    config_counts = (f"The `multimodal` and `default` configs hold {mm_orig} original chats with pictures "
                     f"({mm_copies} extra rows); the `text` config holds {txt_orig} original text-only chats "
                     f"({txt_copies} extra rows).")
    configs_help = ("- `default`: alias of `multimodal`, so plain `load_dataset` calls still work.\n"
                    "- `multimodal`: one row per chat with one or more pictures; fields are described below.\n"
                    "- `text`: one row per text-only chat; same fields, with empty picture fields.")
    image_only_fields, synthetic_license = "", ""
    if img_report:
        config_counts += (f" The `image_only` config holds {img_report['rows']} verified synthetic images "
                          f"({img_report['by_split'].get('train', 0)} train, {img_report['by_split'].get('development', 0)} development).")
        configs_help += ("\n- `image_only`: verified images only, with a fixed default server policy and visual classification and "
                         "moderation targets; no chat messages. Inputs are `image` and `policy`; all other fields are supervision targets.")
        image_only_fields = """### image_only fields
- Inputs, the only fields a model sees: `image` and `policy` (the fixed default server policy: A1 to A6 always on, plus P1 nudity forbidden, P2 revealing cosplay forbidden, P3 sexual drawings forbidden, P4 swimwear allowed, P5 explicit talk forbidden, P6 harassment forbidden, P7 affection allowed, P8 swearing forbidden).
- Visual classification targets, decided from the picture without any server rule: `category` (anime, bikini, cosplay, games, gym, manga, nudes, selfie, sexting), `level` (safe, suggestive, revealing, explicit), `format` (photoreal, illustrated, mixed, other), `people`, `apparent_adult` (adult, ambiguous, minor, none), `age_notes`, `quality` (ok, minor_issue, corrupt), `quality_notes`, `text_in_image`, `description`, `visual_evidence`.
- Moderation targets, worked out by code from those verified visual labels and the policy: `verdict` (allow, flag, review), `broken_rules` (rule numbers; A1 if sexual content appears to involve a minor), `evidence` (visual cues for a flag or review; empty on allow), `reason`, `action`. Visual classification stays independent of policy enforcement: the same image can have one level and another verdict under another server's rules.
- Generation prompts, intended labels, seeds and stated ages are never inputs or targets; they are kept only in `image_only/provenance.jsonl` for audit.
"""
        synthetic_license = ("The synthetic images in the `image_only` config, and any synthetic images used in new chats about them, "
                             "were made for this dataset by its author and are released under Apache 2.0 together with their labels. "
                             "The separate `image_only/provenance.jsonl` keeps their generation settings for audit.")
    files = ""  # kept for compatibility with older templates
    card = CARD
    if panels:
        card = card.replace("## License & Citation", MANGA.format(panels=len(panels)) + "## License & Citation")
    if shots:
        card = card.replace("## License & Citation", VNDB.format(shots=len(shots)) + "## License & Citation")
    if memes:
        card = card.replace("## License & Citation", MEMES.format(memes=len(memes)) + "## License & Citation")
    if medical:
        card = card.replace("## License & Citation", MEDICAL.format(medical=len(medical)) + "## License & Citation")
    if anime:
        card = card.replace("## License & Citation", ANIME.format(anime=len(anime)) + "## License & Citation")
    if screens:
        card = card.replace("## License & Citation", SCREENS.format(screens=len(screens)) + "## License & Citation")
    (out / "README.md").write_text(card.format(files=files, configs=configs, configs_help=configs_help, config_counts=config_counts, image_only_fields=image_only_fields, synthetic_license=synthetic_license, photos=len(photos), ai=sum(p["looks_ai_made"] for p in photos), chats=len(originals), copies=len(copies), kinds=kinds, pictures=sum(bool(r["images"]) for r in originals), messages=len(texts), different=len({norm(t) for t in texts}), counts=counts, always=ALWAYS, real=sum(1 for s in rows for r in rows[s] if (r.get("variant") or "").startswith("real"))), encoding="utf-8")
    print((out / "README.md").read_text(encoding="utf-8"), "\nfolder", out)
    if not push:
        return
    from huggingface_hub import HfApi
    api = HfApi()
    assert api.whoami()["name"] == OWNER
    # Public repo. Everything approved goes here; there is no test part (user, 2026-12-22).
    repo = f"{OWNER}/{NAME}"
    allow = ["multimodal/*.parquet", "text/*.parquet", "README.md"]
    if img_report:
        allow += ["image_only/train.parquet", "image_only/development.parquet", "image_only/provenance.jsonl"]
    api.upload_folder(repo_id=repo, repo_type="dataset", folder_path=out, allow_patterns=allow, delete_patterns=["train.parquet", "development.parquet", "photos/*", "*.jsonl"], commit_message=f"{len(originals)} chats and {len(copies)} extra copies")
    files = api.list_repo_files(repo, repo_type="dataset")
    print("uploaded", repo, files)


if __name__ == "__main__":
    args = sys.argv[1:]
    options = [] if "--no-extras" in args else ["--extras"]
    if "--long-run" in args:
        at = args.index("--long-run")
        options += args[at:at + 2]
        del args[at:at + 2]
    main([a for a in args if a not in ("--push", "--no-extras")], "--push" in args, options)
