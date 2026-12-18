Knowledge layer adopted for Kaminari on 2026-12-18 as a local, standard library only tool.

## Tool and docs

- `tools/knowledge/kaminari_knowledge.py`: append-only SHA-256 evidence store in `.knowledge/knowledge.db`, typed claim graph with `proves`, `contradicts`, `supersedes` and `named_by`, FTS5 plus graph retrieval, the pilot validator and the one-claim slice helper.
- `tools/knowledge/kaminari_probes.py`: read only probes for VERSION, the changelog, Cargo.lock cookie and serde_json versions, docs, Tauri commands, migrations, the vault index and the knowledge tests.
- `docs/KNOWLEDGE-LAYER.md` and `docs/KNOWLEDGE-LAYER-USAGE.md`: architecture, guarantees, gaps and the per-slice workflow.

## Pilot

Command: `py tools/knowledge/kaminari_knowledge.py --db .knowledge/knowledge.db validate`

Slice claim `knowledge.tests` count is proven by the `knowledge_tests` probe against `tools/knowledge/test_kaminari_knowledge.py`.

## Process rule

Every future slice emits exactly one machine readable typed claim with evidence through `kaminari_knowledge.py slice`, then runs `ingest` and `validate` before the slice is called done. `.opencode/skills/kaminari-orientation/SKILL.md` records the rule.

Embeddings are not installed because no local model exists. `status` documents that gap. No network call was made and nothing was uploaded.
