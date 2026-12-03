"""Synthetic verification of the local housekeeping hook."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from textwrap import dedent
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "housekeeping", Path(__file__).resolve().parents[1] / "scripts/character-housekeeping.py",
)
housekeeping = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(housekeeping)


class HousekeepingTest(unittest.TestCase):
    def test_primary_main_fast_forward_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            self.git(repo, "init", "-b", "main")
            self.git(repo, "commit", "--allow-empty", "-m", "base")
            self.git(repo, "switch", "-c", "upstream")
            self.git(repo, "switch", "-c", "side")
            self.git(repo, "commit", "--allow-empty", "-m", "advance")
            self.git(repo, "switch", "upstream")
            self.git(repo, "merge", "--no-ff", "side", "-m", "upstream merge")
            self.git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
            self.git(repo, "switch", "main")
            self.git(repo, "merge", "--ff-only", "origin/main")
            head = housekeeping.git(repo, "rev-parse", "HEAD")
            self.assertEqual(housekeeping.merge_commit(repo, repo, "0"), head)
            self.assertIsNone(housekeeping.merge_commit(repo, repo, "1"))
            self.assertIsNone(housekeeping.merge_commit(repo, repo / "other", "0"))
            self.git(repo, "update-ref", "refs/remotes/origin/main", "HEAD~")
            self.assertIsNone(housekeeping.merge_commit(repo, repo, "0"))
            self.git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
            self.git(repo, "switch", "upstream")
            self.assertIsNone(housekeeping.merge_commit(repo, repo, "0"))
            self.git(repo, "switch", "--detach")
            self.assertIsNone(housekeeping.merge_commit(repo, repo, "0"))

            self.git(repo, "switch", "side")
            self.git(repo, "commit", "--allow-empty", "-m", "new side")
            self.git(repo, "switch", "main")
            self.git(repo, "merge", "--no-ff", "side", "-m", "local merge")
            self.assertIsNone(housekeeping.merge_commit(repo, repo, "0"))

    def test_post_merge_enqueues_asynchronously_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            repo = root / "repo"
            repo.mkdir()
            self.git(repo, "init", "-b", "main")
            self.git(repo, "commit", "--allow-empty", "-m", "base")
            self.git(repo, "switch", "-c", "upstream")
            self.git(repo, "commit", "--allow-empty", "-m", "advance")
            self.git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
            self.git(repo, "switch", "main")
            config = root / "config/character-mcp/housekeeping.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({
                "repo": str(repo), "session": "test", "tab_name": "Visible",
                "tab_id": 7, "pane": 3, "verified_uncapped": True,
            }))
            systemd = root / "systemd-run"
            calls = root / "calls"
            systemd.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$TEST_CALLS"\n')
            systemd.chmod(0o700)
            libexec = root / ".local/libexec/character-mcp"
            python = libexec / "housekeeping-venv/bin/python"
            python.parent.mkdir(parents=True)
            python.symlink_to(sys.executable)
            script = libexec / housekeeping.SCRIPT.name
            shutil.copy2(housekeeping.SCRIPT, script)
            checkout_script = repo / "scripts" / script.name
            checkout_script.parent.mkdir()
            checkout_script.write_text('#!/bin/sh\ntouch "$TEST_CALLS.checkout"\n')
            checkout_script.chmod(0o700)
            docs = housekeeping.SCRIPT.parents[1] / "docs/local-housekeeping.md"
            hook_tail = next(block.split("```", 1)[0].rstrip()
                             for block in docs.read_text().split("```bash\n")
                             if block.lstrip().startswith('"$HOME/.local/libexec'))
            hook = repo / ".git/hooks/post-merge"
            hook.write_text(
                '#!/bin/bash\nrepo="$PWD"\ncommit=$(git rev-parse HEAD)\n'
                'systemd-run --unit acceptance-test \\\n' + dedent(hook_tail) + "\n"
            )
            hook.chmod(0o700)
            env = {
                "XDG_CONFIG_HOME": str(root / "config"), "XDG_STATE_HOME": str(root / "state"),
                "PATH": f"{root}:{os.environ['PATH']}", "TEST_CALLS": str(calls), "HOME": str(root),
            }
            with patch.dict(os.environ, env):
                success_stub = systemd.read_text()
                systemd.write_text(success_stub + 'case "$*" in *acceptance-test*) exit 1;; esac\n')
                self.git(repo, "merge", "--ff-only", "origin/main")
                failed = subprocess.run([hook, "0"], cwd=repo, check=True, capture_output=True, text=True)
                self.assertIn("Could not queue local disposable acceptance", failed.stderr)
                self.assertEqual(len(calls.read_text().splitlines()), 2)
                self.assertFalse((root / "state/character-mcp/housekeeping").exists())
                calls.unlink()
                systemd.write_text(success_stub)
                subprocess.run([hook, "0"], cwd=repo, check=True)
                subprocess.run([hook, "0"], cwd=repo, check=True)
            queued = calls.read_text().splitlines()
            self.assertEqual(len(queued), 3)
            self.assertIn("--unit acceptance-test", queued[0])
            self.assertIn("--no-block", queued[1])
            self.assertIn(str(script), queued[1])
            self.assertFalse(Path(f"{calls}.checkout").exists())
            self.assertIn("RuntimeMaxSec=25s", queued[1])
            self.assertIn("--unit acceptance-test", queued[2])

    @staticmethod
    def git(repo, *args):
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", *args],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    def test_dedup_and_pending_survive_no_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sha = "a" * 40
            self.assertTrue(housekeeping.queue(sha, root))
            self.assertFalse(housekeeping.queue(sha, root))
            config = {"session": "test", "tab_name": "Visible", "tab_id": 7, "pane": 3}
            with patch.object(housekeeping, "run", side_effect=["[]", "[]", "HEADER"]) as run:
                housekeeping.dispatch(config, root)
            self.assertEqual(run.call_count, 3)
            self.assertEqual(housekeeping.pending(root), [root / sha])
            (root / sha / "reported").touch()
            self.assertEqual(housekeeping.pending(root), [])
            self.assertFalse(housekeeping.queue(sha, root))

    def test_wrong_or_occupied_target(self):
        config = {"session": "test", "tab_name": "Visible", "tab_id": 7, "pane": 3}
        pane = {
            "id": 3, "tab_id": 7, "is_plugin": False, "is_floating": False, "exited": False,
            "is_held": False, "is_suppressed": False, "is_collapsed": False, "is_selectable": True,
            "pane_x": 0, "pane_rows": 32, "pane_columns": 120, "pane_command": "codex resume",
        }
        tab = {
            "tab_id": 7, "name": "Visible", "is_fullscreen_active": False, "is_sync_panes_active": False,
            "are_floating_panes_visible": False, "panes_to_hide": 0,
        }
        self.assertTrue(housekeeping.safe_target(config, [pane], [tab], ["terminal_3"]))
        hidden_plugin = {**pane, "id": 8, "is_plugin": True, "is_suppressed": True}
        self.assertTrue(housekeeping.safe_target(config, [pane, hidden_plugin], [tab], ["terminal_3"]))

        for command in ("/usr/bin/less codex", "python3 /some/path/codex", "codex-wrapper codex"):
            with self.subTest(command=command):
                self.assertFalse(housekeeping.safe_target(
                    config, [{**pane, "pane_command": command}], [tab], ["terminal_3"],
                ))
        self.assertTrue(housekeeping.safe_target(
            config, [{**pane, "pane_command": "/usr/local/bin/codex resume"}], [tab], ["terminal_3"],
        ))
        self.assertFalse(housekeeping.safe_target(config, [pane], [tab], []))
        self.assertFalse(housekeeping.safe_target(config, [pane], [tab], ["terminal_2"]))
        self.assertFalse(housekeeping.safe_target(config, [pane], [{**tab, "name": "Wrong"}], ["terminal_3"]))
        self.assertFalse(housekeeping.safe_target(config, [pane, {**pane, "id": 9}], [tab], ["terminal_3"]))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            housekeeping.queue("a" * 40, root)
            config["repo"] = directory
            responses = [json.dumps([pane]), json.dumps([tab]), "HEADER\n1 terminal_3 codex", "terminal_4"]
            with (patch.object(housekeeping, "run", side_effect=responses) as run,
                  patch.object(housekeeping.os, "access", return_value=True)):
                housekeeping.dispatch(config, root)
            command = run.call_args.args
            self.assertEqual(command[:10], (
                "zellij", "--session", "test", "action", "new-pane",
                "--direction", "right", "--tab-id", "7", "--no-focus",
            ))
            self.assertEqual(command[-5:], ("worker", "test", "3", "7", "Visible"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config"
            with patch.object(housekeeping, "CONFIG", path):
                self.assertIsNone(housekeeping.load_config())
                path.write_text(json.dumps({**config, "repo": directory, "verified_uncapped": False}))
                with self.assertRaises(ValueError):
                    housekeeping.load_config()

    def test_report_flags_status_discrepancies_and_unlinked_items(self):
        tasks = (
            "- `[x]` Done https://github.com/penica/character_mcp/issues/1\n"
            "- `[o]` Tracking PR https://github.com/penica/character_mcp/pull/2\n"
            "- `[?]` Invalid\n"
        )
        result = "\n".join(housekeeping.reconcile(tasks, {1, 3}, {4}))
        self.assertIn("issue #1 is open", result)
        self.assertIn("pending PR #2 (absent from open PRs)", result)
        self.assertIn("invalid status marker", result)
        self.assertIn("issues without a TASKS.md link: #3", result)
        self.assertIn("PRs without a TASKS.md link: #4", result)

    def test_enqueue_during_report_triggers_one_delayed_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            queue_dir = root / "queue"
            old, new = "a" * 40, "b" * 40
            housekeeping.queue(old, queue_dir)
            config = {"repo": directory, "session": "synthetic", "pane": 3,
                      "tab_id": 7, "tab_name": "Visible"}

            def while_reporting(command, *, stdout, **kwargs):
                housekeeping.queue(new, queue_dir)
                # The enqueue-triggered dispatch sees the reporting pane.
                with patch.object(housekeeping, "run", side_effect=["[]", "[]", "HEADER"]):
                    housekeeping.dispatch(config, queue_dir)
                self.assertEqual(command[-1], old)
                with (patch.object(housekeeping, "git", side_effect=[old, ""]),
                      patch.object(housekeeping, "github_items", return_value=set()),
                      patch("sys.stdout", stdout)):
                    housekeeping.report(root, [queue_dir / old], None)
                return subprocess.CompletedProcess(command, 0)

            with (patch.object(housekeeping.tempfile, "mkdtemp", return_value=directory),
                  patch.object(housekeeping.subprocess, "run", side_effect=while_reporting),
                  patch.object(housekeeping, "run") as scheduled):
                housekeeping.worker(config, queue_dir)

            scheduled.assert_called_once()
            self.assertIn("--on-active=2s", scheduled.call_args.args)
            receipt = queue_dir / old / "reported"
            self.assertEqual(receipt.resolve(), root / "handoff.md")
            self.assertIn(housekeeping.REPORT_END, receipt.read_text())
            self.assertEqual(housekeeping.pending(queue_dir), [queue_dir / new])
            receipt.resolve().unlink()
            self.assertEqual(housekeeping.pending(queue_dir), [queue_dir / new])
            with patch.object(housekeeping, "run", side_effect=["[]", "[]", "HEADER"]) as deferred:
                housekeeping.dispatch(config, queue_dir)
            self.assertEqual(deferred.call_count, 3)
            self.assertEqual(housekeeping.pending(queue_dir), [queue_dir / new])

    def test_missing_config_and_zero_exit_with_invalid_handoff_keep_queue_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            queue_dir = root / "queue"
            sha = "c" * 40
            housekeeping.queue(sha, queue_dir)
            launcher = root / "fake-launcher"
            launcher.write_text('#!/bin/sh\nwhile [ "$1" != "--" ]; do shift; done\nshift\nexec "$@"\n')
            launcher.chmod(0o700)
            config = {"session": "synthetic", "pane": 3}
            with (patch.dict(os.environ, {"XDG_CONFIG_HOME": directory, "XDG_STATE_HOME": directory}),
                  patch.object(housekeeping, "LAUNCHER", launcher),
                  patch.object(housekeeping.tempfile, "mkdtemp", return_value=directory),
                  patch.object(housekeeping, "schedule") as schedule):
                housekeeping.worker(config, queue_dir)
                for output in ("", housekeeping.REPORT_TITLE, housekeeping.REPORT_END):
                    with self.subTest(output=output):
                        def incomplete_report(*args, stdout, **kwargs):
                            stdout.write(output)
                            return subprocess.CompletedProcess(args, 0)

                        with patch.object(housekeeping.subprocess, "run", side_effect=incomplete_report):
                            housekeeping.worker(config, queue_dir)
                        self.assertEqual(housekeeping.pending(queue_dir), [queue_dir / sha])
                schedule.assert_not_called()
            self.assertIn("Pending revisions were retained", (root / "handoff.md").read_text())

    def test_report_probes_only_the_operator_approved_url(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "housekeeping.json"
            config = {"repo": directory, "session": "test", "tab_name": "Visible",
                      "tab_id": 7, "pane": 3, "verified_uncapped": True}
            revision = "a" * 40
            approved = "https://approved.example/character/mcp"
            with (patch.object(housekeeping, "CONFIG", path),
                  patch.object(housekeeping, "git", side_effect=[revision, ""]) as git,
                  patch.object(housekeeping, "github_items", return_value=set()),
                  patch.object(housekeeping, "run", return_value=revision) as run,
                  patch("sys.argv", ["character-housekeeping.py", "report"]),
                  patch("sys.stdout") as output):
                path.write_text(json.dumps({**config, "production_url": "http://unapproved.example/mcp"}))
                with self.assertRaises(ValueError):
                    housekeeping.load_config()
                path.write_text(json.dumps(config))
                self.assertEqual(housekeeping.deployment(None), "Deployed endpoint and build: unverified.")
                run.assert_not_called()
                path.write_text(json.dumps({**config, "production_url": approved}))
                housekeeping.main()
                self.assertEqual(git.call_args.args[-1], f"{revision}:TASKS.md")
                self.assertEqual(git.call_count, 2)
                self.assertEqual(run.call_args.args[-2:], ("probe", approved))
                self.assertIn(f"Deployed endpoint {approved} reported production build", output.write.call_args_list[0].args[0])
