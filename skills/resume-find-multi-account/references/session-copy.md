# Copy a session into a working account

## Establish what this runtime supports

Identify the product surface first: ChatGPT web conversations, local Codex sessions, and archived
Markdown are different objects. Do not assume the local Codex path works for ChatGPT web.
Inspect the current app/CLI version and discover current native tools and their schemas. For
OpenAI behavior, consult the OpenAI developer documentation MCP first. If it is unavailable,
report that limitation and use current official documentation and inspected runtime evidence.
Do not claim a documented cross-account import feature merely because a fork tool exists.

Use an interactive native fork as the default. Its current contract must support copying the
selected history without starting work. In one runtime,
`mcp__codex_tui__fork_thread({threadId: sourceId})` created
a new local session owned by the active account, preserved the project directory and completed
history, and started no turn. That is a useful lead to verify, not a permanent API/ownership
guarantee. Discover the tool again and read its current contract before using it.

### Required lifecycle

1. Identify the interactive native fork operation supported by the creating runtime. Close/unload
   support is useful but is not a prerequisite: proceed with the requested fork when no close
   tool is exposed. A separate app-server connection cannot unsubscribe another connection's
   subscription.
2. Fork the exact selected source without a prompt, preserving its original saved directory and
   retaining the returned child ID. Do not ask a pre-fork directory question. Check the
   child's account, directory and inherited history with read-only operations that do not resume
   it. The source remains untouched. Do not guess the ID from whichever file was created last.
3. When available and appropriate, close/unload the child in the creating runtime. Otherwise
   continue verification and report any unresolved ownership. Current app-server docs describe
   `thread/unsubscribe`: after the last subscriber leaves, an inactivity grace period precedes
   unloading and `thread/closed`. Verify the installed version's behavior and wait with bounded
   checks. A successful unsubscribe response alone does not establish that all subscribers left
   or that the writer was released. Navigating away, logging out and being idle are not evidence
   of unload. Archive/delete are not substitutes for close.
4. Verify the child is discoverable under the intended client's normal account, directory and
   interactive-source picker filters. Verify creating-runtime unload and writer release using
   available native lifecycle/loaded-state evidence and, where supported, a bounded competing
   writer-acquisition check. A remaining lock-file name alone does not prove an OS lock is held;
   readback alone does not prove it is free. An isolated check must release its own writer too.
5. Hand off the child's exact ID for native resume, letting the user make any directory choice
   in Codex itself. An observed active writer can
   block resume, but unavailable close tooling alone must not block the fork or resume attempt.
   A missing resume/switch tool leaves this step explicitly pending with the exact command.

If resume or verification fails after creation, retain the child ID, report the incomplete
handoff and investigate that child. Missing close tooling alone is not a failed copy. Do not issue
another fork or fall back to exec automatically.
Do not terminate a shared server or unrelated tasks to simulate closing the child.

### Explicit alternative only: exec fork

Offer this route only after explaining the default route's blocker and obtaining the user's
explicit choice of the alternative. In CLI 0.169.0, `codex exec fork <source-id> --json` without a
prompt creates a child with `source=exec`, while the TUI fork produced `source=cli`. Native
`thread/list` source-kind probes confirmed the default interactive listing excludes the exec
child. Explain that it needs `codex resume --include-non-interactive` or exact-ID resume; this
alternative does not meet normal-picker visibility acceptance. Check current command help,
returned child ID, ownership, history and writer release. Preserve that limitation in the final
handoff. Never rewrite source/ownership fields to imitate an interactive fork.

## Prepare and choose

This copy procedure applies to verified different-account selections. First refresh the invoking
runtime's active identity and compare it with the source's owner. For a same-account selection,
do not fork: explain that the thread is already in the current account and direct the user to
`/resume` to list and resume their chats normally. This check precedes
and all copy operations. Unknown owner or uncertain runtime identity needs resolution, not an
assumed cross-account fork. Use native picker filters or exact-ID resume for an existing thread
that is hidden; creating a duplicate is not a visibility fix.

- Resolve the exact source ID, full title, working directory, latest relevant messages and status.
  A user-supplied URL overrides a guessed “most recent” result. Distinguish reviewers and forks.
- Establish the intended source and destination accounts from available runtime identity evidence.
  Local ownership fingerprints distinguish accounts but do not prove an email address. If needed,
  compare account IDs in memory using an allowlisted identity field; never emit tokens or raw auth.
- Confirm native history is available. An archive entry, existing index row or file path alone does
  not establish that the runtime can load it. Paginated history can involve projected storage as
  well as rollout JSONL. Inspect current schemas read-only when native readback is insufficient.
