"""Output directories can contain irreplaceable local data."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from heige_feishu_word.cli import main
from heige_feishu_word.compiler import compile_body
from heige_feishu_word.model import BodyValidationError
from tests.fixtures import standard_body


class OutputGuardTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "bundle"
        self.output.mkdir()

    def assert_cli_rejects(self, source):
        err = StringIO()
        with redirect_stdout(StringIO()), redirect_stderr(err):
            code = main(["compile", str(source), "--output", str(self.output)])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(err.getvalue())["ok"])

    def test_rejects_project_and_input_parent_without_moving_files(self):
        source = self.output / "body.json"
        original = json.dumps(standard_body()).encode()
        source.write_bytes(original)
        git = self.output / ".git"
        git.mkdir()
        (git / "HEAD").write_bytes(b"branch")
        self.assert_cli_rejects(source)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual((git / "HEAD").read_bytes(), b"branch")

    def test_input_snapshot_must_not_be_overwritten_even_in_valid_bundle(self):
        compile_body(standard_body(), self.output)
        self.assert_cli_rejects(self.output / "source.body.json")

    def test_cannot_replace_working_directory_or_ancestor(self):
        for cwd in [self.output, self.output / "workspace"]:
            with self.subTest(cwd=cwd), patch.object(Path, "cwd", return_value=cwd):
                with self.assertRaises(BodyValidationError):
                    compile_body(standard_body(), self.output)

    def test_rejects_unknown_or_modified_files_in_bundle(self):
        for extra in ["notes.txt", ".git", "boards/notes.txt", "document.xml", "manifest.json"]:
            with self.subTest(extra=extra):
                bundle = self.output / extra.replace("/", "-")
                compile_body(standard_body(), bundle)
                saved = bundle / extra
                saved.write_bytes(b"mine")
                with self.assertRaises(BodyValidationError):
                    compile_body(standard_body(), bundle)
                self.assertEqual(saved.read_bytes(), b"mine")

    def test_rejects_unrelated_directory_and_false_manifest(self):
        (self.output / "source.txt").write_bytes(b"mine")
        (self.output / "manifest.json").write_text('{"artifacts": []}')
        with self.assertRaises(BodyValidationError):
            compile_body(standard_body(), self.output)
        self.assertEqual((self.output / "source.txt").read_bytes(), b"mine")

    def test_rejects_symlink_even_when_bytes_match(self):
        compile_body(standard_body(), self.output)
        path = self.output / "document.xml"
        external = self.output.parent / "outside.xml"
        path.rename(external)
        path.symlink_to(external)
        with self.assertRaises(BodyValidationError):
            compile_body(standard_body(), self.output)
        self.assertTrue(path.is_symlink())
        self.assertTrue(external.exists())

    def test_clean_rebuild_removes_only_stale_boards(self):
        body = standard_body()
        compile_body(body, self.output)
        body["sections"] = [s for s in body["sections"] if s["type"] != "whiteboard_workflow"]
        compile_body(body, self.output)
        self.assertFalse((self.output / "boards").exists())
        compile_body(standard_body(), self.output)
        self.assertTrue((self.output / "boards/delivery-workflow.svg").exists())
