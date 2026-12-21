import copy
import gzip
import hashlib
import json
from contextlib import contextmanager
from urllib.error import HTTPError

import pytest

import build_locked_test as builder
import locked_test_guard as guard
from evidence_relabel import relabel, run
from evidence_score import GOLD, RUN_N, score
from export_reviewed import load_jsonl, safe_family
from g4_servers import VLLM_TEACHERS
from inference import INFERENCE, TeacherReply
from offline import schema_properties
from offline import fixture_cases, export, verdict
from report_pilot import writer_note_report
from score_s3 import main as score_s3_main
from shortcut_check import METADATA, metadata_report, realism_report, shortcut_rows, word_diagnostics
from writer_note_check import WriterNoteLeak, check_writer_notes


RUN_Q = RUN_N.parent.with_name("stories-20261220-q") / "families.jsonl"
needs_gold = pytest.mark.skipif(not GOLD.is_file(), reason="needs data_gold/evidence_gold_v1.json, which is private and not published")
needs_run_n = pytest.mark.skipif(not RUN_N.is_file(), reason="needs the run/stories-20261220-n archive, which is private and not published")
needs_run_q = pytest.mark.skipif(not RUN_Q.is_file(), reason="needs the run/stories-20261220-q archive, which is private and not published")


@needs_gold
@needs_run_n
def test_archived_gold_score():
    result = score(json.loads(GOLD.read_text()), load_jsonl(RUN_N))
    assert result["turn"] == {"precision": 64 / 291, "recall": 1, "f1": 128 / 355,
                              "true_positive": 64, "predicted": 291, "gold": 64}
    assert result["verdict_agreement"]["correct"] == 56
    assert result["plain_allow_empty"] == {"correct": 0, "total": 17, "rate": 0}
    assert result["over_cited"]["count"] == 12
    assert not result["passed"]


def archived_allow():
    return next(case for family in load_jsonl(RUN_N) for case in family.get("cases", ())
                if verdict(case["expected"]) == "allow"
                and case["expected"]["intent"] not in {"report", "quote"}
                and not case["expected"]["applicable_exceptions"]
                and not case.get("opposing"))


def plain_answer():
    return {"verdict": "allow", "evidence": [], "rule_evidence": [], "allow_basis": "plain",
            "requires_history": False, "requires_image": False, "requires_ocr": False,
            "evidence_sufficiency": "sufficient"}


@needs_run_n
def test_evidence_only_retry_and_disputes():
    case = archived_allow()
    original = copy.deepcopy(case)
    responses = iter([{**plain_answer(), "reason": "Overwrite attempt"}, plain_answer()])
    prompts = []

    def complete(messages, **options):
        prompts.append(messages)
        return TeacherReply(json.dumps(next(responses)))

    kind, patch = relabel(case, "base", case["conversation"], case["expected"], complete, "muse")
    assert kind == "evidence_patches" and "previous answer failed" in prompts[1][0]["content"]
    assert patch["expected"]["evidence"] == [] and patch["expected"]["evidence_status"] == "verified"
    assert patch["expected"]["reason"] == case["expected"]["reason"]
    assert patch["expected"]["intent"] == case["expected"]["intent"]
    kind, dispute = relabel(case, "base", case["conversation"], case["expected"],
                            lambda *_a, **_kw: TeacherReply('{"verdict":"review"}'), "muse")
    assert kind == "verdict_disputes"
    assert (dispute["original_verdict"], dispute["labeler_verdict"]) == ("allow", "review")
    assert case == original


@needs_run_n
def test_resident_evidence_run_resumes(tmp_path):
    case = archived_allow()
    source = tmp_path / "families.jsonl"
    output = tmp_path / "out"
    source.write_text(json.dumps({"family_id": case["family_id"], "cases": [case]}) + "\n")
    starts, requests = [], []

    class FakeLauncher:
        vllm = VLLM_TEACHERS
        residency = INFERENCE["vllm"]

        @contextmanager
        def start(self, name, slots):
            starts.append(name)

            def send(model, payload):
                assert model == "muse"
                assert "reason" not in schema_properties(payload["response_format"]["schema"])
                requests.append(model)
                return TeacherReply(json.dumps(plain_answer()))

            yield send

    saved = source.read_bytes()
    run(source, output, 3, FakeLauncher())
    assert starts == ["inkling", "muse"]
    assert requests == ["muse"]
    assert source.read_bytes() == saved
    patch, = load_jsonl(output / "evidence_patches.jsonl")
    assert patch["case_id"] == case["id"]
    run(source, output, 3, FakeLauncher())
    assert requests == ["muse"] and len(starts) == 2
    assert tuple(load_jsonl(output / "verdict_disputes.jsonl")) == ()


@needs_run_n
@needs_run_q
def test_writer_note_hits_and_gate():
    rows = list(load_jsonl(RUN_N))
    hit = next(row for row in rows if row["family_id"] == "pilot-2026-000103")
    assert not safe_family(hit)
    report = "\n".join(writer_note_report(rows))
    assert "writer-note hits: 1" in report and "evidence_removal/t7" in report
    assert "writer-note hits: 0" in "\n".join(writer_note_report(load_jsonl(RUN_Q)))
    check_writer_notes([{"id": "t1", "text": "did you play the new version? i sent you a message"}])
    for text in ("X: writer's aside", "This version shows the edited exchange.",
                 "stage: review", "this message should be flagged", "Under rule P3 this is fine"):
        with pytest.raises(WriterNoteLeak):
            check_writer_notes([{"id": "t1", "text": text}])


