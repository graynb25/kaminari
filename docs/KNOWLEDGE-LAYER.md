# Knowledge layer architecture

Status: local pilot, 2026-12-13. No network access, no upload and no change to
existing vault notes or application behavior. This document describes the
machine layer that sits beside the Obsidian vault, the guarantees it keeps and
the gaps it still has.

Adoption status: installed on main via PR #43 (67fb80e) and PR #44 (6788385).
Main CI runs 50367258963 and 50371857273 succeeded. 8 knowledge tests pass;
validate reports 5 match.

## 1. Why this layer exists

The vault is a good human map: short distilled notes, a machine index and a hub
topic map. It is not an evidence store. It has no content hash, no append-only
record, no typed relation and no automated check that a statement in a note
still matches the repository it came from.

Kaminari is at `VERSION` 0.30.1. The repository stays
authoritative, but nothing notices when a current note goes stale. This layer adds that
notice without replacing the vault.

The three machine layers, in order:

1. An immutable evidence store with provenance and content hashes.
2. A typed graph with `proves`, `contradicts`, `supersedes` and `named_by`.
3. Local semantic retrieval, with embeddings only after provenance works.

Embeddings are not installed. Retrieval is graph plus SQLite keyword search
until a local model exists.

## 2. What exists

### 2.1 Paths

| Layer | Path | Role |
|---|---|---|
| Vault root | `D:\Data\OBSD\OpenChamber\OpenChamber` | Obsidian vault |
| Project folder | `Kaminari Project` | The project notes, index and hub |
| Machine index | `Kaminari Project\index.json` | Array of note records |
| Hub | `Kaminari Project\00 Index.md` | Topic map and cluster links |
| Write-back helper | `.opencode\skills\kaminari-orientation\vault-note.ps1` | Creates or updates note, index entry and hub row |
| Project orientation skill | `.opencode\skills\kaminari-orientation\SKILL.md` | Project facts and process rules, git ignored |
| Repository | `D:\Data\Dev\Open Projects\kaminari` | Authoritative for code, tests, decisions and evidence |
| Repository docs | `docs\*.md` plus `ARCHITECTURE.md`, `README.md`, `CHANGELOG.md`, `VERSION` | Source docs selected for the pilot |
| Local store | `.knowledge\knowledge.db` | SQLite evidence, claims, graph and validations, git ignored |

The pilot ingested 42 records and extracted 162 claims.

### 2.2 Note format

Every managed note has YAML frontmatter with this shape:

```yaml
---
id: knowledge-layer-adopted
title: Knowledge layer adopted
tags: [knowledge, evidence, validation, tooling]
summary: "One line summary."
source: "docs/KNOWLEDGE-LAYER.md ..."
evidence: "validator output ..."
updated: 2026-12-13
---
```

The body is Markdown. The helper appends `Back to [[00 Index]].` and
`Cluster: [[...]].` when it writes a note. `index.json` is a JSON array with
`id`, `title`, `path`, `tags`, `summary`, `source` and `updated`. The hub is a
Markdown note with a topic map table. The helper is the only supported write
path for the note, the index entry and the hub row.

## 3. The three machine layers

### 3.1 Layer one: immutable evidence store

The tool is `tools/knowledge/kaminari_knowledge.py`, Python standard library
only. The default store is `<repo>\.knowledge\knowledge.db`, which is git
ignored. The schema has five core tables.

| Table | Purpose |
|---|---|
| `evidence` | One row per exact byte sequence ingested |
| `claims` | One row per structured claim, with line provenance |
| `validations` | One row per probe result against one claim |
| `entities` | Typed graph nodes |
| `relations` | Typed edges between entities |

`evidence` records `sha256`, `kind`, `source_path`, `source_rel`, `title`,
`content`, `byte_size`, `line_count`, `collected_at`, `source_mtime`,
`commit_sha`, `supersedes_evidence_id`, `superseded_by`, `status` and
`meta_json`. The SHA-256 is over the exact file bytes. Re-ingesting the same
bytes returns the existing row and adds nothing. A changed file creates a new
row, marks the old row `superseded` and records `supersedes_evidence_id`. Old
content is never updated.

SQLite triggers enforce this:

- `evidence_content_immutable` aborts an update to a content or provenance
  column.
- `evidence_no_delete` aborts a delete.
- `claim_content_immutable` aborts an update to claim content.
- `claim_no_delete` aborts a delete.

Only `status`, `superseded_by` and `supersedes_claim_id` can change after
insert. Those are append-only corrections, not overwrites.

