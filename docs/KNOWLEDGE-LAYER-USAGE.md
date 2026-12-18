# Knowledge layer usage and per-slice rule

This is the operator guide for the local knowledge layer. The architecture and
the proved versus gap split are in `docs/KNOWLEDGE-LAYER.md`.

## 1. Quick start

Requirements: Python 3.11 or newer. The tool uses only the standard library:
`sqlite3`, `hashlib`, `json`, `subprocess` and `pathlib`. No package install is
needed.

From the repository root:

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db init
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db ingest
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db validate
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db status
```

The store lives at `.knowledge/knowledge.db` by default and is git ignored.
The first ingest takes a few seconds for about a hundred records. Validation is
fast because every probe reads local files only.

## 2. Command reference

### init

Creates the SQLite schema and the FTS5 keyword index. It is idempotent.

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db init
```

### ingest

Reads the vault notes, the hub, `index.json`, the repository docs, the root
files and the slice manifests. Each file is hashed with SHA-256. Identical
bytes are skipped. A changed file creates a new evidence row and marks the old
row superseded; no content is overwritten.

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db ingest
```

Options:

| Option | Default | Meaning |
|---|---|---|
| `--vault-root` | `D:\Data\OBSD\OpenChamber\OpenChamber` | Vault root |
| `--project-folder` | `Kaminari Project` | Folder under the vault root |
| `--no-vault` | off | Skip vault notes, hub and index |
| `--no-repo` | off | Skip repository docs and root files |
| `--no-slices` | off | Skip `knowledge/slices/*.json` |

Selected repository sources are `docs\*.md`, `ARCHITECTURE.md`, `README.md`,
`CHANGELOG.md` and `VERSION`. The tool does not ingest source packs, extensions,
media libraries or any secret.

### validate

Runs the read only probes and compares documented pilot claims with fresh
measurements. It writes one validation row per selected claim and creates a
validation session entity in the graph. Re-running with unchanged measurements
adds no duplicate rows.

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db validate
```

Every active slice claim is validated too. A claim key without a probe is
recorded as `unverifiable` with the reason, never as a pass.

### query

Graph plus keyword retrieval over the active evidence and claims. It prints
ranked evidence excerpts, grouped claims with source path and line, the latest
validation for each claim, matching entities and graph edges.

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db query "VERSION release"
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db query "migration 0008 anime entry map"
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db query "playback proxy subtitles"
```

Add `--limit` to change the evidence count. Add the global `--json` before the
subcommand for machine readable output.

### graph

Inspect entities and relations.

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db graph --stats
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db graph --entity "mechanic:release"
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db graph --entity "migration" --relation named_by
```

### status

Prints store counts, validation counts, FTS availability and the exact local
embedding gap.

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db status
```

The embedding block lists each check it made: Python modules, the `ollama`
executable and three model cache paths. It never starts a server, never calls
the network and never downloads.

### slice

Write one machine readable slice manifest plus an optional body file.

```powershell
py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db slice `
  --slice-id "example-slice" `
  --title "Example slice" `
  --summary "One line summary." `
  --source "docs/EXAMPLE.md" `
  --evidence "validator output or test command" `
  --tags "verification,example" `
  --cluster "Cluster Verification and gates" `
  --body-file "path\to\body.md" `
  --claim "knowledge.tests|Kaminari knowledge tests|count|8|tests|proven"
```

The manifest goes to `knowledge/slices\example-slice.json`. The body goes to
`knowledge/slices\example-slice.body.md`. Same inputs produce the same bytes
and report `unchanged`; different inputs are refused unless `--force` is given.
Add `--dry-run` to print the manifest and the vault command without writing
anything. The command prints the exact `vault-note.ps1` invocation to run. That
helper still owns the note, index entry and hub row.

Exactly one `--claim` is required for a Kaminari slice. `--evidence` must be
non-empty. Claim spec fields are
`key|subject|predicate|value|unit[|confidence]`. Use a typed key that a probe
can measure when the claim is numeric or a named file.

## 3. Per-slice rule

Every future Kaminari slice follows this rule. A slice is not done until all of
it is true.

1. Finish the repository change and its own evidence. The repository remains
   authoritative.
2. Emit exactly one machine readable typed claim with the slice helper,
   including where the claim came from in `--evidence`.
3. Run `ingest` and `validate`. Record every `match`, `mismatch` and
   `unverifiable` result in the slice report. A mismatch is a finding, not a
   pass.
4. Run at least one `query` that a future session would ask.
5. Write the vault note with `vault-note.ps1`, `-DryRun` first, then apply.
6. Read back the note, its `index.json` entry and its hub row.
7. Commit only code, docs and the slice manifest. Never commit `.knowledge/` or
   the database.

The `kaminari-orientation` skill carries the same rule for every session.

## 4. Migration path

### Phase 0: keep the vault as it is

No note format change, no index migration, no new plugin. The helper stays the
only write path. This phase is already in place.

### Phase 1: shadow ingest and validate

Add the tool and run it beside the vault. Ingest the notes and docs, then
validate the pilot claims. This is the pilot in `docs/KNOWLEDGE-LAYER.md`.
Acceptance:

- every note and doc is represented by a hashed evidence row;
- re-running ingest is a no-op for unchanged files;
- the pilot values re-derive from the actual sources;
- any mismatch is written down with its source line.

The pilot passes with two mismatches, both stale 0.166.0 version statements.
One is a hub summary that should be corrected. One is true history.

### Phase 2: per-slice write-back

For each accepted slice, emit one manifest claim and keep using the vault
helper for the human note. Add probes only for claims that are cheap to
re-read and worth defending. Start with numbers that drive decisions: counts,
coverage percentages and gate results. Do not add a probe for every sentence.

### Phase 3: optional local embeddings

Only when a local model is already installed. The gate is:

- a local embedding runtime is present;
- a model file is present locally;
- no network access is needed to load it;
- the same evidence and claim rows are the source of the vectors.

The current tool reports no such runtime or cache. Do not download one as part
of this layer.

### Phase 4: adopt across projects

For each project, put the tool in the repository or a shared local tools
folder, set the vault root and project folder, run `init`, `ingest` and
`status`, adapt the pilot claims and probes, and keep the store local and git
ignored. Do not copy one project's database into another.

## 5. Troubleshooting

### The DB is stale after a slice

Run `ingest` again. It is additive: unchanged files are skipped, changed files
create a new evidence row and the old row becomes `superseded`. Do not delete
the DB to pick up a change.

### The DB is corrupt or the schema changed during development

The store is derived. Stop the tool, remove `.knowledge\knowledge.db` and its
`-wal` and `-shm` files, then `init` and `ingest` again. This is a local
rebuild, not a data loss event for the repository or the vault.

### A version claim is reported as a mismatch

The note may be a historical snapshot. Read the source line before deciding.
A hub row that belongs to a dated note can be accurate history. A sentence
that records an old release is history too, and the validator has no date
awareness. Correct only the text that is meant to describe the current state,
through the vault helper and the normal review.

### Historical version claims

A version statement can be accurate for its date and still differ from the
current VERSION. The validator compares every version claim with the current
file, so it reports dated snapshots as `mismatch` too. Triage each one by
reading the source line and the note date. Do not edit historical vault text
just to make the validator green. If the text is meant to describe the current
state, correct it through the vault helper. If it is a dated record, leave it
and write down why. An as-of qualifier in the claim extractor is a known gap.

### A slice claim is unverifiable

No probe exists for its key. Either use a key the probes measure, or record the
gap in the slice report. Do not label a claim proven because it appears in a
note.

### Personal data concerns

The store contains vault notes and repository docs, which are already local and
reviewed. It does not contain media library contents, server URLs, tokens or
account ids. Keep `.knowledge\` out of git and out of any upload.

## 6. Tests

```powershell
py -m unittest discover -s tools/knowledge -p "test_*.py" -v
```

The eight tests cover hashed idempotent ingest, content immutability, changed
note supersession, graph and query, validation plus contradiction edge, probe
value composition, slice idempotence and the single claim guard, and the
embedding gap. They use temporary folders and no real vault or library data.