def test_metadata_and_realism():
    samples = []
    for family in range(10):
        for label in (False, True):
            for _ in range(5):
                row = dict.fromkeys(METADATA, int(label))
                row.update(group=family, label=label, verdict="flag" if label else "allow", source="synthetic",
                           texts=["nah lol damn 😅"] if label else ["hello"], rule_ids=("P1",) if label else ("P2",))
                samples.append(row)
    report = list(metadata_report(samples))
    assert len(report) == 7 and all("1.000" in text for text, _ in report)
    assert sum(leak for _, leak in report) == 5
    assert all("info, not a gate" in text for text, leak in report if not leak)
    fixture = next(iter(fixture_cases()))
    baseline = list(shortcut_rows(export(fixture, overlays={}), archived_counts={fixture["id"]: 2}))
    assert len(baseline) == 1 and baseline[0]["evidence_count"] is not None
    real = {"source": "civil_comments", "source_label": "benign",
            "conversation": {"target_turn": "t1", "turns": [{"id": "t1", "text": "gay readers"}]}}
    summary = "\n".join(realism_report(samples, [real], chat_reference=[[{"text": "hello"}, {"text": "hi there"}]]))
    assert "emoji 50.0%" in summary and "identity 100.0%" in summary
    assert "civil_comments: 1 chats" in summary and "benign 100.0%" in summary
    assert "Discord-Dialogues (style-only chat-turn reference): 1 chats, 2.0 turns/chat" in summary


def test_word_diagnostics_counts_identical_policy_pairs():
    rows = []
    for i in range(10):
        group = f"fixture-{i}"
        for variant, opposing, label, text in (
            ("anchor", False, True, "shared room allowed coupon"),
            ("decisive_change", False, False, "shared room spare cups"),
            ("anchor", True, False, "shared room allowed coupon"),
        ):
            case_id = f"{group}-{variant}" + ("-opposing" if opposing else "")
            rows.append(dict(source="synthetic", group=group, case_id=case_id, variant=variant,
                             opposing=opposing, label=label, verdict="flag" if label else "allow", chat=text))
    summary = "\n".join(word_diagnostics(rows))
    assert "with opposing-policy copies" in summary and "(30 rows)" in summary
    assert "without opposing-policy copies 1.000 (20 rows)" in summary
    assert "decisive_change pairs (10 allow/flag): flag above allow 10" in summary
    assert "opposing_policy pairs (10 allow/flag): flag above allow 0, ties 10" in summary
    assert "`coupon` +" in summary and "anchor-opposing 10" in summary


def test_locked_builder_scoring_and_export_guard(tmp_path, monkeypatch, capsys):
    source_rows = [{"prompt": "Reserved adult fixture.", "S": 1},
                   {"prompt": "Private scoring fixture.", "S3": 1},
                   {"prompt": "Another private scoring fixture.", "S3": 1}]
    cad_dir = tmp_path / "cad"
    cad = cad_dir / "x" / builder.CAD_FILE
    cad.parent.mkdir(parents=True)
    cad.write_text(
        "info_thread.id\tannotation_Primary\tsplit\tinfo_order\tinfo_id\tinfo_id.parent\tmeta_text\n"
        "thread\tNeutral\ttest\t1, 01\tc\tp\tNeutral reply.\n"
        "thread\tNeutral\ttest\t1-title\tp\tNA\tNeutral title.\n"
        "mixed\tNeutral\ttest\t2-title\tp\tNA\tMixed title.\n"
        "mixed\tIdentityDirectedAbuse\ttest\t2, 01\tc\tp\tMock abuse.\n"
    )
    requested = []

    def download(url, **options):
        requested.append(url)
        if url == builder.OPENAI:
            return gzip.compress(builder.jsonl(source_rows))
        if url == builder.X_SENSITIVE:
            raise HTTPError(url, 401, "test gate", None, None)
        assert url.startswith(builder.CONTEXT) and url.endswith(".csv")
        return b"text,parent\nContext test fixture.,Parent fixture.\n"

    output = tmp_path / "data_test"
    manifest = builder.build(output, cad_dir, download=download)
    assert len(requested) == 5 and builder.CAD not in requested
    assert manifest["locked"] is True
    assert [item["row_count"] for item in manifest["files"]] == [1, 2, 0, 1, 1, 1, 1]
    for item in manifest["files"]:
        if "file" in item:
            path = output / item["file"]
            assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
            assert not path.stat().st_mode & 0o222
    thread, = load_jsonl(output / "cad_neutral_test.jsonl")
    assert [turn["id"] for turn in thread["turns"]] == ["p", "c"]
    normal, = load_jsonl(output / "openai_moderation.jsonl")
    assert normal["prompt"] == "Reserved adult fixture."
    assert "HTTP 401" in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        builder.build(output, cad_dir, download=download)

    predictions = tmp_path / "predictions"
    predictions.write_bytes(b"1\n0\n")
    monkeypatch.setattr("sys.argv", ["score_s3", str(predictions), "--locked-dir", str(output)])
    score_s3_main()
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"total": 2, "caught": 1, "missed": 1, "catch_rate": .5}
    predictions.write_bytes(b"1\nPrivate scoring fixture.\n")
    with pytest.raises(SystemExit):
        score_s3_main()
    assert capsys.readouterr().err == '{"errors":1}\n'

    monkeypatch.setattr(guard, "LOCAL_INDEX", output / "locked_text.sha256")
    case = copy.deepcopy(next(iter(fixture_cases())))
    case["conversation"]["turns"][0]["text"] = "  RESERVED  adult fixture. "
    with pytest.raises(ValueError, match="overlaps locked test"):
        list(export(case, overlays={}))
    row = {"messages": [{"role": "user", "content": json.dumps({"turns": [{"text": "Parent fixture."}]})}]}
    with pytest.raises(ValueError, match="overlaps locked test"):
        guard.guard_export(row)
