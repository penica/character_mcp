import copy
import errno
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import exchange_transport as transport


class ExchangeTransportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "outbox"
        self.root.mkdir()
        self.transfer_id = "6db06389-9069-4ad0-9e27-96e21e10ddda"
        self.packet = self.root / self.transfer_id
        self.files = {"rear.png": b"rear bytes", "front.png": b""}
        self.manifest = {
            "schema": transport.SCHEMA,
            "transfer_id": self.transfer_id,
            "source_service": "blender",
            "source_build": "fixture",
            "source_workspace": "disposable",
            "destination": {"service": "character", "project_id": "test", "job_id": "example"},
            "artifacts": [
                {"name": name, "size_bytes": len(data), "sha256": transport.digest(data),
                 "role": "beauty", "metadata": {}}
                for name, data in self.files.items()
            ],
            "metadata": {"views": ["rear", "front"], "title": "café"},
        }
        self.receipt = {
            "transfer_id": self.transfer_id,
            "manifest_sha256": transport.digest(transport.canonical(self.manifest)),
        }

    def seal(self):
        return transport.seal_packet(self.root, self.manifest, self.files)

    def read(self, pin=None):
        return transport.read_packet(self.root, self.transfer_id, pin or self.receipt["manifest_sha256"])

    def write_raw(self, raw):
        (self.packet / "files").mkdir(parents=True, exist_ok=True)
        (self.packet / "manifest.json").write_bytes(raw)
        return transport.digest(raw)

    def test_roundtrip_retry_order_and_direction(self):
        self.assertEqual(self.seal(), self.receipt)
        self.assertEqual(self.seal(), self.receipt)
        manifest, files = self.read()
        self.assertEqual(manifest, self.manifest)
        self.assertEqual(files, self.files)
        self.assertEqual(list(files), list(self.files))
        self.assertEqual(list(self.root.iterdir()), [self.packet])
        self.assertEqual((self.packet / "manifest.json").stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.packet.stat().st_mode & 0o777, 0o750)
        reverse_root = self.root.with_name("reverse")
        reverse_root.mkdir()
        self.manifest["source_service"] = "character"
        self.manifest["destination"] = {"service": "blender", "workspace_id": "disposable"}
        with self.assertRaises(FileNotFoundError):
            transport.read_packet(reverse_root, **{
                "transfer_id": self.transfer_id,
                "expected_manifest_sha256": self.receipt["manifest_sha256"],
            })
        reverse = transport.seal_packet(reverse_root, self.manifest, self.files)
        self.assertEqual(transport.read_packet(reverse_root, self.transfer_id,
                                               reverse["manifest_sha256"]), (self.manifest, self.files))
        self.assertEqual(self.read()[0]["source_service"], "blender")

    def test_uses_the_bound_directory_after_a_path_swap(self):
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        saved = self.root.rename(self.root.with_name("original"))
        self.root.mkdir()
        self.assertEqual(transport.seal_packet(fd, self.manifest, self.files), self.receipt)
        self.assertEqual(transport.read_packet(fd, self.transfer_id, self.receipt["manifest_sha256"]),
                         (self.manifest, self.files))
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(list(saved.iterdir()), [saved / self.transfer_id])

    def test_canonical_json(self):
        self.assertEqual(transport.canonical({"z": [True, None], "a": "café"}),
                         '{"a":"café","z":[true,null]}'.encode())
        for value in (float("nan"), float("inf"), {1: "not a JSON key"}, (), "\ud800"):
            with self.subTest(value=value), self.assertRaises(transport.PacketError):
                transport.canonical(value)

    def test_rejects_malicious_manifest_shape_before_payload_read(self):
        raw = transport.canonical(self.manifest)
        candidates = [
            b'{"a":1,"a":1}', b"[" * 1500 + b"]" * 1500, raw + b"\n",
            raw.replace(b'"title":', b'"title":1e999,"other":'),
            raw.replace(b'"title":', b'"views":null,"title":'),
            b'{"a":"\\ud800"}', b"\xff", b"[]",
        ]
        for body in candidates:
            with self.subTest(body=body[:70]), self.assertRaises(transport.PacketError):
                self.read(self.write_raw(body))

        for field, value in (
            ("schema", "unexpected"), ("transfer_id", "not-the-directory-id"),
            ("source_service", []), ("destination", {"service": "blender", "workspace_id": "x"}),
            ("metadata", []), ("artifacts", [None]), ("extra", True),
        ):
            manifest = dict(self.manifest, **{field: value})
            with self.subTest(field=field), self.assertRaises(transport.PacketError):
                self.read(self.write_raw(transport.canonical(manifest)))

    def test_rejects_bad_artifact_descriptors(self):
        for field, value in (
            ("name", "../outside"), ("name", "a\\outside"), ("name", "/outside"),
            ("name", "a\0b"), ("name", ".hidden"), ("name", "a."), ("name", "a" * 256),
            ("name", "front.png"), ("size_bytes", True), ("size_bytes", -1),
            ("sha256", "F" * 64), ("metadata", []), ("role", ""),
        ):
            manifest = copy.deepcopy(self.manifest)
            manifest["artifacts"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(transport.PacketError):
                transport.seal_packet(self.root, manifest, self.files)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_checks_uuid_and_pins_and_preserves_damaged_packets(self):
        self.seal()
        for transfer_id in ("../outside", self.transfer_id.upper(), self.transfer_id.replace("-", "")):
            with self.subTest(transfer_id=transfer_id), self.assertRaises(transport.PacketError):
                transport.read_packet(self.root, transfer_id, self.receipt["manifest_sha256"])
        with self.assertRaises(transport.PacketError):
            self.read("0" * 64)
        artifact = self.packet / "files/rear.png"
        artifact.write_bytes(b"evil bytes")
        with self.assertRaisesRegex(transport.PacketError, "SHA-256 mismatch"):
            self.read()
        with self.assertRaises(transport.PacketConflict):
            self.seal()
        self.assertEqual(artifact.read_bytes(), b"evil bytes")

    def test_bounds_manifest_and_declared_payload(self):
        huge_manifest = b" " * (transport.MAX_MANIFEST_BYTES + 1)
        with self.assertRaisesRegex(transport.PacketError, "invalid size"):
            self.read(self.write_raw(huge_manifest))
        self.manifest["artifacts"][0]["size_bytes"] = transport.MAX_PACKET_BYTES
        raw = transport.canonical(self.manifest)
        with self.assertRaisesRegex(transport.PacketError, "byte limit"):
            self.read(self.write_raw(raw))
        self.manifest["artifacts"] *= transport.MAX_ARTIFACTS
        with self.assertRaisesRegex(transport.PacketError, "artifact count"):
            self.read(self.write_raw(transport.canonical(self.manifest)))

    def test_packet_limit_includes_manifest_and_applies_to_both_apis(self):
        total = len(transport.canonical(self.manifest)) + sum(map(len, self.files.values()))
        with patch.object(transport, "MAX_PACKET_BYTES", total):
            self.seal()
            self.read()
        with patch.object(transport, "MAX_PACKET_BYTES", total - 1):
            with self.assertRaises(transport.PacketError):
                self.seal()
            with self.assertRaises(transport.PacketError):
                self.read()

    def test_storage_preflight_leaves_no_packet(self):
        with patch.object(transport.os, "fstatvfs") as storage:
            storage.return_value.f_bavail = 0
            storage.return_value.f_frsize = 4096
            with self.assertRaises(OSError) as exc:
                self.seal()
        self.assertEqual(exc.exception.errno, errno.ENOSPC)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_linked_or_special_members(self):
        self.seal()
        outside = self.root.with_name("outside")
        outside.write_bytes(self.files["rear.png"])
        artifact = self.packet / "files/rear.png"
        for make_entry in (
            lambda: artifact.symlink_to(outside),
            lambda: os.link(outside, artifact),
            lambda: os.mkfifo(artifact),
        ):
            artifact.unlink()
            make_entry()
            with self.assertRaisesRegex(transport.PacketError, "single-link regular"):
                self.read()
        self.assertEqual(outside.read_bytes(), self.files["rear.png"])

    def test_rejects_symlink_directories_and_extra_entries(self):
        self.seal()
        (self.packet / "extra").touch()
        with self.assertRaisesRegex(transport.PacketError, "unexpected entry"):
            self.read()
        (self.packet / "extra").unlink()
        directory = self.packet / "files"
        (directory / "extra").touch()
        with self.assertRaisesRegex(transport.PacketError, "unexpected entry"):
            self.read()
        moved = directory.rename(self.root.with_name("moved-files"))
        directory.symlink_to(moved, target_is_directory=True)
        with self.assertRaises(OSError):
            self.read()
        directory.unlink()
        moved.rename(directory)
        moved_packet = self.packet.rename(self.root.with_name("moved-packet"))
        self.packet.symlink_to(moved_packet, target_is_directory=True)
        with self.assertRaises(OSError):
            self.read()
        with self.assertRaises(transport.PacketConflict):
            self.seal()
        link = self.root.with_name("symlink-parent")
        link.symlink_to(self.root.parent, target_is_directory=True)
        with self.assertRaises(OSError):
            transport.read_packet(link / self.root.name, self.transfer_id, self.receipt["manifest_sha256"])

    def test_staged_bytes_are_verified_before_publication(self):
        write = transport._write_file

        def corrupt(parent_fd, name, data):
            write(parent_fd, name, b"evil bytes" if name == "rear.png" else data)

        with patch.object(transport, "_write_file", side_effect=corrupt):
            with self.assertRaisesRegex(transport.PacketError, "SHA-256 mismatch"):
                self.seal()
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.seal(), self.receipt)

    def test_write_failure_and_post_commit_sync_failure_are_retryable(self):
        sync = os.fsync

        def fail_mailbox_once(fd):
            if os.fstat(fd).st_ino == self.root.stat().st_ino:
                raise OSError(errno.EIO, "simulated root fsync failure")
            return sync(fd)

        with patch.object(transport, "_write_file", side_effect=OSError(errno.ENOSPC, "disk full")):
            with self.assertRaises(OSError):
                self.seal()
        self.assertEqual(list(self.root.iterdir()), [])
        with patch.object(transport.os, "fsync", side_effect=fail_mailbox_once):
            with self.assertRaises(OSError):
                self.seal()
        self.assertEqual(list(self.root.iterdir()), [self.packet])
        self.assertEqual(self.seal(), self.receipt)

    def test_concurrent_publication_identical_or_conflicting(self):
        publish = transport._publish
        for identical in (True, False):
            with self.subTest(identical=identical):
                root = self.root / str(identical)
                root.mkdir()
                barrier = threading.Barrier(2)
                second = copy.deepcopy(self.manifest)
                if not identical:
                    second["metadata"]["views"].reverse()

                def race_publish(*args):
                    barrier.wait(timeout=5)
                    return publish(*args)

                def seal(manifest):
                    try:
                        return transport.seal_packet(root, manifest, self.files)
                    except transport.PacketConflict:
                        return None

                with patch.object(transport, "_publish", side_effect=race_publish):
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        results = list(pool.map(seal, (self.manifest, second)))
                receipts = [result for result in results if result]
                self.assertEqual(len(receipts), 2 if identical else 1)
                for receipt in receipts:
                    manifest, files = transport.read_packet(
                        root, receipt["transfer_id"], receipt["manifest_sha256"],
                    )
                    self.assertIn(manifest, (self.manifest, second))
                    self.assertEqual(files, self.files)
                self.assertEqual(list(root.iterdir()), [root / self.transfer_id])

    def test_empty_directory_created_at_commit_is_never_replaced(self):
        publish = transport._publish

        def competing_writer(root_fd, stage, transfer_id):
            with self.assertRaises(FileNotFoundError):
                self.read()
            self.packet.mkdir()
            return publish(root_fd, stage, transfer_id)

        with patch.object(transport, "_publish", side_effect=competing_writer):
            with self.assertRaises(transport.PacketConflict):
                self.seal()
        self.assertEqual(list(self.root.iterdir()), [self.packet])
        self.assertEqual(list(self.packet.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
