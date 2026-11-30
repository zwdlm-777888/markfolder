# MarkFolder · Developer & Agent Integration Guide (English)

For technical readers: endpoints, permission tiers, wiring up AGENTS.md, reading the audit log. Five-minute read.

## Stack

- Backend: Python standard-library `ThreadingHTTPServer`, bound to `127.0.0.1:8620`, zero third-party dependencies (only optional `Send2Trash` for emptying the bin to the OS recycle bin).
- Frontend: single `index.html`, CSS `data-theme` for themes, state in `state.json`.
- Engine: `-NN` file copies (not Git) — originals are physically immutable; saves go through "temp file → fsync → read-back verify → atomic rename".
- Architecture: keep the zero-dependency stack; three stages (v1.x in-house base → PyInstaller distribution → optional Tauri later). No Electron/FastAPI/pure-browser.

## Run

- `python server.py`, or double-click `Start-MarkFolder.vbs` (pythonw silent + minimal `--app` window).
- Fixed port 8620; change `PORT` in `server.py` if needed.

## Auth: two token tiers

| Tier | Carrier | How to get | Scope |
|---|---|---|---|
| human | browser HttpOnly cookie (`mf_human`) | issued on normal page load, rotates on restart | all endpoints |
| agent | header `X-MaFu-Token: <token>` | read from `token.json`, handed to agents by a human | read/write; restore/empty/compact/agent_info → 403 |
| none | — | — | read endpoints work, writes → 403 |

**One-click onboarding**: in the human GUI click "🔗 Connect" to copy the address + agent token + rules in one go. Agents calling `/api/agent_info` get 403 (prevents token re-distribution).

## Endpoints (21; full table in `standards/api-quickref.md`)

- **Read (R, no credentials)**: `session` `workspace` `state` `usage` `audit` `tree` `file` `raw` `versions` `diff` `trash`
- **Write (A/H)**: `open` `new` `save` `delete` `state`(POST) `pick_folder` `browse`
- **Human-only (H)**: `restore` `empty_trash` `compact` `agent_info`

Key contracts:
- `new` agent landing is restricted to `01-new-files/`; `save` generates `-NN` from the original, never overwrites; `delete` moves to `.trash` and returns `{ok,id,orig}`.
- `open` with `readonly:true` enters read-only mode — all writes blocked (except `open`/`browse`/`pick_folder`).
- Agent new/save/delete against `03-standards/` always 403 (standards-are-read-only rule).

## Wiring up AGENTS.md

1. Copy `standards/agent-template.md` into the workspace root as `AGENTS.md`, fill the `〔〕` placeholders.
2. Also hand agents `standards/api-quickref.md` (endpoints) and `standards/trash-rules.md` (the iron rule) — rules and tools together.
3. Template has three layers: **system guarantees** (server-enforced, just declare) / **interface discipline** (only via interfaces, zero path inference, do-not-touch list) / **behavioral rules** (plan first, surgical changes, fixed report format).
4. Top line: "The rules an AI reads are declarations, not defenses." — the template is not the security boundary; the server is.

## Audit log

- File: `audit.log` in the program directory (outside the workspace), append-only, no interface to edit/delete.
- Format: `timestamp\trole(human/agent/none)\taction\tdetail`, one line per operation.
- `/api/audit` reads the last 200 entries; `state` config changes are logged too (values truncated so a base64 blob can't bloat the log).
- Denied operations (no-credential write, read-only write, bin overreach, standards overreach, bad new-file landing) are also signed and logged.

## Security model & boundaries

- Cross-site check (Host/Origin, 127.0.0.1/localhost only), global write lock (RLock), path sandbox (out-of-bounds → 403), symlink/junction guard, read-back verification for crash recovery.
- **Protection scope = interface coverage**: it does not defend against an AI with terminal access touching files directly; "local" is not a security sandbox.
- Shell bypass is the biggest soft spot: v1.0 uses the AGENTS.md rules + README boundary statement (plan A lite); watchdog/shadow backup/NTFS ACL are v1.1.

## State fields (state.json → ui)

`theme` `lang` `dim` `paper` `firstRun` `versionOpen` `immersive` `compact` `texTc` `texGap` `texW` `texImg` `texCustom` `texImgMode` `texImgAng` `treeW` `verW`, etc. On 11-30 the `texImgRot` (1MB dead data) and `versionWidth` dead key were removed.

## Release

Repository: `MarkFolder`; MIT LICENSE. Full materials in `standards/` (eight items). Packaging (PyInstaller) and publishing (GitHub, tag before release) follow the release process.