- Check working directory existence, attachments and external files the task needs. A conversation
  fork does not copy the project, missing attachments, live terminals, credentials or tool grants.
- If the source is running, explain whether the current operation excludes its unfinished turn.
  Wait for completion or agree to a completed-history snapshot when that affects the user's goal.
- Look for an already-created destination copy before retrying. If a call times out, inspect its
  result/state before issuing another fork; do not create duplicate copies blindly.

Use existing task authorization for the selected copy; do not add a routine approval round.
Ask only if source/destination ambiguity or a changed side effect materially affects the request.
Do not fall back to rewriting `creator_account_id`, duplicating app databases, copying whole
renderer state, or transplanting auth/permission settings. If the current native operation cannot
produce a usable copy, investigate the supported alternative. Offer a clearly labeled export and
handoff when native transfer is unavailable; do not report that as completed native migration.

## Verify the result before declaring success

### Native resume and directory choice

Always preserve the source's original directory when creating the fork, without a directory-choice
pause. Verify that directory in the child. At handoff, give the new ID and an exact-ID slash command
when the installed version supports it. The tagged CLI 0.169.0 source dispatches non-empty
`/resume` arguments as `ResumeSessionByIdOrName`; plain `/resume` opens the picker:

```text
/resume <new-session-id>
```

Evidence: [version 0.169.0 slash dispatch](https://github.com/openai/codex/blob/rust-v0.169.0/codex-rs/tui/src/chatwidget/slash_dispatch.rs#L1090).

Verify support against the installed version's command handling/docs on future calls. Do not
confuse support for terminal `codex resume <id>` with support for slash-command arguments. Include
the terminal fallback for users who exit the current chat:

```text
codex resume <new-session-id>
```

Do not add `--cd` to the default handoff command: let native resume ask when directories differ,
subject to the user's `tui.resume_cwd` setting. Current docs say that setting can suppress the
prompt and an explicit `--cd` takes precedence. Do not change those settings to force a question.
The observed new fork was absent from an in-chat picker but visible after exit and CLI resume;
the cause was not established. Prefer exact-ID resume over speculation about list caching or
creating another copy. Distinguish picker filters, identity, source classification and refresh
behavior when investigation is needed.

Pass command arguments safely as separate arguments when launching, and quote directory paths
for the user's shell when displaying a command. Use the new ID, never the source ID or `--last`.
If the current surface provides a native resume/open/switch tool, inspect its actual schema and
use it. CLI resume is an interactive client operation; sending a background model message or
reading a thread is not equivalent to switching the user into it. If no suitable tool exists,
provide the command for the user's visible terminal and report “copy created; resume pending”.

For a lock error, diagnose Codex writer ownership at the application level first. Current
implementation uses an OS writer lock in `thread-writer-locks/`, not a copied transcript flag.
The creating runtime retaining the child is a hypothesis to check, not an automatic diagnosis.
Do not delete a live lock, kill unrelated Codex instances, or create repeated forks to evade it.
Use a supported release/unload/handoff operation if available; otherwise identify the specific
client that must close the thread and explain the pending step. Reuse the created child on retry.

### Acceptance evidence

Read the new session through the active runtime. Check its new ID, expected title, directory,
idle status, and the latest substantive user/assistant history, including earlier pages as needed.
Compare source and destination history boundaries; distinguish inherited failed/usage-limited
turns from a new failure. Check destination ownership against the active account with native
identity or a read-only, schema-aware local comparison. Report unknown ownership explicitly.
Verify the source remains intact. Avoid changing source ownership or title to make a copy work.
Check the destination in the native listing used by the intended client's picker, including its
source-kind, account and directory filters. A database row and exact-ID history read can succeed
while that picker excludes the session. Report that outcome explicitly and give the supported
visibility option rather than declaring normal-picker acceptance.

Check whether the destination supports the requested model and required tools; inherited model,
permission or connector settings do not prove availability under the new login. If adjustment is
needed, preserve the user's model preference or ask when a meaningful substitution is required.
Do not silently downgrade or carry over permission grants.

Verification has levels: stored data, native history readback, visible/openable destination, and
successful continuation. Name the level actually tested. Reading an idle fork proves history
loads, not that a new model response succeeds. A copy request alone does not authorize starting
repository work or an inference turn. If continuation is authorized, send a bounded prompt that
does not change project files, wait for its outcome, and verify it did not hit a new access/model
error. Otherwise give the exact resume/open path and state that continuation was not run.

Report the new session ID/link and where to open it, any missing dependencies/history, and any
remaining acceptance step. Use the current runtime's supported navigation/resume command. Keep
private evidence outside Git. A failed verification leaves the copy incomplete: diagnose the
specific gap and repair it within scope, or explain the blocker without claiming success.
