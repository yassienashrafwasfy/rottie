"""Verify a complete public release at one immutable Hub revision."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from huggingface_hub import HfApi, hf_hub_download

from assessment_v3 import ANSWER_FIELDS as V3_FIELDS
from offline import ANSWER_FIELDS, MAX_PREFIX_TARGETS, verdict as assessment_verdict
from publish import REPO_ID
from image_story import STORY_KIND
from plan_pilot import pilot_schedule
from shards import SHARD_ROWS


MODE_BITS = {"fast": 1, "standard": 2, "thinking": 4}
VERDICTS = {"allow", "flag", "review"}


def audit_paths(paths, *, target, shard_rows=SHARD_ROWS):
    seen = {}
    by_split = Counter()
    chats = {}
    total = 0
    shard_count = (target + shard_rows - 1) // shard_rows
    if len(paths) != shard_count:
        raise ValueError(f"Expected {shard_count} shards, found {len(paths)}")
    for index, path in enumerate(paths):
        expected_rows = min(shard_rows, target - index * shard_rows)
        count = 0
        with Path(path).open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                case_id, split, mode = row["case_id"], row["split"], row["mode"]
                messages = row["messages"]
                if [message["role"] for message in messages] != ["system", "user", "assistant"]:
                    raise ValueError(f"Unexpected message roles for {case_id}")
                if split not in {"train", "development", "test"}:
                    raise ValueError(f"Unknown split for {case_id}")
                answer = messages[-1]["content"]
                assert "images" not in row
                v3 = row.get("assessment_version") == 3
                if v3:
                    parsed = json.loads(answer)
                    fields = V3_FIELDS + (("consent",) if "consent" in parsed else ())
                    if mode != "standard" or tuple(parsed) != fields:
                        raise ValueError(f"Unexpected v3 answer fields or mode for {case_id}")
                    verdict = assessment_verdict(parsed)
                    chat = row["chat_id"]
                    chat_split, targets = chats.setdefault(chat, (split, set()))
                    if chat_split != split:
                        raise ValueError(f"Prefix split differs within chat {chat}")
                    targets.add(case_id)
                    if len(targets) > MAX_PREFIX_TARGETS:
                        raise ValueError(f"Too many labels for chat {chat}")
                elif mode == "fast":
                    verdict = answer
                else:
                    parsed = json.loads(answer)
                    assert tuple(parsed) == ANSWER_FIELDS
                    verdict = assessment_verdict(parsed)
                if verdict not in VERDICTS or mode not in MODE_BITS:
                    raise ValueError(f"Invalid mode or verdict for {case_id}")
                bit = MODE_BITS[mode]
                conversation = sha256(messages[1]["content"].encode("utf-8")).digest()
                identity = split, verdict, conversation, v3
                known_identity, known_modes = seen.get(case_id, (identity, 0))
                if known_identity != identity or known_modes & bit:
                    raise ValueError(f"Conflicting split, verdict, conversation, or duplicate mode for {case_id}")
                seen[case_id] = identity, known_modes | bit
                by_split[split] += 1
                count += 1
        if count != expected_rows:
            raise ValueError(f"Shard {index} has {count} rows, expected {expected_rows}")
        total += count
    if total != target or any(modes != (MODE_BITS["standard"] if identity[-1] else 7)
                              for identity, modes in seen.values()):
        raise ValueError("Unexpected row total or missing mode")
    return {"rows": total, "cases": len(seen), "shards": shard_count, "rows_by_split": dict(by_split)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=REPO_ID)
    parser.add_argument("--seed", type=int, default=314)
    parser.add_argument("--text-rows", type=int, help="Expected number of rows in a v3 or mixed release")
    parser.add_argument("--pending-image-rows", type=int, default=0, help="Expected pending image rows with --text-rows")
    args = parser.parse_args()
    api = HfApi()
    info = api.dataset_info(args.repo)
    if info.private or info.gated:
        raise ValueError("Expected a public, ungated repo")
    names = sorted(
        name for name in api.list_repo_files(args.repo, revision=info.sha, repo_type="dataset")
        if name.startswith("data/") and name.endswith(".jsonl")
    )
    if args.text_rows is None:
        labels = pending_labels = 0
        for slot in pilot_schedule(args.seed, release=True):
            labels += len(slot["variants"]) + (slot["pair_variant"] is not None)
            if slot["story_kind"] == STORY_KIND:
                pending_labels += len(slot["variants"])
        target = 3 * (labels - pending_labels)
        pending_rows = 3 * pending_labels
    else:
        target, pending_rows = args.text_rows, args.pending_image_rows
        if target < 0 or pending_rows < 0:
            parser.error("Expected row counts cannot be negative")
    expected = [f"data/part-{i:05d}.jsonl" for i in range((target + SHARD_ROWS - 1) // SHARD_ROWS)]
    if pending_rows:
        expected.append("data/pending_images.jsonl")
    expected.sort()
    if names != expected:
        raise ValueError(f"Release is incomplete or has unexpected paths: {len(names)} shards found")
    paths = [Path(hf_hub_download(args.repo, name, revision=info.sha, repo_type="dataset")) for name in names]
    text_paths = [path for path in paths if path.name.startswith("part-")]
    summary = audit_paths(text_paths, target=target)
    if pending_rows:
        pending, = [path for path in paths if path.name == "pending_images.jsonl"]
        with pending.open(encoding="utf-8") as stream:
            count = 0
            for line in stream:
                row = json.loads(line)
                assert row["config"] == "pending_images" and isinstance(row["images"], list)
                count += 1
        assert count == pending_rows
        summary["pending_image_rows"] = count
    print(json.dumps({"repo": args.repo, "revision": info.sha, **summary}, indent=2))


if __name__ == "__main__":
    main()
