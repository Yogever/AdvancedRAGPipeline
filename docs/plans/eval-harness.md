# Plan — Evaluation Harness for RAGService

Distilled from a design discussion on 2026-07-04. Goal: measure retrieval and
answer quality against a golden set, so pipeline changes (chunking, `top_k`,
embedding model, reranking) get validated with numbers instead of vibes. This
is a personal learning epic (evaluation-driven development for LLM systems),
not tied to a specific ADR yet — RAG-5 below is expected to produce one.

Scoped to the fixed-chain query path (`RAGService._query_fixed`) first —
highest-traffic, simplest to ground truth. Agent mode and the Research
Assistant graph are explicitly out of scope until this works end to end.

## Tickets

### RAG-1 — Build the golden dataset
Curate 30–50 question/reference pairs from real vault content, each tagged
with the ground-truth relevant chunk(s). Store as a versioned fixture
(`tests/fixtures/eval/golden_set.json`). Include a deliberate slice of
"not in my notes" questions to test the fixed prompt's refusal behavior.
**Status: DONE (2026-07-04) — 38 examples authored and live-verified,
spanning both `obsidian` (34) and `science_book_md` (4) now that the bug
below is fixed. Composition: 32 single_hop, 2 multi_hop, 4 refusal.**
Acceptance criterion met (≥30). See "RAG-1 — decided" below for the
resolved format and authoring process.
*Acceptance:* ≥30 examples spanning direct lookup / multi-chunk synthesis /
refusal cases. **Met.**

**Bug found 2026-07-04, fixed 2026-07-04 — `science_book_md` source
attribution.** Live-testing the real retrieval path (`RAGService`'s
retriever, shared by both `query` and `agent` CLI modes) showed every
`science_book_md` chunk resolving to `source_id="unknown"` and
`source_type="unknown"` via `RetrievedChunk.from_document`
(`src/shared/models/retrieved_chunk.py`). Root cause, traced via git history:
commit `ad06db1` moved `VectorStore.upsert` (`src/shared/vectorstore.py`)
from a flat payload shape to nesting `source_id`/`source_type`/`chunk_index`
under a top-level `"metadata"` key (matching `RetrievedChunk` and
`QdrantVectorStore`'s default `metadata_payload_key="metadata"`), but the
`science_book_md` points already in Qdrant predate that commit and were never
reprocessed since (no docker-compose service runs the markdown_folder/
science_books adapters — they were indexed via a one-off manual run and left
frozen). This wasn't only an eval problem — the CLI was collapsing all
science-book source attribution into `"unknown"` in real answers.

Investigating the fix surfaced two more bugs from the same root cause
(`ad06db1` didn't update everything that assumed the old flat shape):
`VectorStore.has_records`/`delete_by_source` still filtered on a bare
`"source_id"` key, which only matches the old flat schema — so the
delete-before-reindex step (ADR 0003) was silently a no-op for every
Obsidian note re-indexed since that commit. And `upsert`'s point IDs were
`abs(hash(record_id)) % 2**63`, using Python's per-process-randomized
`hash()` (confirmed: 3 different values for the same string across 3
process runs, `PYTHONHASHSEED` unset everywhere) — meaning concurrent
workers or a restart could assign different IDs to the "same" chunk,
defeating upsert-based overwrite.

**Fix applied:** `src/shared/vectorstore.py` — filter keys corrected to
`metadata.source_id`; point IDs now `uuid.uuid5(uuid.NAMESPACE_URL,
record_id)` (stable across processes); `scripts/migrate_science_book_payloads.py`
rewrote all 1031 legacy flat-shape points to the nested shape in place via
Qdrant's `overwrite_payload` (existing point IDs and vectors reused, no
re-embedding, no Mongo change — collection point count unchanged at 1216
before/after). Verified live: science-book queries now resolve real
`source_id`/`source_type` instead of `"unknown"`.

### RAG-2 — Retrieval metrics (depends on RAG-1)
**Status: DONE (2026-07-04).** `src/eval/metrics.py` — pure functions
(`is_relevant`, `recall_at_k`, `reciprocal_rank`, `ndcg_at_k`,
`compute_retrieval_metrics`, `aggregate_metrics`), graded by the golden
set's `source_id` + snippet-containment rule, no Qdrant dependency. 16 unit
tests in `tests/eval/test_metrics.py`. `src/eval/runner.py` builds the real
retriever (same pattern as `RAGService`) and feeds the golden set's 34
non-refusal questions through it. `tests/eval/test_golden_set_metrics.py`
(marked `@pytest.mark.live`, needs the stack up) is the acceptance test —
current numbers against the live collection:
Recall@1 0.735, Recall@3 0.941, **Recall@5 1.000**, MRR 0.858, nDCG@5 0.927.
Recall@5 = 1.0 matches the per-example live verification every example in
the golden set already passed during authoring (RAG-1).
*Acceptance:* `pytest` target prints Recall@1/3/5, MRR, nDCG@5 against the
live collection. **Met.**

### RAG-3 — LLM-as-judge for answer quality (depends on RAG-1)
Rubric: groundedness, relevance, refusal-correctness. Judge via structured
output (Pydantic + `with_structured_output`), using a model different from
the one under test to avoid self-grading bias.
*Acceptance:* judge output is schema-valid on every run across the full set.

### RAG-4 — Repeatable regression runner (depends on RAG-2, RAG-3)
**Status: DONE for retrieval (2026-07-04); answer-quality section still
open, blocked on RAG-3.** `python -m eval run` — `src/eval/__main__.py`
loads the golden set, builds the retriever via the same
`shared.retriever.build_retriever` `RAGService` uses, runs retrieval
metrics, prints them, and writes a timestamped/git-sha'd JSON report to
`tests/fixtures/eval/reports/` (`src/eval/report.py`). Deliberately exercises
retrieval only, not the full `RAGService.query()` — no LLM/session-logging
calls needed for a retrieval-only report; revisit once RAG-3 adds
answer-quality scoring (which does need real generated answers). Report
schema is additive so an `answer_quality_metrics` section can be added later
without restructuring.
*Acceptance:* two consecutive runs with no code changes produce stable
retrieval numbers. **Met** —
`tests/eval/test_regression_runner.py::test_two_consecutive_runs_produce_stable_retrieval_numbers`
(marked `@pytest.mark.live`) asserts two back-to-back `run_retrieval_eval`
calls return identical metrics.

### RAG-5 — Prove it detects real change (depends on RAG-4)
Baseline `main`, make one real change (`knowledge_top_k`, or a chunking
parameter in `adapters/chunker.py`), confirm metrics move as expected.
Write up as a short ADR: before/after table, decision made.
*Acceptance:* ADR committed with the metrics table.

### RAG-6 — CI gate (stretch, depends on RAG-4)
Cheap retrieval-only subset in CI, failing if Recall@5 drops beyond a
committed threshold.
*Acceptance:* an intentional regression is caught before it's reverted.

## RAG-1 — decided (2026-07-05)

Resolving the open questions below into an actual schema, following this
project's own "assumed — veto if wrong" convention (see
`research-continuations.md`).

