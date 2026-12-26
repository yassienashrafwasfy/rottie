"""Repo checks that need no packages: private files, personal paths and emails, secret
patterns (also inside the zip embedded in the notebooks), commit emails and JSON that does not parse.

Run it from inside the repo: python ci/check_repo.py
It prints the file, line and rule of a problem, never the text that matched."""

import base64
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

SELF = "ci/check_repo.py"
SKIP_TEXT = {SELF, "gpu_pipeline/configs/locked_test_hashes.sha256"}  # the script holds the patterns; the hash list is 53k hex lines
PRIVATE_PATH = re.compile(
    r"^(run|drafts|data_test|data_gold)/|\.sqlite|\.gguf$|\.token$|credentials[^/]*\.json$"
    r"|(^|/)\.env(\.(?!example$|sample$)[^/]+)?$|(^|/)\.claude/")
HOME_PATH = re.compile(r"/home/[a-z_][a-z0-9_-]*/|/Users/[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\|/mnt/[a-z]/Users/|/tmp/claude")
PERSONAL_EMAIL = re.compile(
    r"[\w.+-]+@(?:gmail|googlemail|outlook|hotmail|live|yahoo|icloud|me|proton|protonmail|aol|gmx|yandex)\.[a-z]{2,}", re.I)
SECRETS = {
    "Hugging Face token": r"\bhf_[A-Za-z0-9]{30,}",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})",
    "AWS access key": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "API key (sk-)": r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "Google API key": r"\bAIza[0-9A-Za-z_-]{35}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "Discord bot token": r"\b[MNO][A-Za-z0-9_-]{23,25}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,38}",
    "Telegram bot token": r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}",
    "Kaggle key": r'"key"\s*:\s*"[0-9a-f]{32}"',
}
RULES = [("absolute home path", HOME_PATH), ("personal email address", PERSONAL_EMAIL),
         *((name, re.compile(pattern)) for name, pattern in SECRETS.items())]
BASE64_RUN = re.compile(r"[A-Za-z0-9+/]{120,}={0,2}")  # embedded zips would give false key hits
NOTEBOOK_ZIP = re.compile(r"'([A-Za-z0-9+/=]{1000,})'")
SAFE_EMAIL = re.compile(r"@users\.noreply\.github\.com$|^noreply@github\.com$")


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def scan_text(label, text, problems):
    for number, line in enumerate(text.splitlines(), 1):
        line = BASE64_RUN.sub("", line)
        for name, pattern in RULES:
            if pattern.search(line):
                problems.append(f"{label}:{number}: {name}")


def scan_notebook(path, problems):
    for cell in json.loads(path.read_text(encoding="utf-8")).get("cells", ()):
        for blob in NOTEBOOK_ZIP.findall("".join(cell.get("source", ()))):
            try:
                archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(blob)))
            except (ValueError, zipfile.BadZipFile):
                continue
            for name in archive.namelist():
                label = f"{path}[embedded zip]:{name}"
                if PRIVATE_PATH.search(name):
                    problems.append(f"{label}: private path inside the notebook bundle")
                elif name not in SKIP_TEXT:
                    scan_text(label, archive.read(name).decode("utf-8", "ignore"), problems)


def check_json(path, problems):
    try:
        if path.suffix == ".jsonl":
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if line.strip():
                    try:
                        json.loads(line)
                    except json.JSONDecodeError as error:
                        problems.append(f"{path}:{number}: does not parse ({error.msg})")
        else:
            json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        problems.append(f"{path}: does not parse ({error})")


def main():
    problems = []
    names = [name for name in git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
             if name and Path(name).is_file()]
    for name in names:
        path = Path(name)
        if PRIVATE_PATH.search(name):
            problems.append(f"{name}: private path is tracked")
        if path.suffix in {".json", ".jsonl", ".ipynb"}:
            check_json(path, problems)
        if name in SKIP_TEXT:
            continue
        if path.suffix == ".ipynb":
            scan_notebook(path, problems)
        try:
            scan_text(name, path.read_text(encoding="utf-8"), problems)
        except UnicodeDecodeError:
            pass  # binary file such as an image
    for line in git("log", "--all", "--no-merges", "--format=%h %ae %ce").splitlines():
        commit, *emails = line.split()
        for email in set(emails):
            if not SAFE_EMAIL.search(email):
                problems.append(f"commit {commit}: author or committer email is not a GitHub noreply address")
    print("\n".join(sorted(set(problems))) if problems else "repo checks passed")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