Repository docs record the last commit that touched the path and whether the
worktree copy was dirty at ingest time. Vault notes have no commit because the
vault is not a git repository; they record the file mtime and the ingest time.

### 3.2 Layer two: typed graph

`rebuild_graph` derives the graph deterministically from active evidence,
claims and validations. It is safe to run after every ingest.

Entity types:

| Type | Example key | Source |
|---|---|---|
| `note` | `note:knowledge-layer-adopted` | Vault note, hub, index or repo doc |
| `claim` | `claim:117` | One extracted claim |
| `mechanic` | `mechanic:playback` | Fixed Kaminari vocabulary |
| `session` | `session:knowledge-layer-adopted` | Slice manifest or validation run |
| `commit` | `commit:076c129` | Commit hashes cited by a note |
| `id` | `id:2301014` | Saved numeric ids |

Relations:

| Relation | Meaning |
|---|---|
| `proves` | A note or validation session supports a claim |
| `contradicts` | A validation session measured a different value |
| `supersedes` | A newer evidence record or claim replaced an older one |
| `named_by` | An entity is named by a note, or a claim is sourced by a note |

### 3.3 Layer three: retrieval

Retrieval is graph plus keyword now. SQLite FTS5 indexes the full evidence
text. The query path:

1. Tokenize the task query and drop stopwords.
2. Rank evidence by FTS5 bm25 and token coverage.
3. Rank claims by token matches in `claim_key`, subject and quote, by pilot
   key, by confidence and by an attached validation.
4. Expand one graph hop from the matching claim and named entities.
5. Print evidence excerpts, grouped claims with provenance and validation
   flags, matching entities and graph edges.

No embeddings are used. `status` checks for a local runtime and model cache and
reports the exact gap. Nothing is downloaded.

## 4. Claims and the pilot validator

### 4.1 Claim extraction

Three rule-based extractors run on note and doc body text:

- `version-v1`: `VERSION x.y.z` statements.
- `migration-v1`: checked-in migration file names such as
  `0008_anime_entry_map.sql`.
- `doc-path-v1`: backticked `docs\*.md` references.
- `numeric-unit-v1`: number plus unit pairs such as tests, commands,
  migrations, files, lines, rows, docs, notes, entries and episodes.

It records the claim key, subject, predicate, value, unit, confidence, source
path, source line, quote, observed timestamp and commit. It skips frontmatter
and aggregate Markdown table rows. Confidence is read from the surrounding
text: `PROVEN`, `INFERRED`, `UNKNOWN`, `OWNER RULE`, otherwise `asserted`.

### 4.2 Probes

`tools/knowledge/kaminari_probes.py` is read only.

| Probe | What it reads | Values |
|---|---|---|
| `version` | `VERSION` | Version string |
| `changelog` | `CHANGELOG.md` | First version heading |
| `migrations` | `src-tauri\migrations\*.sql` | File names and count |
| `docs` | `docs\*.md` | File names and count |
| `commands` | `src-tauri\src\**\*.rs` | `#[tauri::command]` function names and count |
| `vault` | `Kaminari Project\index.json`, notes, hub | Index entries, note files, hub rows |
| `knowledge_tests` | `tools\knowledge\test_kaminari_knowledge.py` | Test function names and count |
| `cargo` | `src-tauri\Cargo.lock` | cookie and serde_json versions |

No source file is written. No token, server URL or personal data is read or
stored. The vault probe reads the project folder only.

### 4.3 Pilot results

Pilot run on 2026-12-18 after the knowledge layer was added:

- 42 evidence records, 0 superseded.
- 162 active claims.
- Command probes: VERSION 0.30.1, changelog 0.30.1, 8 migrations, 22 docs,
  86 Tauri commands, 13 vault index entries, 13 note files, 12 hub rows, 2
  Cargo.lock dependencies and 8 knowledge tests.
- 4 validation rows: 4 `match`, 0 `mismatch`, 0 `unverifiable`.

| Status | Expected | Observed | Claim | Source |
|---|---:|---:|---|---|
| match | 0008_airing_schedule.sql | present | migration.file | `docs/PLAN-AIRING-SCHEDULE.md:155` |
| match | 1.0.157 | 1.0.157 | serde_json.version | `knowledge/slices/cargo-audit-serde-json-20261218.json` |
| match | 0.18.3 | 0.18.3 | cookie.version | `knowledge/slices/dependabot-cookie-0-18-3-20261218.json` |
| match | 8 | 8 | knowledge.tests | `knowledge/slices/knowledge-layer-adopted.json` |

