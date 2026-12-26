"""Import pinned text data into a resumable SQLite checkpoint and split JSONL files.

source_rules.SOURCES maps source names to repo, sha, files, columns, quota and
pick. quota maps source labels to positive item counts or fractional shares
of --per-source, allocated by largest remainder. pick receives selected
columns and a stable source row number. It returns None, a hard-drop marker
{"blocked": True}, or an item with turns, source_id (opaque non-PII string),
source_label, and a boolean strict_minor_check.
Keep these rules fixed for the lifetime of a checkpoint. The first floor(N/20)
items by seeded hash rank across the completed import are reserved for test.
"""

import argparse
import hashlib
import ipaddress
import json
import os
import random
import re
import sqlite3
from contextlib import closing
from fcntl import LOCK_EX, LOCK_NB, flock
from fractions import Fraction
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory


from server_policy import server_policy


MASKS = (
    (r"(?i)\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[email]"),
    (r"(?i)(?:\b[a-z][a-z0-9+.-]*://|\bwww\.)[^\s<>]+", "[url]"),
    (r"(?i)\b(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?::\d+)?(?:/[^\s<>]*)?(?![\w@])", "[url]"),
)
IP = re.compile(r"(?<![\w:])(?:\d{1,3}(?:\.\d{1,3}){3}|[\da-fA-F:.]*:[\da-fA-F:.]*:[\da-fA-F:.]*)(?![\w:])")
PHONE = re.compile(r"(?<!\w)\+?(?:\(\d{1,4}\)|\d)[\d .()-]{5,}\d(?!\w)")
HANDLE = re.compile(r"(?<!\w)@[\w][\w.-]*")


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def digest(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def mask(text):
    def ip(match):
        candidate = match[0].rstrip(".")
        try:
            ipaddress.ip_address(candidate)
        except ValueError:
            return match[0]
        return "[ip]" + match[0][len(candidate):]

    for pattern, replacement in MASKS:
        text = re.sub(pattern, replacement, text)
    text = IP.sub(ip, text)
    text = PHONE.sub(lambda m: "[phone]" if sum(c.isdigit() for c in m[0]) >= 7 else m[0], text)
    return HANDLE.sub("[handle]", text)


def clean_turns(turns, labels="ABC"):
    """labels names the speakers in order of appearance. A chat with more speakers than labels is dropped."""
    if not 1 <= len(turns) <= 160:
        return None
    speakers = {}
    cleaned = []
    for turn in turns:
        speaker = turn["speaker"]
        text = mask(turn["text"]).strip()
        if not 1 <= len(text.encode("utf-8")) <= 12000:
            return None
        if speaker not in speakers:
            if len(speakers) == len(labels):
                return None
            speakers[speaker] = labels[len(speakers)]
        cleaned.append({"id": f"t{len(cleaned) + 1}", "speaker": speakers[speaker], "text": text})
    return cleaned if sum(len(turn["text"].encode("utf-8")) + 50 for turn in cleaned) <= 16000 else None


def fetch(repo, sha, file, directory):
    from huggingface_hub import hf_hub_download

    assert re.fullmatch(r"[a-f0-9]{40}", sha), sha
    assert Path(file).suffix in {".csv", ".parquet"}, file
    relative = Path(file)
    assert not relative.is_absolute() and ".." not in relative.parts, file
    return Path(hf_hub_download(repo, file, repo_type="dataset", revision=sha, local_dir=directory))


NESTED_COLUMNS = {
    "conversation": ("role", "content"),
    "raw_convo": ("role", "content"),
    "openai_moderation": ("categories", "category_scores"),
}


def check_arrow_type(pa, dtype, location, children=None):
    types = pa.types
    if (types.is_list(dtype) or types.is_large_list(dtype) or types.is_fixed_size_list(dtype)
            or types.is_list_view(dtype) or types.is_large_list_view(dtype)):
        check_arrow_type(pa, dtype.value_type, location, children)
    elif types.is_struct(dtype):
        fields = dtype if children is None else (dtype.field(name) for name in children)
        for field in fields:
            check_arrow_type(pa, field.type, f"{location}.{field.name}")
    elif children is not None or not (
        types.is_string(dtype) or types.is_large_string(dtype) or types.is_string_view(dtype)
        or types.is_integer(dtype) or types.is_floating(dtype) or types.is_decimal(dtype)
        or types.is_boolean(dtype)
    ):
        raise ValueError(f"{location} has unsupported Arrow type {dtype}")


def text_rows(path, columns):
    import pyarrow as pa

    if path.suffix == ".parquet":
        from pyarrow.parquet import ParquetFile

        with ParquetFile(path) as parquet:
            physical_paths = parquet.reader.column_paths
            projection = []
            schema = parquet.schema_arrow
            for column in columns:
                children = NESTED_COLUMNS.get(column)
                check_arrow_type(pa, schema.field(column).type, f"{path.name}: {column}", children)
                if children is None:
                    projection.append(column)
                    continue
                for child in children:
                    matches = [
                        ".".join(parts) for parts in physical_paths
                        if parts[:2] == [column, child]
                        or (parts[:2] == [column, "list"] and parts[2:3] in (["item"], ["element"])
                            and parts[3:4] == [child])
                    ]
                    if not matches:
                        raise ValueError(f"{path.name}: cannot project {column}.{child}")
                    projection.extend(matches)
            for batch in parquet.iter_batches(columns=projection, batch_size=512):
                yield from batch.to_pylist()
    else:
        assert path.suffix == ".csv", path
        from pyarrow.csv import ConvertOptions, open_csv

        with open_csv(path, convert_options=ConvertOptions(
            include_columns=columns, column_types={name: pa.string() for name in columns},
        )) as reader:
            for batch in reader:
                yield from batch.to_pylist()


def write_jsonl(path, rows, *, exclusive=False):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            for row in rows:
                stream.write((dump(row) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            if exclusive:
                os.link(temporary, path)
            else:
                temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def quota_counts(quota, per_source):
    assert quota
    if all(type(n) is int and n > 0 for n in quota.values()):
        return quota
    assert type(per_source) is int and per_source > 0, "Fractional quotas require --per-source"
    shares = {label: Fraction(str(value)) for label, value in quota.items()}
    assert sum(shares.values()) == 1 and min(shares.values()) > 0, "Shares must be positive and sum to 1"
    targets = {label: value * per_source for label, value in shares.items()}
    counts = {label: int(value) for label, value in targets.items()}
    remainder_order = sorted(shares, key=lambda label: (counts[label] - targets[label], label))
    for label in remainder_order[:per_source - sum(counts.values())]:
        counts[label] += 1
    return counts


def import_sources(sources, state, output, *, seed, per_source=None, download=fetch, read=text_rows):
    config = {name: {k: v for k, v in spec.items() if k != "pick"} for name, spec in sources.items()}
    for spec in config.values():
        spec["quota"] = quota_counts(spec["quota"], per_source)
        assert re.fullmatch(r"[a-f0-9]{40}", spec["sha"])
        assert spec["columns"] and spec["files"]
        for file in spec["files"]:
            assert Path(file).suffix in {".csv", ".parquet"}, file
            assert not Path(file).is_absolute() and ".." not in Path(file).parts, file

    output.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    names = sorted(sources)
    rng.shuffle(names)
    with (state.open("a+b") as lock, closing(sqlite3.connect(state)) as db,
          TemporaryDirectory(prefix="real-sources-") as directory):
        flock(lock, LOCK_EX | LOCK_NB)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS progress (
                source TEXT, file TEXT, offset INTEGER, hits INTEGER, done INTEGER,
                PRIMARY KEY (source, file)
            );
            CREATE TABLE IF NOT EXISTS items (
                id TEXT UNIQUE, source TEXT, label TEXT, holdout_rank TEXT, item TEXT
            );
        """)
        signature = digest([3, seed, config])
        with db:
            db.execute("INSERT OR IGNORE INTO config VALUES (1, ?)", (signature,))
        assert db.execute("SELECT value FROM config").fetchone()[0] == signature, "Checkpoint config changed"

        for name in names:
            spec = sources[name]
            quota = config[name]["quota"]
            counts = dict(db.execute("SELECT label, COUNT(*) FROM items WHERE source=? GROUP BY label", (name,)))
            files = sorted(set(spec["files"]))
            file_indices = {file: index for index, file in enumerate(files)}
            rng.shuffle(files)
            for file in files:
                if all(counts.get(label, 0) == limit for label, limit in quota.items()):
                    break
                key = (name, file)
                offset, hits, done = db.execute(
                    "SELECT offset, hits, done FROM progress WHERE source=? AND file=?", key
                ).fetchone() or (0, 0, 0)
                if done:
                    continue
                with TemporaryDirectory(dir=directory) as fresh:
                    path = download(spec["repo"], spec["sha"], file, Path(fresh))
                    for index, row in enumerate(read(path, list(spec["columns"])), 1):
                        if index <= offset:
                            continue
                        # Interleave shard positions so IDs are stable across scan orders.
                        row["_row"] = (index - 1) * len(files) + file_indices[file] + 1
                        picked = spec["pick"](row)
                        with db:
                            if picked is not None and picked.get("blocked") is True:
                                hits += 1
                            elif picked is not None:
                                strict = picked.get("strict_minor_check")
                                if type(strict) is not bool:
                                    raise ValueError(
                                        f"{name}: {file} row {index}: pick() must return boolean strict_minor_check"
                                    )
                                label = picked["source_label"]
                                assert label in quota, label
                                if counts.get(label, 0) < quota[label] and (turns := clean_turns(picked["turns"])):
                                    item_id = digest(turns)
                                    rank = digest([seed, item_id])
                                    item = {
                                        "id": item_id, "source": name, "source_id": picked["source_id"],
                                        "source_label": label, "real": True, "strict_minor_check": strict,
                                        "conversation": {"id": item_id,
                                                         "target_turn": turns[-1]["id"], "turns": turns},
                                    }
                                    assert isinstance(item["source_id"], str) and item["source_id"]
                                    added = db.execute("INSERT OR IGNORE INTO items VALUES (?, ?, ?, ?, ?)",
                                                       (item_id, name, label, rank, dump(item))).rowcount
                                    counts[label] = counts.get(label, 0) + added
                            offset = index
                            db.execute("INSERT OR REPLACE INTO progress VALUES (?, ?, ?, ?, 0)",
                                       (*key, offset, hits))
                        if all(counts.get(label, 0) == limit for label, limit in quota.items()):
                            break
                with db:
                    db.execute("INSERT OR REPLACE INTO progress VALUES (?, ?, ?, ?, 1)", (*key, offset, hits))

            shortfalls = [
                f"{label}: {counts.get(label, 0)} of {limit}"
                for label, limit in quota.items() if counts.get(label, 0) < limit
            ]
            if shortfalls:
                raise ValueError(f"{name} exhausted its files with unmet quotas ({', '.join(shortfalls)})")

        db.execute("""
            CREATE TEMP TABLE holdout AS
            SELECT id FROM items ORDER BY holdout_rank, id LIMIT (SELECT COUNT(*) / 20 FROM items)
        """)
        for split, membership in (("train", "IS NULL"), ("test", "IS NOT NULL")):
            # membership is a constant from the tuple above, so the f-string cannot carry user input.
            records = db.execute(f"""
                SELECT item, holdout_rank FROM items LEFT JOIN holdout USING (id)
                WHERE holdout.id {membership} ORDER BY items.rowid
            """)  # nosec B608
            def split_records():
                for item, rank in records:
                    case = json.loads(item)
                    case["split"] = split
                    case["conversation"]["policy"] = server_policy(rank, split=split)
                    yield case
            write_jsonl(output / f"{split}.jsonl", split_records())
        hits = dict.fromkeys(names, 0)
        hits.update(db.execute("SELECT source, SUM(hits) FROM progress GROUP BY source"))
        counts = {name: dict(db.execute(
            "SELECT label, COUNT(*) FROM items WHERE source=? GROUP BY label", (name,)
        )) for name in names}
        return {"blocked": hits, "counts": counts}


def main():
    from source_rules import SOURCES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--per-source", type=int, help="Total items per source for fractional quotas")
    args = parser.parse_args()
    print(dump(import_sources(SOURCES, args.state, args.output,
                              seed=args.seed, per_source=args.per_source)))


if __name__ == "__main__":
    main()
