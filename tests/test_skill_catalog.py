"""Filesystem acceptance checks for the canonical skill snapshot."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from skill_catalog import MAX_FILE_BYTES, SKILL_FILES, SKILL_NAME, load_catalog


class SkillCatalogTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.root = self.repo / "skills" / SKILL_NAME
        (self.root / "references").mkdir(parents=True)
        for relative in SKILL_FILES:
            (self.root / relative).write_bytes(b"Reference\r\n")
        self.entry_point = self.root / "SKILL.md"
        self.entry_point.write_bytes(
            f"---\r\nname: {SKILL_NAME}\r\ndescription: A workflow\r\n---\r\nBody\r\n".encode()
        )

    def test_pins_every_canonical_markdown_reference(self):
        repo = Path(__file__).resolve().parents[1]
        canonical = repo / "skills" / SKILL_NAME
        _, files = load_catalog(repo)
        expected = {"SKILL.md"} | {
            path.relative_to(canonical).as_posix()
            for path in (canonical / "references").rglob("*.md")
        }
        self.assertEqual({file.path for file in files}, expected)

    def test_snapshot_preserves_raw_bytes_and_only_pinned_paths(self):
        (self.root / "references" / "extra.md").write_text("outside the catalog")
        expected = {relative: (self.root / relative).read_bytes() for relative in SKILL_FILES}
        description, files = load_catalog(self.repo)
        self.entry_point.write_text("changed after load")
        self.assertEqual(description, "A workflow")
        self.assertEqual({file.path: file.data for file in files}, expected)

    def test_rejects_missing_file_and_file_symlink(self):
        reference = self.root / SKILL_FILES[1]
        reference.unlink()
        with self.assertRaises(FileNotFoundError):
            load_catalog(self.repo)
        target = self.repo / "job.md"
        target.write_text("synthetic private data")
        reference.symlink_to(target)
        with self.assertRaises(OSError):
            load_catalog(self.repo)

    def test_rejects_symlinked_reference_directory(self):
        references = self.root / "references"
        outside = references.rename(self.repo / "outside")
        references.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            load_catalog(self.repo)

    def test_rejects_nonregular_and_oversized_files(self):
        reference = self.root / SKILL_FILES[1]
        reference.write_bytes(b"x" * (MAX_FILE_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "must contain"):
            load_catalog(self.repo)
        reference.unlink()
        reference.mkdir()
        with self.assertRaisesRegex(ValueError, "regular file"):
            load_catalog(self.repo)

    def test_rejects_invalid_frontmatter(self):
        for header in (
            "description: Missing name",
            "name: wrong-name\ndescription: Wrong name",
            f"name: {SKILL_NAME}\ndescription: [a, b]",
            f"name: {SKILL_NAME}\ndescription: true",
            f"name: {SKILL_NAME}\ndescription: First\ndescription: Duplicate",
            f"name: {SKILL_NAME}\ndescription: True: a mapping",
            f"name: {SKILL_NAME}\ndescription: {'x' * 1025}",
        ):
            with self.subTest(header=header[:80]):
                self.entry_point.write_text(f"---\n{header}\n---\nBody\n")
                with self.assertRaises(ValueError):
                    load_catalog(self.repo)
