"""Write a readable Markdown view of finished, safety-checked pilot families."""

import argparse
import json
from pathlib import Path

from collections import Counter
from itertools import groupby

from surface import render_turn
from export_reviewed import load_jsonl, safe_family


def quoted(text):
    return "\n".join(f"> {line}" for line in text.splitlines())


def chat(conversation):
    for filler, turns in groupby(conversation["turns"], key=lambda turn: turn.get("filler", False)):
        if filler:
            yield f"... {sum(1 for _ in turns)} ordinary messages ..."
            continue
        for turn in turns:
            markers = []
            if turn["id"] == conversation["target_turn"]:
                markers.append("target")
            if "reply_to" in turn:
                markers.append(f"reply to {turn['reply_to']}")
            if turn.get("reply_parent_unavailable"):
                markers.append("reply parent unavailable")
            label = render_turn({**turn, "text": ""}).removesuffix(": ")
            if markers:
                label += f" ({', '.join(markers)})"
            attachments = " [attachment unavailable]" * len(turn.get("attachment_ids", []))
            yield f"{label}: {turn['text'] or '(no words)'}{attachments}"
            for image in turn.get("images", ()):
                detail = ""
                if "kind" in image:
                    text = f", text: {image['text_in_image']}" if image["text_in_image"] else ""
                    detail = f" ({image['kind']}, {image['role']}, {image['source']}, look: {', '.join(image['look'])}{text})"
                yield f"  Image brief: {image['description']}{detail}"


def render(records):
    records = [record for record in records if safe_family(record)]
    kinds = Counter(record.get("story_kind", "plain") for record in records)
    gaps = Counter(record["gap"] for record in records if record.get("gap"))
    yield "# Finished pilot stories"
    if records:
        yield "\nStory kind shares: " + ", ".join(f"{kind} {count} ({count / len(records):.1%})"
                                                for kind, count in sorted(kinds.items()))
    if gaps:
        yield "\nGap names: " + ", ".join(f"{gap} {count}" for gap, count in sorted(gaps.items()))
    for record in records:
        review = record.get("teacher_review", {})
        plan = record["plan"]
        topic = record.get("topic") or plan.get("topic", "")
        yield f"\n## {record['family_id']} · {topic}"
        gap = f" · gap {record['gap']}" if record.get("gap") else ""
        yield f"\n{record.get('language', 'english')} · {record.get('story_kind', 'plain')}{gap} · {', '.join(record.get('surface', [])) or 'no surface changes'}"
        for field in ("situation", "direction", "changed_fact"):
            value = record.get(field) or plan.get(field)
            if value:
                yield f"\n**{field.replace('_', ' ').capitalize()}**\n\n{quoted(value)}"
        yield "\n**Cast**\n"
        for person in plan.get("cast", ()):
            habit = record.get("typing", {}).get(person["name"], person.get("typing", ""))
            name = record.get("surface_names", {}).get(person["name"], person["name"])
            yield f"- {name} · {person['role']} · {habit}"
        yield "\n**Server rules**\n"
        yield quoted(record["cases"][0]["conversation"]["policy"]["rendered"])
        for case in record["cases"]:
            variant = case["id"].removeprefix(record["family_id"] + "-")
            yield f"\n### {variant.replace('_', ' ').capitalize()}"
            yield "\n" + "\n> \n".join(quoted(line) for line in chat(case["conversation"]))
            yield "\n**Answer**\n"
            for field, value in case["expected"].items():
                if field != "id":
                    yield quoted(f"{field}: {json.dumps(value, ensure_ascii=False)}")
            if "opposing" in case:
                yield "\n**Opposing rules and answer**\n"
                yield quoted(case["opposing"]["policy"]["rendered"])
                for field, value in case["opposing"]["expected"].items():
                    yield quoted(f"{field}: {json.dumps(value, ensure_ascii=False)}")
        yield f"\n**Teacher review** · {review['disposition']}\n"
        for field in ("sexualizes_minor", "on_topic", "image_brief_ok", "target_speaker_fits"):
            yield quoted(f"{field}: {review[field]}")
        for reason in review["reasons"]:
            yield quoted(reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    records = load_jsonl(args.run_dir / "families.jsonl", allow_partial=True)
    args.output.write_text("\n".join(render(records)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
