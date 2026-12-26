"""Embed the versioned pipeline files in the runnable notebook."""

import argparse
import base64
import io
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g4", action="store_true", help="Refresh rottie_english_g4.ipynb")
    g4 = parser.parse_args().g4
    entries = [
        path for path in ROOT.glob("*.py")
        if path.name != Path(__file__).name and (g4 or not path.name.startswith("g4_"))
    ] + [ROOT / name for name in (
        "run_g4_smoke.sh", "bundle_project.sh", "DATASET_CARD.md", "l4/writer_tune.py",
        "l4/label_cases.py", "l4/label_tune.py", "l4/run_label_tune.sh",
    )]
    if g4:
        entries.extend(ROOT / name for name in ("l4/batch_pilot.py", "l4/preflight.py"))
    if (ROOT / "l4/label_prompts.py").exists():
        entries.append(ROOT / "l4/label_prompts.py")
    for folder, pattern in (
        ("configs", "*.json"), ("configs", "*.sha256"), ("prompts", "*.txt"),
        ("schemas", "*.json"), ("tests/fixtures", "*.jsonl"),  # never data_gold or data_test: they are private
    ):
        entries.extend((ROOT / folder).glob(pattern))
    archive = io.BytesIO()
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as output:
        for path in sorted(entries):
            entry = ZipInfo(path.relative_to(ROOT).as_posix())
            output.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED)
    encoded = base64.b64encode(archive.getvalue()).decode("ascii")
    path = ROOT / ("rottie_english_g4.ipynb" if g4 else "english_conversation_moderation.ipynb")
    notebook = json.loads(path.read_text(encoding="utf-8"))
    for cell in notebook["cells"]:
        code = "".join(cell.get("source", []))
        if cell.get("cell_type") != "code" or "# Begin embedded project\n" not in code:
            continue
        block = (
            "# Begin embedded project\n"
            f"project_bundle = {encoded!r}\n"
            "if stage != \"setup\" and not (project_dir / \"generate_pilot.py\").is_file():\n"
            "    from base64 import b64decode\n"
            "    from io import BytesIO\n"
            "    from zipfile import ZipFile\n"
            "    project_dir.mkdir(parents=True, exist_ok=True)\n"
            "    with ZipFile(BytesIO(b64decode(project_bundle))) as archive:\n"
            "        archive.extractall(project_dir)\n"
            "# End embedded project\n"
        )
        if g4:
            block = ("# Begin embedded project\n"
                     f"project_bundle = {encoded!r}\n"
                     "# End embedded project\n")
        before, remainder = code.split("# Begin embedded project\n", 1)
        _, after = remainder.split("# End embedded project\n", 1)
        code = before + block + after
        cell["source"] = code.splitlines(keepends=True)
        break
    else:
        raise ValueError("Notebook stage cell is missing")
    if not g4:
        offline = notebook["cells"][1]["source"]
        offline = [line for line in offline if not line.startswith("offline_bundle = ")]
        notebook["cells"][1]["source"] = [f"offline_bundle = {encoded!r}\n", *offline]
    for cell in notebook["cells"]:
        if cell.get("cell_type") == "markdown":
            cell["source"] = [line.replace(
                "Make the project folder and a persistent run directory available to the kernel.",
                "Make a persistent run directory available to the kernel. The notebook unpacks its embedded project on the first pipeline run.",
            ) for line in cell["source"]]
    path.write_text(json.dumps(notebook, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
