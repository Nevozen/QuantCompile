# Backups, upgrades and recovery

Find **Settings / Storage**. The application uses one local directory containing
`quantcompile.sqlite3`, its SQLite side files, `artifacts/`, `scratch/` and a persistent
`workspace.lock`. The default locations are:

| OS | Workspace |
|---|---|
| Windows | `%LOCALAPPDATA%\QuantCompile` |
| Linux | `$XDG_DATA_HOME/quantcompile` or `~/.local/share/quantcompile` |
| macOS | `~/Library/Application Support/QuantCompile` |

## Back up before upgrading

1. Stop accepting new work and wait for jobs to finish, or cancel them in the UI.
2. Stop the server with Ctrl+C and wait until the process exits. Closing the tab alone
   does not stop the server. Do not copy an active database.
3. Make a private copy of the **entire** directory, including any SQLite WAL files.
   Keep the original and record the application revision separately. An exported
   ZIP only covers a selected attempt and is not a backup.
4. Install the new revision's locked dependencies and rebuild the interface. Test
   with `uv run quantcompile serve --data-dir "PATH_TO_A_WORKING_COPY" --port 0`.
   Open a project, a paper, a specification and a completed run before switching
   to that copy. Migrations happen automatically. Do not downgrade a migrated copy.

Revision `0007` adds a source lookup index and marks support for [indexed
results](adr/0022-indexed-results.md). Older servers cannot recognize both result
files during startup cleanup. Never change the version stamp to make them open an
upgraded workspace. Use the matching backup to go back.

## Recover

| Symptom | Action |
|---|---|
| Cannot lock the workspace | Check for an existing server. Stop it normally. Do not remove the lock file. File presence does not mean it is locked. Avoid network shares and synced directories. |
| Local port unavailable | Use `--port 0` or another free port. External MCP clients need the actual port in Agent review. |
| Interrupted job after a crash | Reopen the same directory. Running attempts become interrupted. Queued work can resume. Retry extraction in Papers; review and approve a new attempt for strategy or agent work. |
| Missing metadata or migration failed | Preserve the failed copy. Restore a complete backup to a different directory and open it with the matching version. Never mix a database with another snapshot's artifact store. |
| Missing, changed or linked content | Stop the server. Restore a verified copy. Do not replace a digest-named file by hand or rely on a reimport to repair it. |
| Lost tab or stale launch link | Restart the server. Use the tab it opens, or run with `--no-browser` and open the new private link. Restarting also revokes agent pairings. |

Keep backups and exports protected like the originals. A workspace on an untrusted
machine or a damaged disk cannot be recovered from checksums alone.
