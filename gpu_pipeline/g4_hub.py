"""Hub-only resume and idempotent upload, isolated in a token-bearing process."""

import json
import re
import sys
from pathlib import Path

from offline import MODES
from publish import CARD, authenticated_hub, remote_layout, upload_data


BATCH_PATH = re.compile(r"data/batch-(\d{5,})\.jsonl")


def main(action, repo, path):
    api, download = authenticated_hub()
    assert not api.dataset_info(repo).private, "Dataset must be public"
    revision, remote = remote_layout(api, repo, "part")
    if action == "upload":
        images = path.with_name(f"pending_images-{path.name}")
        upload_data(api, download, repo, revision, remote, path,
                    card=CARD if path.name == "batch-00000.jsonl" else None,
                    images=images if images.exists() else None)
        return

    assert action == "resume"
    batches = sorted((int(match[1]), name) for name in remote if (match := BATCH_PATH.fullmatch(name)))
    with path.open("w", encoding="utf-8") as output:
        output.write(json.dumps(batches[-1][0] + 1 if batches else 0) + "\n")
        companions = [name for name in sorted(remote) if name.startswith("data/pending_images-batch-")]
        for name in [*(name for _, name in batches), *companions]:
            source = Path(download(repo, name, repo_type="dataset", revision=revision))
            with source.open(encoding="utf-8") as rows:
                for line in rows:
                    row = json.loads(line)
                    assert row["mode"] in MODES and "reasoning" in row, "Published rows must use a supported export format"
                    output.write(json.dumps([row["case_id"], row["split"],
                                             row["messages"][1]["content"]]) + "\n")


if __name__ == "__main__":
    try:
        action, repo, filename = sys.argv[1:]
        main(action, repo, Path(filename))
    except Exception as error:
        # Never emit request headers, URLs, exception bodies or credentials.
        print(f"Hub operation failed ({type(error).__name__})", file=sys.stderr)
        sys.exit(1)