**Schema**, one object per example in `golden_set.json`:

```json
{
  "id": "q001",
  "question": "...",
  "category": "single_hop | multi_hop | refusal",
  "vocabulary_match": "verbatim | paraphrased",
  "topic_area": "e.g. distributed-systems",
  "source_type": "obsidian | science_book_md",
  "expected": [
    {"source_id": "vault/path/note.md", "snippet": "distinctive phrase expected in the correct chunk"}
  ],
  "key_facts": ["atomic fact the answer must state", "..."],
  "notes": "authoring notes, e.g. deliberately reworded vocabulary",
  "created_at": "2026-07-05",
  "verified_at": null
}
```

- **`vocabulary_match`** (added 2026-07-04): operationalizes the "query
  authoring bias" mitigation below — `"paraphrased"` means the question
  deliberately avoids the source note's own wording, `"verbatim"` means it
  reuses it (acceptable for cases where rewording would be artificial). Makes
  the vocabulary-mismatch coverage auditable per example instead of just an
  authoring-time intention.
- **`source_type` enum corrected (2026-07-04):** the original draft listed
  `obsidian | markdown_folder | science_books`, but those don't match the
  values actually written to Qdrant. The live collection only ever writes
  `source_type: "obsidian"` (via `ObsidianAdapter`) or `"science_book_md"`
  (via `MarkdownFolderAdapter`, fed by the standalone `ScienceBookAdapter`
  PDF→md export) — updated the schema and coverage-tag guidance to match.

- **Granularity:** grade at chunk level via `source_id` + a distinctive
  `snippet`, not `chunk_index` — a hit requires both the right document and
  the snippet text appearing in the retrieved chunk's content. This survives
  re-chunking (RAG-5 will change `chunk_size`), unlike an index.
- **Multi-hop:** `expected` is a list — multiple `(source_id, snippet)`
  pairs for questions that require synthesis across chunks.
- **Refusal cases:** `expected: []`, `category: "refusal"`. Must be
  verified live (Step F below) before being trusted, not just assumed.
- **Reference format for judging:** `key_facts`, not a single reference
  paragraph — a correct answer can be phrased many ways, so grade against
  atomic claims instead of string/semantic similarity to one phrasing.
