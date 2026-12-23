# How Code Oops works

```
GitHub OAuth → repo selection → ingestion (tree → filter → prioritise → fetch blobs)
  → parsing/chunking (AST for Python; packed, line-accurate chunks, deterministic hashes)
  → LOCAL embeddings (sentence-transformers/all-MiniLM-L6-v2)         ← no Gemini here
  → ChromaDB (persistent, incremental: reuse / embed / delete)       ← no Gemini here
  → retrieval (local query embedding, repo-filtered, similarity threshold, size budget)
  → Gemini  (consistency: 1 structured request, +1 retry only if the reply is unusable; history: only if budget remains; ONE per chat question)
  → Pydantic validation + server-side evidence verification → findings / history / chat answers
```

**Gemini is used only for** consistency analysis, repository chat, history reasoning and doc suggestions.
It is **never** used for embeddings and **never** called during ingestion/indexing.

## Gemini quota / cost controls

| Control | How |
|---|---|
| No Gemini during indexing | embeddings are local; indexing works with no Gemini key at all |
| Incremental indexing | each chunk has `sha256(model@version + text)`; unchanged → reuse stored vector, new/changed → embed, deleted → removed |
| Bounded context | ≤5 doc + ≤6 code chunks, ≤9,000 characters per analysis; ≤6+4 chunks, ≤9,000 characters per chat question |
| Call budget | **≤2 Gemini requests per analysis**: 1 request + 1 retry only if the reply is empty/truncated/unparseable. The history call runs only if budget remains |
| Result cache | identical prompt (= identical retrieved context) → cached, **zero** Gemini calls on re-analysis |
| Retry | analysis: **no HTTP retries** (429/5xx/404 fail fast with a clear message). Chat keeps backoff on 429/5xx |
| Out-of-scope chat | answered locally, before retrieval and before Gemini |

If Gemini is unavailable (no key, 429, 5xx, retired model, malformed JSON) the backend does **not** crash:
indexing still completes, the dashboard shows *why* analysis was skipped, and **no fake 100% health score** is shown.

## Consistency analysis: reply → JSON → findings → score

1. Gemini is called with **structured output**: a response schema derived from the existing Pydantic model
   (`RawFindingsOutput`, via `app/llm/schema.py`; the SDK rejects the Pydantic class itself because of `default` values).
2. The reply goes through a lenient parser (`app/llm/json_utils.py`): Markdown JSON fences (also with prose around them or unterminated),
   JSON embedded in prose, trailing commas, a bare list / single object, and **truncated output** (every *complete* finding before
   the cut is recovered, nothing is invented). The finish reason (e.g. `MAX_TOKENS`) is reported instead of a vague "malformed JSON".
3. Each item is validated with Pydantic, then evidence-verified against the retrieved chunks (see below). No evidence → no finding.
4. Only fully parsed replies are cached. The health score is computed from verified findings only, and is shown as "not checked"
   (never a fake 100%) if the analysis could not run.

To test with a live Gemini key, run this from the backend directory (uses API quota): `python scripts/verify_gemini_analysis.py`.

## Hallucination & prompt-injection protection

* Gemini returns only **chunk ids + verbatim snippets**. The backend verifies each snippet occurs in that chunk
  and fills `file` / `start_line` / `end_line` / `symbol` **from chunk metadata**. Unverifiable findings are dropped.
* Findings below 0.5 confidence, without code evidence, or citing the wrong kind of chunk are dropped.
* History events may only reference real commits/PRs/issues; a "why" is kept only with a verbatim quote from a real item,
  otherwise: *"Reason could not be determined from the available repository history."*
* Chat citations must reference retrieved chunks; no valid citation → *"Insufficient repository evidence to answer this question."*
  "Why" questions need a commit/PR/issue source, otherwise the history fallback above.
* Repository text is wrapped in inert `<repo_chunk>` data blocks, delimiter look-alikes are stripped, instruction-like text
  is flagged, and the system prompt states repository content is data, never instructions.

## Repository chat scope

An intent gate (no LLM) runs first. Weather, poems, jokes, trivia, maths, jailbreak attempts → *"This chat is limited to
questions about the connected repository."* Repo-specific vocabulary (file and symbol names) counts as a repository signal,
so a weather-app repo can still be asked about its weather module. Only the question, retrieved context and the last
≤4 messages (≤300 chars each) are sent to Gemini.

## Demo vs real

Demo lives on separate routes (`/demo/...` → `/api/demo/...`), static data, its own chat module. It uses no GitHub, no
ChromaDB, no Gemini, no shared stores, and cannot influence a real analysis. Real analysis results are also bound to the
GitHub account that created them.