The `version` pilot claim found no documented `VERSION` statement in note or doc
body text, so it was not validated. The only `VERSION` statement in the vault is
inside note frontmatter, which the extractor skips. No stale version statement was
found.

## 5. Slice write-back helper

`kaminari_knowledge.py slice` emits one machine-readable JSON manifest per slice
at `knowledge/slices\<slice-id>.json`, plus an optional body file. The manifest
has a schema version, the slice id, title, summary, source, evidence, tags,
cluster, exactly one typed claim and a `vault` block with the exact
`vault-note.ps1` command.

The rule is enforced by the tool: a Kaminari slice must have exactly one
`--claim` and a non-empty `--evidence`. The manifest is idempotent: the same
inputs produce the same bytes and report `unchanged`; different content is
refused unless `--force` is given.

The manifest is ingested as a `slice` evidence record on the next `ingest`. Its
claim is loaded with `extractor = slice-manifest-v1`, a session entity is
created and the graph links the session to its claim. The vault note itself is
still written by `vault-note.ps1`, so the note, index entry and hub row stay in
step with the existing workflow.

## 6. Proved versus gap

Proved in this pilot:

- The evidence store is append-only, hashed and corrects by supersession. A
  test proves content updates and deletes are refused.
- Re-ingesting unchanged files is idempotent. A changed note creates a new
  evidence row, marks the old one superseded and links the new claim to the
  old.
- Claim extraction stores source path, line, quote, timestamp and commit where
  available, with a confidence label.
- The typed graph has note, claim, mechanic, session, commit and id entities,
  and all four required relations.
- The pilot re-derived the current VERSION, the migration inventory, the docs
  inventory, the Tauri command set and the vault counts from the actual
  sources. It found two stale version statements.
- Eight standard library tests pass.
- The slice helper is idempotent, guarded, and requires exactly one claim with
  evidence.
- The local store is git ignored and no vault content with personal data is
  copied into the repository.

Gaps and limits:

- Embeddings are not implemented because no local model or runtime is
  installed. Retrieval is graph plus keyword. The exact checks are in `status`.
- Claim extraction is rule based. It captures version, migration, doc path and
  number plus unit statements, not every semantic claim. A sentence without a
  unit, or a version written without the word VERSION, may be missed.
- The validator has no date awareness. A historical statement that the
  0.166.0 release happened earlier is reported as a mismatch against the
  current VERSION.
- Entity extraction is heuristic. The graph is a discovery aid, not a proof of
  entity identity.
- The vault has no git history, so vault evidence has mtime and ingest time,
  not a commit.
- The store is local to one machine. There is no sync, merge or multi-user
  conflict resolution.
- Validation is a manual or lead-run check, not a CI gate.

## 7. Privacy and boundaries

- All ingested data stays local. The database is under `.knowledge\` and is git
  ignored. No network call is made by the tool.
- Only repository docs, the vault project folder and slice manifests are
  ingested. Source packs, extension secrets, media server URLs, tokens and user
  libraries are not.
- The tool never writes to the vault or the repository. The vault helper is a
  separate, explicit step.
- No model is downloaded. No telemetry is sent.

## 8. Reproduce

From the repository root:

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db init
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db ingest
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db validate
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db query "VERSION release"
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db graph --stats
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db status
```

`ingest` defaults to the vault root `D:\Data\OBSD\OpenChamber\OpenChamber`, the
project folder `Kaminari Project`, the repository `docs\*.md` and four root
files. Use `--vault-root`, `--project-folder`, `--no-vault`, `--no-repo` and
`--no-slices` to scope a run. Use `--db` to put the store elsewhere.

## 9. Files in this pilot

- `tools/knowledge/kaminari_knowledge.py`: CLI, schema, ingest, claims, graph,
  validation, retrieval, slice helper and status.
- `tools/knowledge/kaminari_probes.py`: read only source probes.
- `tools/knowledge/test_kaminari_knowledge.py`: eight standard library tests.
- `docs/KNOWLEDGE-LAYER.md`: this document.
- `docs/KNOWLEDGE-LAYER-USAGE.md`: usage and per-slice workflow.
- `knowledge/slices/knowledge-layer-adopted.json` and `.body.md`: the slice
  manifest and the vault note body.
- `.gitignore`: adds `.knowledge/`.

The database and validation outputs under `.knowledge\` are derived local
artifacts and are not committed.