- **Coverage tags:** `topic_area` + `source_type` on every example, so
  skew toward one adapter or one well-covered subject is auditable later.
- **Labeling rubric (pin this, don't let it drift mid-authoring):** a
  chunk is relevant if it contains the specific fact(s) the question asks
  about, not merely the same general topic.
- **k alignment:** compute metrics (RAG-2) at the `top_k` values actually
  used in config (`RAGServiceConfig.top_k`, `knowledge_top_k=8`), not
  arbitrary ones — process note, not a schema field.
- **Privacy:** `golden_set.json` will contain real excerpts of personal
  notes. Decision: commit it — personal learning repo, no external
  sharing — revisit if any note content is sensitive.

**Authoring process** (pilot 5 examples before committing to all 30–50):

1. Sample ~10–15 topic areas across your vault's actual structure (skim
   folders/tags, or pull real past questions from LangSmith traces on the
   "Research Assistant" project) — spread across Obsidian notes, the
   markdown folder, and science-book PDFs so the set isn't skewed to one
   adapter.
2. Per topic: open the source note, note its `source_id` and a distinctive
   snippet — then draft the question later or in deliberately different
   vocabulary than the note uses. Writing the question immediately after
   reading primes it with the note's own wording and makes retrieval look
   artificially strong.
3. Write `key_facts` as a short checklist, not a paragraph.
4. For refusal examples: pick a topic confidently absent from the vault,
   mark `verified_at: null` until Step 6 confirms it.
5. Tag `category`/`topic_area`/`source_type`.
6. **Live verification (needs the local stack up — Qdrant/Ollama/Mongo —
   not doable from this sandbox):** run each question's query through the
   real retriever. Confirm expected snippets are actually reachable at a
   reasonable k, and confirm refusal cases return nothing relevant. Set
   `verified_at` once confirmed.
7. Once the pilot batch checks out structurally and via Step 6, scale to
   the full 30–50 — deliberately including vocabulary-mismatch and
   multi-hop cases, not just easy direct-lookup ones.
8. Freeze: commit `golden_set.json`. Treat future edits as append-only
   where possible, so RAG-4's cross-run comparisons stay meaningful.

## RAG-1 research notes — open questions (resolved above)

Kept for history. Update this section as decisions are made; fold settled
ones into the ticket above.

- **Ground-truth granularity.** `source_id` identifies a *Document*
  (CONTEXT.md), not a chunk — `chunk_index` is only unique within a
  document, there's no stable global chunk ID. Grading Recall@k against
  `source_id` alone risks false hits when the wrong chunk of the right note
  is retrieved. Open: grade at document granularity (looser, simpler) or
  chunk granularity (tighter, more informative)?
- **Ground truth vs. chunking config coupling.** `chunk_index` shifts
  whenever `ChunkingConfig.chunk_size`/`chunk_overlap` change — and RAG-5
  explicitly plans to change chunking params, which would silently
  invalidate index-based ground truth. Leaning: store an expected text
  snippet/quote per example and match by substring containment against
  retrieved content, not ID equality.
- **Query authoring bias.** Writing a question immediately after reading
  the source chunk primes it with that chunk's vocabulary, making dense
  retrieval look artificially strong. Mitigate by drafting some questions
  from memory later, and deliberately phrasing some with different
  vocabulary than the note uses — vocabulary mismatch is the most common
  real-world dense-retrieval failure mode, so the set should contain it.
- **Corpus drift.** The vault isn't static — live-watch adapters
  re-index on content-hash change (ADR 0003). Editing/reorganizing a note
  after building the golden set can silently invalidate its ground truth.
  Open: freeze a snapshot to eval against, or accept drift and periodically
  re-validate each example still resolves.
- **Negative-case verification.** For "not covered" questions, actually run
  `retriever.invoke()` against the live collection and confirm nothing
  scores above a reasonable bar — don't just assume absence.
- **Reference format for judging.** A single canonical reference answer is
  a weak grading target (a correct answer can be phrased many ways).
  Leaning: store reference answers as a checklist of atomic facts the
  answer must contain, not one golden paragraph.
- **Coverage.** Sample across adapters (Obsidian, markdown_folder,
  science_books-derived PDFs) and across both dense and sparse topics, so
  metrics don't just reflect the best-covered subject.
- **k alignment.** Compute Recall/nDCG at the `top_k` values actually used
  in config (`RAGServiceConfig.top_k`, `ResearchAssistantConfig
  .knowledge_top_k=8`), not arbitrary ones.
- **Labeling rubric.** Write down what "relevant" means before labeling all
  50 examples, to avoid the bar drifting partway through.
- **Privacy.** `golden_set.json` will contain real excerpts of personal
  notes — decide deliberately whether it's committed to git.
