# Public skills

Reusable skills for coding agents. Each skill is self-contained under `skills/<name>/`, with its
own instructions and any helper scripts or references. MIT licensed; see [LICENSE](LICENSE).

## Available skills

| Skill | Purpose | Status |
| --- | --- | --- |
| [resume-find-multi-account](skills/resume-find-multi-account/SKILL.md) | Find local Codex conversations across accounts; resume existing chats or natively fork selected cross-account history | Preview |
| [speed-reader](skills/speed-reader/SKILL.md) | Present text as an interactive, themed one-word-at-a-time reader in chat or offline HTML | Preview |

## Install a skill

Ask Codex's built-in installer:

```text
$skill-installer install skills/resume-find-multi-account from jd-d/public-skills
$skill-installer install skills/speed-reader from jd-d/public-skills
```

Or copy the complete `skills/resume-find-multi-account` folder into
`~/.agents/skills/resume-find-multi-account`, keeping its `scripts/` and `references/` subfolders.
Invoke `$resume-find-multi-account`. For Speed Reader, copy the complete `skills/speed-reader` folder
instead and invoke `$speed-reader`. If the skill catalogue does not refresh, start a fresh chat.

The helper needs Python 3.10+ with SQLite support and uses only the standard library. No API key
or AgentsView installation is required for local Codex discovery. AgentsView is optional for
full-text archive search and Markdown exports. Native copying needs suitable Codex runtime tools.

## Resume across accounts

List recent sessions from accessible local stores, newest first across accounts. Select a thread:

- Already in the active account: resume it normally using `/resume`; no fork is created.
- Verified different account: use an interactive native fork, retaining the original directory.
  The skill provides the child ID, `/resume <id>` when supported, and `codex resume <id>` as fallback.
- Unknown ownership: resolve it before copying. Account hashes are not verified email labels.

The helper itself only discovers/exports; the agent chooses and verifies native operations.
It does not enumerate remote-only accounts, modify ownership records, or migrate ChatGPT web chats.

```text
python skills/resume-find-multi-account/scripts/find_threads.py recent --no-archive --limit 5 --json
```

Use `CODEX_HOME` or repeat `--codex-home` for other known local Codex stores. `--no-archive` makes
no AgentsView requests. Outputs are private metadata; keep real titles, IDs and paths out of issues.

## Speed Reader

Convert permitted text, accessible articles or documents into an interactive rapid serial visual
presentation (RSVP) reader. The skill prefers inline interactive rendering when the host supports
it; the standalone HTML fallback runs in a JavaScript-capable browser without a server.
The bundled Python 3.10+ generator uses only the standard library. The reader offers speed, seek,
play/pause, independent color themes, fonts, text size and optional punctuation pauses.

```text
python skills/speed-reader/scripts/build_reader.py --input article.txt --output reader.html --format html --theme sepia --font palatino --wpm 300
```

The generator and the reader make no network requests and use no external fonts or persistent
browser storage. The surrounding agent's extraction and rendering are separate operations.
Generated HTML embeds the full selected text and source label in unencrypted form: **do not commit
or publicly share actual inputs or output readers unless authorized**. Use private scratch paths,
and keep signed URLs and credentials out of attribution labels. The themed reader's generator
and playback logic have been tested; browser/client compatibility still requires live acceptance.

## Compatibility and privacy

Windows native fork/resume was user-confirmed on Codex CLI 0.169.0. macOS/Linux native handoff and
future Codex storage/API changes require further acceptance. Python tests run on Windows/Linux;
they do not prove native model, UI or account-switch behavior. Read the
[focused review](REVIEW.md) before relying on the preview. Runtime capability checks remain part
of the skill; it does not blindly transplant databases or promise writer-lock release.

## Develop and test

```text
python -m unittest discover -s tests -v
```

Tests use synthetic SQLite records and loopback HTTP fixtures. CI runs Windows/Linux with Python
3.10 and 3.13. Do not add real session data, credentials, personal paths or generated caches.
New skills belong alongside the existing skill, with their dependencies and privacy boundaries
documented. Releases provide a standalone skill ZIP, file manifest and SHA-256 checksum.
