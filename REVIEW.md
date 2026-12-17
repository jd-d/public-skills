# Focused privacy and portability review

Review date: 2026-11-17. Scope: the allowlisted preview package, helper, skill and synthetic tests.
This is a source/runtime review, not a guarantee against every possible vulnerability.

## Findings addressed before packaging

| Finding | Change | Evidence |
| --- | --- | --- |
| Archive redirects could forward queries or bearer headers beyond loopback | Reject HTTP redirects and credential-bearing/non-HTTP base URLs | Synthetic local redirect test checks no redirected request occurs |
| Shared temporary pick cache stored chat titles | Use per-user state, atomic replacement, IDs/numbers only | Cache-content regression test |
| Unix path casing was folded like Windows | Preserve POSIX case; normalize Windows/WSL aliases | Path-boundary and case tests |
| An untrusted export date could become a path prefix | Validate an ISO date or use `undated` | Export remains within requested output directory |
| PowerShell launcher assumed on every platform | Limit ps1 launchers to Windows, allow native executable or manual startup | Source inspection; non-Windows native launcher not live accepted |
| Installed skill depended on a separate helper in a private checkout | Bundle helper under the distributable skill's scripts directory | Extracted-package test run and local-only CLI smoke test |

## Privacy boundaries

- No account credentials, local settings, runtime exports, archive data, binaries or Git history
  are in the allowlisted package. Fixtures use synthetic account names and paths.
- The helper reads `state_5.sqlite` with SQLite `mode=ro`, verifies required columns, and reports
  unknown schema/ownership. It does not modify Codex state or read auth files.
- Listings contain private titles, directories and session IDs. Fingerprints are stable hashes,
  not anonymous identities. User-requested exports contain full source conversations and metadata.
- Optional AgentsView calls stay on a configured loopback HTTP(S) endpoint, bypass proxies and
  reject redirects. `--no-archive` avoids even localhost archive requests. No telemetry is added.
- Pick state is private per-user application data, not package content. Atomic replacement avoids
  writing through a pre-existing cache-file symlink. Existing parent directory permissions remain
  the operator's responsibility; the tool is not a hostile-local-user isolation boundary.
- Native fork/resume is performed by the agent only after selection and current-account checks.
  Other accounts are searched only through accessible local stores, not remote login enumeration.
- Normal model/tool context may include listed metadata. Helper network isolation does not promise
  that the surrounding AI client is offline.

## Portability and residual limits

| Area | Preview support and limit |
| --- | --- |
| Python | 3.10+, standard library and SQLite; no pip installation needed for the helper/tests |
| Database | Explicitly inspected local `state_5.sqlite`; future filenames/schemas require adaptation |
| Account identity | Fingerprints or unknown; native account identity is needed before same/cross-account routing |
| Native operations | Tool names and lifecycle behavior are version-dependent; runtime discovery is required |
| Codex version | CLI 0.169.0 Windows fork/resume user-confirmed; inline resume source-checked |
| macOS/Linux | Portable Python design and case-sensitive paths; native handoff acceptance remains pending |
| AgentsView | Optional local service; recent archive enrichment is capped at 200 with more-page reporting |
| Discovery coverage | All accessible local owners, not every remote account/chat; local term search is title/path only |
| Multiple stores | Exact-ID duplicates can exist across stores; resolve home/ownership conflicts before copying |
| Lock behavior | Lock-file presence alone is inconclusive; close tooling is optional; actual contention can block resume |
| Runtime files | Forking does not restore missing attachments, project files, credentials or running terminals |
| Publication | A ZIP is prepared locally; no repository, release or external upload is created |

## Release decision

Suitable for a public **preview**, subject to the owner's approval of the final package and review.
Keep the version/platform limitations prominent. Stable release requires broader native runtime
acceptance. See the accompanying manifest for the exact allowlisted bytes and the SHA-256 file
for the archive checksum. A pattern scan is supporting evidence, not proof of absence of secrets.

## Speed Reader public preview (2026-12-17)

- Allowlist: skill instructions, generic UI metadata, the original HTML/CSS/JavaScript template,
  standard-library Python generator, and synthetic regression tests. No personal skill directory
  identifiers, account data, source documents, exported chats, populated reader pages, generated
  caches, original private repository history, or platform-generated icon are included.
- Manually inspected the allowlisted files and scanned for credential patterns, personal identifiers,
  private paths, and runtime identifiers. No such content was found. Pattern matching supports
  the review but cannot guarantee the absence of all secrets.
- The generator opens only the explicitly selected input and output and the bundled template.
  The reader has no network calls, telemetry, external resource loading, cookie access or persistent
  browser storage. The surrounding agent or host may still process the source text.
- Untrusted text is embedded as escaped JSON and displayed as text, not executable markup.
  Synthetic tests check script-tag breakouts, title/source escaping, no network/storage APIs,
  expected output formats/settings, and rejection of empty text or invalid settings.
- Generated files contain the full selected text, title and source label in unencrypted form. Treat
  these as private data, not distributable skill assets. The skill explicitly warns against sharing
  or committing them and against including signed URLs, credentials or sensitive attribution.
- All 18 repository unit tests passed locally (13 existing, 5 new). The themed playback controls
  were also logic-tested separately. The current themed interface has not been live-tested in a
  browser; inline rendering depends on host capabilities. Suitable as a public preview, not a
  blanket security audit or client-compatibility guarantee.
