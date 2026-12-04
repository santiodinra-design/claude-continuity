---
name: continuity
description: Project memory, session handoff and token-saving workflow. Rollover at 250k tokens (or at a git commit after 200k) is automatic; hooks inject the tool rules every session. Load this to bind an Obsidian folder, update the state note, offload a decision, search old decisions, or when the user says "checkpoint".
---

Script: `python3 ~/.claude/skills/continuity/scripts/continuity.py` (call it `C` below). Local only. No model calls.
Companion plugins (already active every session through their own hooks, do not restate them): `caveman` for chat, `ponytail` Lite for code.

## Token rules (always on; the SessionStart hook injects them)
1. Find before you read. Use `sg -p '<pattern>' -l` (ast-grep) for code structure and `rg -n '<name>'` (ripgrep) for text. Then read only the lines you need (`Read` with offset/limit, or `sed -n a,bp`).
2. Route noisy shell, build and test output through `rtk` (for example `rtk npm test`). Use `rtk bypass <cmd>` only when the condensed output is unusable.
3. Keep specs, architecture notes and decisions in the Obsidian vault, not in chat: `C offload --title "<topic>" --text "..."` writes `decisions/<topic>.md` and links it from the state note. Cite it with `[[wikilink]]` afterwards instead of repeating it.
4. Voice: caveman (plugin default) for coding, edits and terminal work. When the turn is architecture planning or hard debugging (the hook says `[continuity] lite`), write in caveman lite: full sentences, no filler, articles kept.

## First use in a project
`C status`. If `bound` is false: run `C suggest`, propose the best-matching vault and a folder name, ask the user ONCE, then `C bind --vault <path> --folder <name>`. Never write notes before binding.

## current-state.md (tiny pointer, caveman-compressed)
Only three sections, a few lines each:
- `Changed files`: paths only.
- `Next`: the one immediate next step.
- `Links`: Obsidian wikilinks to decision/spec notes.
Update with `C note set --section <Changed files|Next|Links> [--append] --text "..."`. Anything longer goes to `C offload`.

## Older decisions
`C find "terms"` searches this project's folder only (add `--transcripts` for exact wording). Open the source note, check the code or file it names, then answer.

## Rollover (the hook injects `[continuity] ...`)
Triggers: context ≥ 250k tokens, or a `git commit` succeeds while context ≥ 200k (80%). The user set this up: do it without asking.
If the limit is crossed in the middle of a prompt, nothing interrupts: the current prompt runs to the end, then the Stop hook asks for the rollover. A limit already crossed when a new prompt arrives triggers the rollover at once.
1. Finish the current safe unit of work.
2. Only the final reply left: finish here, write nothing.
3. Otherwise update `current-state.md` (three sections), pipe a short handoff to `C handoff --title "<exact session title>"`, then `C launch`.
4. Desktop app: call `mcp__ccd_session__start_session` with the `desktop_app` fields printed by `launch`. Terminal: give the user the `cli_fallback` line. ALREADY_LAUNCHED / ALREADY_CLAIMED: do nothing. If `start_session` is denied (auto mode can block it on hook-started rollovers), do not give the CLI line: tell the user in one line to type `checkpoint`; their typed message authorizes the start, and `checkpoint` clears the stale launch mark.
5. Desktop app only, right after `start_session` succeeds: if `rename_self` differs from this session's title, call `mcp__ccd_session_mgmt__set_session_title` on this session with `rename_self` (drops the ✡ so only the newest session wears it). Then run `C chain --child <local_id from its result> [--parent <local_id of the session that started this one, from your system prompt>]`. If it prints `ARCHIVE <id>`, call `mcp__ccd_session_mgmt__archive_session` on that id (the grandparent). Never archive the root session and never delete. `ARCHIVE none`: do nothing. `ARCHIVE unknown`: rerun with `--parent`. If the app skips it (pinned, on screen, working), leave it. If the result says it "also archived" side sessions, unarchive every one of them with `mcp__ccd_session_mgmt__unarchive_session` (archiving cascades to finished sessions nested under it, which can include the live chain).
Titles: `launch` names the successor `✡ <base title> (N)`, N = rollover count; an old ` (k)` suffix and ✡ are replaced. ✡ marks only the newest session: step 5 strips it from this one, and if that was skipped (CLI fallback, manual start) the successor's SessionStart note tells it to rename the previous session. The root has no number and is never renamed.
New session: the SessionStart hook injects `current-state.md` and the handoff; caveman and ponytail are already active from their plugins.
Manual trigger: `checkpoint` or `/continuity checkpoint`; run `C checkpoint`. Settings: `C tokens 250000 [--scope global]`, `C disable|enable [--scope global]`.
