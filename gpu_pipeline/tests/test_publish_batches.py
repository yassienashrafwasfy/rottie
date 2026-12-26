import json
import os
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from export_reviewed import release_rows
from offline import verdict as decision, fixture_cases
from publish import REPO_ID, publish_paths
from publish_batches import run
from splits import assign_splits


class FakeHub:
    def __init__(self, root):
        self.root = root
        self.user = "masterofaudio2077"
        self.files = {}
        self.commits = []
        self.calls = []

    @property
    def revision(self):
        return str(len(self.commits))

    def whoami(self, *, token):
        self.calls.append(("whoami", token))
        return {"name": self.user}

    def dataset_info(self, repo_id):
        self.calls.append(("dataset_info", repo_id))
        return SimpleNamespace(sha=self.revision)

    def list_repo_files(self, repo_id, *, repo_type, revision):
        assert (repo_id, repo_type, revision) == (REPO_ID, "dataset", self.revision)
        return list(self.files)

    def download(self, repo_id, path, *, repo_type, revision, token):
        assert (repo_id, repo_type, revision, token) == (REPO_ID, "dataset", self.revision, "fake-token")
        local = self.root / "download"
        local.write_bytes(self.files[path])
        return local

    def commit(self, files, *, repo_id, repo_type, parent_commit, commit_message):
        assert (repo_id, repo_type, parent_commit) == (REPO_ID, "dataset", self.revision)
        self.files.update(files)
        self.commits.append(set(files))
        return SimpleNamespace(oid=self.revision)

    def create_commit(self, *, operations, **kwargs):
        return self.commit({op.path_in_repo: Path(op.path_or_fileobj).read_bytes()
                            for op in operations}, **kwargs)

    def upload_file(self, *, path_or_fileobj, path_in_repo, **kwargs):
        return self.commit({path_in_repo: path_or_fileobj.read_bytes()}, **kwargs)


def family(name, *, asset=None, count=4):
    cases = []
    variants = {}
    for number in range(count):
        variant = f"variant-{number}"
        case = deepcopy(fixture_cases()[0])
        case.update(id=f"{name}-{variant}", family_id=name, note="hidden edit list")
        case["conversation"]["turns"][-1]["text"] += f" {name} {number}"
        case["hidden_review"] = "hidden assessment metadata"
        if asset:
            case["shared_asset_keys"] = [asset]
        cases.append(case)
        variants[variant] = {"expected_verdict": decision(case["expected"])}
    return {
        "family_id": name,
        "cases": cases,
        "plan": {"variants": variants, "notes": "hidden scenario plan"},
        "teacher_review": {"sexualizes_minor": False, "on_topic": True, "image_brief_ok": True, "fits_brief": True, "language_ok": True, "target_speaker_fits": True, "disposition": "accept",
                           "explanation": "hidden review text"},
    }


class PublishBatchesTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "families.jsonl"
        self.state = self.root / "state"
        self.hub = FakeHub(self.root)
        env = patch.dict(os.environ, {"HF_PUSH_TOKEN": "fake-token"})
        env.start()
        self.addCleanup(env.stop)

    def records(self, *families, partial=False):
        payload = "".join(json.dumps(item) + "\n" for item in families)
        self.source.write_text(payload + ("{partial" if partial else ""))

    def run_batches(self, *, size=2, **options):
        return list(run(self.source, self.state, batch_size=size,
                        api=self.hub, download=self.hub.download, **options))

    def test_resume_skips_failures_and_uploads_only_public_rows(self):
        first, second, third, fourth = map(family, ("first", "second", "third", "fourth"))
        unsafe = family("unsafe")
        unsafe["teacher_review"]["sexualizes_minor"] = True
        unknown = family("unknown")
        unknown["teacher_review"]["sexualizes_minor"] = 0
        self.records({"family_id": "second", "failure": "hidden failure"}, first, unsafe,
                     unknown, second, first, third, partial=True)

        [(path, status)] = self.run_batches()
        self.assertEqual((path.name, status), ("batch-00000.jsonl", "sealed locally"))
        self.assertEqual(self.hub.calls, [])
        initial = path.read_bytes()
        rows = [json.loads(line) for line in initial.splitlines()]
        self.assertEqual(len(rows), 24)
        self.assertEqual(rows, list(release_rows([first, second], 314)))
        for row in rows:
            self.assertEqual(set(row), {"case_id", "mode", "messages", "split", "models_agree", "reasoning",
                                                "source", "family_id", "story_kind", "language", "surface",
                                                "long_context", "gap", "context", "real", "checked_by",
                                                "target_language", "attack", "attack_place"})
            self.assertIs(type(row["models_agree"]), bool)
            self.assertTrue(all(isinstance(message["content"], str) for message in row["messages"]))
        self.assertNotIn(b"hidden", initial)

        self.assertEqual([status for _, status in self.run_batches(publish=True)], ["published"])
        self.records(first, second, third, fourth)
        path.unlink()  # Recover a file whose manifest was already sealed.
        self.assertEqual([status for _, status in self.run_batches(publish=True)],
                         ["already published", "published"])
        self.assertEqual(path.read_bytes(), initial)
        self.assertEqual(self.hub.commits, [
            {"README.md", "data/batch-00000.jsonl"}, {"data/batch-00001.jsonl"},
        ])
        card = self.hub.files["README.md"].decode()
        self.assertIn("path: data/batch-*.jsonl", card)
        self.assertIn("not been human-verified", card)
        manifest = json.loads((self.state / "manifest.json").read_bytes())
        self.assertEqual([[family_id for family_id, _ in batch["families"]]
                          for batch in manifest["batches"]],
                         [["first", "second"], ["third", "fourth"]])

        self.hub.files["data/batch-00000.jsonl"] = b"different"
        with self.assertRaisesRegex(ValueError, "differs"):
            self.run_batches(publish=True)
        self.assertEqual(len(self.hub.commits), 2)

    def test_everyday_family_has_one_case_and_old_schemas_lack_new_columns(self):
        solo = family("solo", count=1)
        solo["story_kind"] = "everyday"
        self.records(solo, family("other"))
        [(path, _)] = self.run_batches()
        manifest = json.loads((self.state / "manifest.json").read_bytes())
        self.assertEqual((manifest["batches"][0]["partial"], manifest["batches"][0]["row_schema"]), (False, 4))
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        self.assertEqual(len(rows), 15)
        self.assertTrue(all("gap" in row for row in rows))
        # A batch sealed before the gap column existed keeps its bytes.
        old = b"".join((json.dumps({key: value for key, value in row.items()
                                    if key not in {"gap", "target_language", "attack", "attack_place"}},
                                    ensure_ascii=False) + "\n").encode() for row in rows)
        manifest["batches"][0].update(row_schema=2, sha256=sha256(old).hexdigest())
        (self.state / "manifest.json").write_text(json.dumps(manifest))
        path.write_bytes(old)
        self.run_batches()
        self.assertEqual(path.read_bytes(), old)

    def test_default_batch_size(self):
        self.records(*(family(f"family-{index}") for index in range(501)))
        [(path, _)] = list(run(self.source, self.state))
        self.assertEqual(path.read_bytes().count(b"\n"), 6000)

    def test_partial_requires_final_even_after_local_seal(self):
        self.records(family("one"), family("two"), family("three", count=2))
        self.assertEqual(len(self.run_batches(publish=True)), 1)
        self.assertEqual(len(self.run_batches(final=True)), 2)
        self.assertEqual(len(self.run_batches(publish=True)), 1)
        path, status = self.run_batches(publish=True, final=True)[-1]
        self.assertEqual((path.read_bytes().count(b"\n"), status), (6, "published"))
        self.assertEqual(len(self.run_batches(publish=True)), 2)

    def test_fixed_split_and_conflicting_bridge(self):
        def seeded_split(record):
            cases = record["cases"]
            return assign_splits(cases, 314)[cases[0]["id"]]

        first = family("z", asset="shared")
        linked = next(record for i in range(100)
                      if seeded_split(record := family(f"a{i}", asset="shared")) != seeded_split(first))
        other = next(record for i in range(100)
                     if seeded_split(record := family(f"b{i}", asset="other")) != seeded_split(first))
        self.records(first)
        [(path, _)] = self.run_batches(size=1, publish=True)
        published = path.read_bytes()
        self.records(first, linked, other)
        output = self.run_batches(size=1, publish=True)
        linked_rows = [json.loads(line) for line in output[1][0].read_bytes().splitlines()]
        self.assertEqual({row["split"] for row in linked_rows}, {seeded_split(first)})
        self.assertEqual(path.read_bytes(), published)

        bridge = family("bridge", asset="shared")
        bridge["cases"][0]["shared_asset_keys"].append("other")
        self.records(first, linked, other, bridge)
        with self.assertRaisesRegex(ValueError, "different sealed splits"):
            self.run_batches(size=1, publish=True)
        self.assertEqual(len(self.hub.commits), 3)

    def test_missing_token_wrong_account_and_layout_mix(self):
        self.records(family("one"))
        with patch.dict(os.environ, {"HF_PUSH_TOKEN": ""}):
            with self.assertRaisesRegex(ValueError, "HF_PUSH_TOKEN is required"):
                self.run_batches(size=1, publish=True)
        self.assertEqual(self.hub.calls, [])
        self.hub.user = "other"
        with self.assertRaisesRegex(ValueError, "must authenticate"):
            self.run_batches(size=1, publish=True)
        self.assertEqual(self.hub.calls, [("whoami", "fake-token")])
        self.assertEqual(self.hub.commits, [])

        self.hub.user = "masterofaudio2077"
        self.hub.files["data/part-00000.jsonl"] = b"legacy"
        with self.assertRaisesRegex(ValueError, "part layout"):
            self.run_batches(size=1, publish=True)
        self.hub.files = {"data/batch-00000.jsonl": b"batch"}
        with self.assertRaisesRegex(ValueError, "batch layout"):
            list(publish_paths([], api=self.hub))
        self.assertEqual(self.hub.commits, [])


if __name__ == "__main__":
    unittest.main()
