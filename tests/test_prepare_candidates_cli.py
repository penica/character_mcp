#!/usr/bin/env python3
"""Disposable standard-library tests; never exercise live project paths."""

from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import prepare_candidates as tool


SCRIPT = Path(tool.__file__).resolve()


def payload(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(contents)
    return path


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


class PreparationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cwd = self.root / "arbitrary operator cwd"
        self.cwd.mkdir()
        self.release = self.root / "Members" / "Approved unit"
        self.work = self.root / "Working files" / "Project unit"
        self.source = self.release / tool.MANIFEST

    def manifest(self, names, version="v1.1", wardrobe=False):
        rows = []
        for i, n in enumerate(names):
            p = payload(self.release / n, f"published bytes {i}: {n}\n".encode())
            rows.append(
                {
                    "published_filename": n,
                    "sha256": sha(p),
                    "source_candidate_path": "ignored/old.png",
                    **({"release_version": version} if wardrobe else {}),
                }
            )
        approv = (
            {"status": "approved_active"}
            if wardrobe
            else {"approval": {"approval_status": "APPROVED"}}
        )
        doc = {
            "release_version": version,
            "members": rows,
            **approv,
            "derived_overview": {"path": "not a seed.png"},
        }
        payload(self.source, json.dumps(doc).encode())
        return doc

    def args(self, *args):
        return [
            "--release-root",
            str(self.release),
            "--candidates",
            str(self.work),
            *args,
        ]

    def cli(self, *args, error=None):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), *self.args(*args)],
            cwd=self.cwd,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(
            result.returncode, 0 if error is None else 2, (result.stdout, result.stderr)
        )
        if error is not None:
            self.assertIn(error, result.stderr)
        else:
            return json.loads(result.stdout)

    def test_external_release_batch_and_selective_archive(self):
        approved = ["angle-a_v.1.1.png", "angle-b_v1.1.PNG", "custom.glb"]
        self.manifest(approved)
        active_before = {p.name: sha(p) for p in self.release.iterdir()}
        archiving = [
            "prior.png",
            "prior.png.xmp",
            "._prior.png",
            "other.png",
            "other.json",
        ]
        saved = [
            "other.webp",
            "prior.webp",
            "prior.json",
            "notes.md",
            ".hidden.png",
            "._prior.webp",
            "._unrelated.png",
            "_For_Approval/proof.png",
            "folder.png/untouched",
            "sidecar.json",
            "Archive/2001-01-01-00-00/earlier.png",
            "unrelated.glb",
        ]
        ancestor_manifest = payload(
            self.work.parent / tool.MANIFEST, b"unrelated release in parent"
        )
        for n in archiving + saved:
            payload(self.work / n, n.encode())
        flags = ("--map", "custom.glb=phase two_v.1.2.glb", "--archive-ext", ".png")
        self.cli(
            "--map",
            "custom.glb=phase two_v1.2.glb",
            error="must contain exactly the canonical version token v.1.2",
        )
        self.cli(
            "--map",
            "custom.glb=phase two.glb",
            error="must contain exactly the canonical version token v.1.2",
        )
        before = {str(p.relative_to(self.work)) for p in self.work.rglob("*")}
        plan = self.cli(*flags)
        self.assertEqual(plan["status"], "DRY_RUN")
        self.assertEqual(
            {r["filename"] for r in plan["files"]}, set(archiving) - {"other.json"}
        )
        self.assertEqual(
            {str(p.relative_to(self.work)) for p in self.work.rglob("*")}, before
        )
        # other.webp makes other.json ambiguous; exact full-name prior.png.xmp moves anyway.
        t1 = datetime.now(ZoneInfo(tool.ZONE)).strftime(tool.TIMESTAMP)
        result = self.cli(*flags, "--apply")
        t2 = datetime.now(ZoneInfo(tool.ZONE)).strftime(tool.TIMESTAMP)
        self.assertIn(result["timestamp_local"], (t1, t2))
        archive = self.work / result["archive_path"]
        index_path = archive / tool.INDEX
        index = json.loads(index_path.read_bytes())
        self.assertNotIn(str(self.root), index_path.read_text())
        candidates_base = index_path.parents[2]
        release_base = (
            candidates_base / index["release_root_from_candidates"]
        ).resolve()
        self.assertEqual(release_base, self.release)
        self.assertEqual(
            next(r for r in index["files"] if r["filename"] == "._prior.png")[
                "apple_double_for"
            ],
            "prior.png",
        )
        self.assertEqual(sha(index_path), result["archive_index_sha256"])
        self.assertEqual(
            json.loads((archive / tool.COMPLETE).read_bytes()),
            {"archive_index_sha256": sha(index_path)},
        )
        self.assertEqual(
            index["release_manifest_sha256"],
            sha(release_base / index["release_manifest_path"]),
        )
        self.assertEqual(
            {r["seed_filename"] for r in index["seeds"]},
            {"angle-a_v.1.2.png", "angle-b_v.1.2.PNG", "phase two_v.1.2.glb"},
        )
        for r in index["seeds"]:
            self.assertEqual(
                sha(release_base / r["source_path"]),
                sha(candidates_base / r["seed_path"]),
            )
            self.assertEqual(sha(candidates_base / r["seed_path"]), r["sha256"])
        for r in index["files"]:
            self.assertFalse((candidates_base / r["source_path"]).exists())
            self.assertEqual(
                (candidates_base / r["archived_path"]).read_bytes(),
                r["filename"].encode(),
            )
            self.assertEqual(
                sha(candidates_base / r["archived_path"]), r["source_sha256"]
            )
        for n in saved + ["other.json"]:
            self.assertEqual((self.work / n).read_bytes(), n.encode())
        self.assertEqual(
            {p.name: sha(p) for p in self.release.iterdir()}, active_before
        )
        self.assertEqual(ancestor_manifest.read_bytes(), b"unrelated release in parent")
        self.cli(*flags, "--apply", error="seed destination already exists")
        self.assertEqual(list((self.work / "Archive").iterdir()).count(archive), 1)

    def test_single_member_wardrobe_no_clobber_and_escapes(self):
        doc = self.manifest(["reference_v12.19.tiff"], version="v.12.19", wardrobe=True)
        plan = self.cli()
        self.assertEqual(plan["release_version"], "v12.19")
        self.assertEqual(plan["candidate_version"], "v12.20")
        self.assertEqual(plan["seeds"][0]["seed_filename"], "reference_v.12.20.tiff")
        next_name = self.work / "REFERENCE_v.12.20.tiff"
        payload(next_name, b"never overwrite this collision")
        self.cli("--apply", error="seed destination already exists")
        self.assertEqual(next_name.read_bytes(), b"never overwrite this collision")
        self.assertFalse((self.work / "Archive").exists())
        next_name.unlink()
        self.cli(
            "--map",
            "reference_v12.19.tiff=../bad_v.12.20.tiff",
            "--apply",
            error="portable basename",
        )
        p = self.release / "reference_v12.19.tiff"
        prior = self.work / "prior.tiff"
        os.link(p, prior)
        self.cli("--apply", error="overlaps release source")
        prior.unlink()
        prior.symlink_to(p)
        self.cli("--apply", error="regular, non-symlink file")
        prior.unlink()
        payload(prior, b"prior candidate")
        mate = self.work / "._prior.tiff"
        mate.symlink_to(p)
        self.cli("--apply", error="regular, non-symlink file")
        self.assertTrue(mate.is_symlink())
        mate.unlink()
        prior.unlink()
        corrupt = {**doc, "members": [{**doc["members"][0], "sha256": "0" * 64}]}
        self.source.write_text(json.dumps(corrupt))
        self.cli("--apply", error="SHA-256 or size mismatch")
        escaped = {
            **doc,
            "members": [{**doc["members"][0], "published_filename": "../outside.tiff"}],
        }
        self.source.write_text(json.dumps(escaped))
        self.cli("--apply", error="portable basename")
        self.assertFalse((self.work / "Archive").exists())
        self.assertFalse((self.work / tool.LOCK).exists())

    def test_approval_and_immutable_folders(self):
        doc = self.manifest(["item_v1.1.glb"], wardrobe=True)
        doc["approval"] = {"approval_status": "approved_with_limitations"}
        self.source.write_text(json.dumps(doc))
        plan = self.cli("--no-archive")
        self.assertEqual(plan["candidate_version"], "v1.2")
        self.assertEqual(plan["candidate_filename_version"], "v.1.2")
        legitimate = self.work
        for path in (
            "_For_Approval/v1.1",
            "Archive/2001-01-01-00-00",
            "Approved/v1.1/QC",
        ):
            with self.subTest(path=path):
                self.work = legitimate / path
                old = payload(self.work / "prior.glb", b"reviewed bytes")
                self.cli("--apply", error="inside a protected review or archive")
                self.assertEqual(old.read_bytes(), b"reviewed bytes")
        self.work = legitimate
        doc["active"] = False
        self.source.write_text(json.dumps(doc))
        self.cli("--apply", error="explicitly marks the release inactive")

    def test_resume_and_competing_apply(self):
        self.manifest(["first_v1.1.dat", "second_v1.1.dat"], wardrobe=True)
        for n in ("old.dat", "old.dat.json", "leave.dat"):
            payload(self.work / n, n.encode())
        flags = ("--archive-name", "old.dat")
        with tool.apply_lock(self.work):
            self.cli(*flags, "--apply", error="cannot acquire candidate apply lock")
            self.assertFalse((self.work / "Archive").exists())
        original_copy = tool.copy_verified

        def interrupt_at(filename, *flags):
            def fail_copy(src, dst, digest, size):
                if dst.name == filename:
                    raise OSError("fixture interruption")
                original_copy(src, dst, digest, size)

            with (
                patch.object(tool, "copy_verified", side_effect=fail_copy),
                patch("sys.stderr") as stderr,
            ):
                self.assertEqual(tool.main(self.args(*flags, "--apply")), 2)
                self.assertIn("fixture interruption", str(stderr.write.call_args_list))

        interrupt_at("old.dat.json", *flags)
        active = self.work / "Archive" / tool.ACTIVE
        pending = json.loads(active.read_bytes())
        archive = self.work / pending["archive_path"]
        self.assertTrue((archive / "old.dat").exists())
        self.assertTrue((self.work / "old.dat").exists())
        self.assertTrue((self.work / "old.dat.json").exists())
        self.assertFalse((self.work / "first_v.1.2.dat").exists())
        resume = ("--resume", pending["timestamp_local"])
        interrupt_at("second_v.1.2.dat", *resume)
        self.assertTrue((self.work / "first_v.1.2.dat").exists())
        self.assertFalse((self.work / "second_v.1.2.dat").exists())
        self.assertFalse((archive / tool.COMPLETE).exists())
        self.assertEqual(sha(active), sha(archive / tool.INDEX))
        self.assertTrue((archive / "old.dat.json").exists())
        self.assertFalse((self.work / "old.dat").exists())
        self.cli("--apply", error="interrupted batch")
        relocated = self.root / "relocated project"
        relocated.mkdir()
        for path in (self.release.parent, self.work.parent):
            path.rename(relocated / path.name)
        self.release = relocated / self.release.relative_to(self.root)
        self.work = relocated / self.work.relative_to(self.root)
        active, archive = (
            self.work / "Archive" / tool.ACTIVE,
            self.work / pending["archive_path"],
        )
        self.assertTrue(self.cli(*resume)["resuming"])
        conflicting = payload(self.work / "second_v.1.2.dat", b"external conflict")
        self.cli(*resume, "--apply", error="SHA-256 or size mismatch")
        self.assertEqual(conflicting.read_bytes(), b"external conflict")
        conflicting.unlink()
        self.assertEqual(self.cli(*resume, "--apply")["status"], "COMPLETE")
        self.assertFalse(active.exists())
        self.assertTrue((archive / tool.COMPLETE).exists())
        self.assertEqual((self.work / "leave.dat").read_bytes(), b"leave.dat")
        self.assertEqual(
            sha(self.work / "second_v.1.2.dat"), sha(self.release / "second_v1.1.dat")
        )


if __name__ == "__main__":
    unittest.main()
