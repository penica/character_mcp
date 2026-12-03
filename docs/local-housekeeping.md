# Opt-in local housekeeping

Character MCP can queue one read-only housekeeping report per upstream
fast-forward. The report compares open GitHub issues and PRs with the committed
`TASKS.md`, flags task status discrepancies and pending tracking PR entries,
and checks the local acceptance receipt for each queued commit. If the primary
checkout has the MCP SDK in `.venv`, it probes the committed production URL
with `get_context` and reports the endpoint and build only when the response
identifies a production binding and a full build SHA.

## Install on the coordinator host

1. Confirm the attached, user-visible session and its coordinator from that
   session. This helper uses the JSON and tab-targeting options in Zellij 0.46.1.

   ```bash
   zellij list-sessions --no-formatting
   zellij --session "$session" action list-panes --all --json
   zellij --session "$session" action list-tabs --all --json
   zellij --session "$session" action list-clients
   ```

   Use the numeric terminal pane and tab IDs and the exact tab name. Verify
   that the session was launched without `--max-panes` or any equivalent cap
   before opting in. Zellij's listing commands expose the pane inventory but
   do not expose the effective eviction cap. Reverify after a session restart
   or layout change. Automated dispatch requires the attached client to be on
   the coordinator pane and only that pane to occupy the tiled area of the
   tab. It requires at least 100 columns and 20 rows. Existing tiled workers,
   fullscreen/sync modes and visible floating panes defer the report.

2. Create `${XDG_CONFIG_HOME:-$HOME/.config}/character-mcp/housekeeping.json`
   with mode `0600`. Replace all sample values with your verified values.
   Set `repo` to the absolute path of the primary checkout. Keep the existing
   wake-up launcher and its helper installed under `~/.local` and ensure
   `zellij`, `git`, `python3`, `timeout` and `systemd-run` are on the hook's PATH.

   ```json
   {
     "repo": "/absolute/path/to/primary/character-mcp",
     "session": "verified-session",
     "pane": 3,
     "tab_id": 7,
     "tab_name": "Verified visible tab",
     "verified_uncapped": true
   }
   ```

3. After the helper lands in the primary checkout, edit the existing
   `post-merge` hook. Use `git rev-parse --git-path hooks/post-merge` from
   the primary checkout to locate it, or use the configured hooks directory
   if `core.hooksPath` is set. Keep the acceptance command and arguments.
   Replace the tail of the existing acceptance command, starting at its
   final line that invokes `run-local-acceptance`, through the final
   `exit 0`, with this block. The preceding `systemd-run` continuation
   supplies the acceptance command options.

   ```bash
       "$HOME/.local/libexec/character-mcp/run-local-acceptance" "$repo" "$commit" || {
           printf 'Could not queue local disposable acceptance for %s.\n' "$commit" >&2
           exit 0
       }
   if [[ -x "$repo/scripts/character-housekeeping.py" ]]; then
       "$repo/scripts/character-housekeeping.py" enqueue "$repo" "${1:-}" ||
           printf 'Could not schedule local housekeeping for %s.\n' "$commit" >&2
   fi
   exit 0
   ```

   The existing hook supplies `repo` and `commit`. Git's `post-merge`
   supplies the squash flag. The helper checks the previous HEAD, ancestry,
   primary checkout, current branch and local `origin/main`.

## Pending reports

Git records the eligible commit and submits a bounded transient user service
with `systemd-run --no-block`. The service checks the target before asking
Zellij for a right split on the verified tab. It never switches tabs or closes
existing panes. If the target is absent or occupied, the request stays pending.
A later eligible merge retries outstanding requests or the coordinator can
retry manually from the primary checkout:

```bash
scripts/character-housekeeping.py retry
```

Queue markers live under
`${XDG_STATE_HOME:-$HOME/.local/state}/character-mcp/housekeeping/`. Keep the
per-commit directories to preserve deduplication. One worker consumes a
snapshot of pending revisions. The worker has a 45-second report budget and
closes its pane on exit. Its private handoff lives under
`/tmp/character-mcp-housekeeping-*/handoff.md`. The existing completion helper
delivers its standard task-and-path prompt. Inspect wake-up delivery failures
with `journalctl --user -u 'codex-worker-wakeup-*'`.

Acceptance is independent and can still be running when the report reads
its receipt. GitHub reads use the public API without credentials and report
unavailable inventory as unverified. The report only writes its local
handoff and queue receipts. Removing the host config disables new dispatch.
Run the synthetic checks without a user service or Zellij launch:

```bash
python3 -m unittest discover -s tests -p test_character_housekeeping.py -v
```
