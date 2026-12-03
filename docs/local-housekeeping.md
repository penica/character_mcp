# Opt-in local housekeeping

Character MCP can queue one read-only housekeeping report per upstream
fast-forward. The report compares open GitHub issues and PRs with the committed
`TASKS.md`, flags task status discrepancies and pending tracking PR entries,
and checks the local acceptance receipt for each queued commit. If the operator
approves a production URL, the host-installed helper probes that endpoint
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
   or layout change. Disable opt-in until the target is reverified after either event. Automated dispatch requires the attached client to be on
   the coordinator pane and only that pane to occupy the tiled area of the
   tab. It requires at least 100 columns and 20 rows. Existing tiled workers,
   fullscreen/sync modes and visible floating panes defer the report.

2. Create `${XDG_CONFIG_HOME:-$HOME/.config}/character-mcp/housekeeping.json`
   with mode `0600`. Replace all sample values with your verified values.
   Set `repo` to the absolute path of the primary checkout. Set
   `production_url` only after independently approving the exact HTTPS
   production endpoint. Omit it to skip the probe. Keep the existing
   wake-up launcher and its helper installed under `~/.local` and ensure
   `zellij`, `git`, `python3`, `timeout` and `systemd-run` are on the hook's PATH.

   ```json
   {
     "repo": "/absolute/path/to/primary/character-mcp",
     "session": "verified-session",
     "pane": 3,
     "tab_id": 7,
     "tab_name": "Verified visible tab",
     "verified_uncapped": true,
     "production_url": "https://approved.example/character/mcp"
   }
   ```

3. Install the helper from a reviewed full commit SHA into the host's local
   libexec directory. Repeat the installation explicitly when upgrading.
   Use a dedicated host virtual environment with a reviewed MCP SDK version
   if probing production. The hook and its child services use that interpreter.

   ```bash
   libexec="$HOME/.local/libexec/character-mcp"
   install -d -m 0700 "$libexec"
   git show "$reviewed_commit:scripts/character-housekeeping.py" > "$libexec/character-housekeeping.py.new" &&
       chmod 0600 "$libexec/character-housekeeping.py.new" &&
       mv "$libexec/character-housekeeping.py.new" "$libexec/character-housekeeping.py"
   python3 -m venv "$libexec/housekeeping-venv"
   # Required for the optional probe. Set reviewed_mcp_version to the approved version.
   "$libexec/housekeeping-venv/bin/python" -m pip install "mcp==$reviewed_mcp_version"
   ```

4. Edit the existing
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
   libexec="$HOME/.local/libexec/character-mcp"
   if [[ -r "$libexec/character-housekeeping.py" ]]; then
       "$libexec/housekeeping-venv/bin/python" -I "$libexec/character-housekeeping.py" \
           enqueue "$repo" "${1:-}" ||
           printf 'Could not schedule local housekeeping for %s.\n' "$commit" >&2
   fi
   exit 0
   ```

   The existing hook supplies `repo` and `commit`. Git's `post-merge`
   supplies the squash flag. The helper checks the previous HEAD, ancestry,
   primary checkout, current branch and local `origin/main`. If acceptance
   scheduling fails, the hook logs the failure and exits successfully so the
   merge stays successful and housekeeping is skipped. Confirm this gate in
   the installed hook before enabling dispatch. The synthetic tests exercise
   both scheduling outcomes against the block above.

## Pending reports

Git records the eligible commit and submits a bounded transient user service
with `systemd-run --no-block`. The service checks the target before asking
Zellij for a right split on the verified tab. It never switches tabs or closes
existing panes. If the target is absent or occupied, the request stays pending.
A later eligible merge retries outstanding requests or the coordinator can
retry manually from the primary checkout:

```bash
libexec="$HOME/.local/libexec/character-mcp"
"$libexec/housekeeping-venv/bin/python" -I "$libexec/character-housekeeping.py" retry
```

Queue markers live under
`${XDG_STATE_HOME:-$HOME/.local/state}/character-mcp/housekeeping/`. Keep the
per-commit directories to preserve deduplication. One worker consumes a
snapshot of pending revisions. A successful drain schedules one delayed
dispatch check to catch requests queued during the report or pane teardown.
If the tab is still occupied when that check runs, the requests stay pending
for a later merge or manual retry. Zellij reports pane and tab state
separately from creating the split, so keep the attested tab layout stable
while dispatch is enabled. The worker has a 45-second report budget and
closes its pane on exit. Its private handoff lives under
`/tmp/character-mcp-housekeeping-*/handoff.md`. The existing completion helper
attempts to deliver its standard task-and-path prompt. Each new `reported`
marker links to its validated handoff, even if the wake-up never reaches the
coordinator. Open the link directly to recover the report and inspect wake-up
failures with `journalctl --user -u 'codex-worker-wakeup-*'`. Preserve the
handoff before temporary files are cleaned up. A crash before marking a
completed report can leave the revision pending and a retry can send another
reminder.

Acceptance is independent and can still be running when the report reads
its receipt. GitHub reads use the public API without credentials and report
unavailable inventory as unverified. The report only writes its local
handoff and queue receipts. Removing the host config disables new dispatch.
Run the synthetic checks without a user service or Zellij launch:

```bash
python3 -m unittest discover -s tests -p test_character_housekeeping.py -v
```
