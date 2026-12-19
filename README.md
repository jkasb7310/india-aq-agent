# India Air Quality Agent: SQL + RAG over BigQuery, served through MCP

An AI agent that answers questions about India's air quality by combining two sources:

- **Numbers** from the BigQuery marts built by [india-aq-lakehouse](https://github.com/jkasb7310/india-aq-lakehouse) (2.3M cleaned hourly CPCB readings, 26 cities, 2015 to 2020), queried with SQL it writes itself.
- **Official guidance and recent readings** from CPCB documents (AQI health statements, the 1 Nov 2025 national AQI bulletin, the 26 Jan 2025 Delhi NCR status report), retrieved with hybrid vector search.

Built with **Google ADK** (agent), an **MCP server** (tools), **Gemini** (model and embeddings) and **BigQuery** (SQL plus `VECTOR_SEARCH`). Runs on free tiers only.

```mermaid
flowchart LR
    U[User question] --> A[ADK agent<br/>Gemini 3.5 Flash-Lite]
    A <-->|MCP stdio| S[MCP server<br/>india-air-quality]
    S --> T1[describe_tables]
    S --> T2[run_sql<br/>read-only guard,<br/>row and byte caps]
    S --> T3[search_cpcb_docs<br/>hybrid retrieval]
    T2 --> BQ[(BigQuery<br/>aq_analytics marts)]
    T3 --> V[(BigQuery aq_rag.doc_chunks<br/>VECTOR_SEARCH top 50)]
    V --> R[IDF keyword rerank]
    P[CPCB PDFs] --> C[parse + chunk] --> E[gemini-embedding-001<br/>768 dims] --> V
```

## Evaluation

54 questions with deterministic scoring (no LLM judge), run with `python eval/run_eval.py`:

- **32 data questions**: gold answers computed with hand-written SQL (`eval/build_data_questions.py`), e.g. "Which city had the highest average AQI in November 2019?"
- **17 document questions**: answers taken from the CPCB PDFs, e.g. "What AQI did CPCB report for Delhi on 1 November 2025?"
- **5 combined questions** that need both tools, e.g. "What was Delhi's average AQI in November 2019, and what health impact does CPCB associate with that category?"

Numbers must fall within the stated tolerance, names and dates must match, and required phrases must appear. Tool routing is checked too (data questions must call `run_sql`, document questions `search_cpcb_docs`).

| Version | Data (32) | Docs (17) | Combined (5) | Overall |
| --- | --- | --- | --- | --- |
| v1 baseline | 88% | 71% | 100% | **83% (45/54)** |
| v2 after fixes (DuckDB) | 100% | 100% | not run (daily quota) | **100% of 49 run** |
| **v2 on BigQuery** | **100%** | **94%** | **100%** | **98% (53/54)**, 100% tool routing, median 4.7 s |

What v1 got wrong and what changed in v2:

| v1 failures | Cause | Fix in v2 |
| --- | --- | --- |
| 4 document questions about 2024 and 2025 | Agent queried SQL, saw the marts end in 2020 and gave up | Instruction: dates after July 2020 go to `search_cpcb_docs` first (agent fix) |
| Delhi AQI on 26 Jan 2025 | Status table extracted as a jumble, answer missed the value | Table parsed into one sentence per city and year (data fix) |
| 3 "which date" questions | Correct answers like "November 13" with the year in the question were scored wrong | Scorer accepts month and day when the question fixes the year (eval fix) |
| Lowest-coverage station | 3 stations tie at 0%, so the gold answer was arbitrary | Replaced with an unambiguous count question (eval fix) |

5 of the 9 fixes changed the agent or its data; 4 corrected the evaluation itself. The DuckDB v2 run stopped before the 5 combined questions because the free tier allows 500 model requests per day; the full BigQuery run then scored 53/54. Its one miss was a correct answer ("12 out of Bengaluru's 14 stations") phrased in a way the scorer did not accept.

Full per-question log: `eval/runs/`. Failures with the agent's answers: `eval/results_*.md`.

## Design choices

| Choice | Why |
| --- | --- |
| Tools behind an MCP server, not inline functions | Any MCP client (this agent, Claude, an IDE) can reuse the same governed data access |
| SQL guard: one SELECT, 3 allowlisted tables, no file-reading functions, auto `LIMIT 200`, 2 GB `maximum_bytes_billed` | The model writes SQL, so the tool, not the prompt, enforces safety and cost |
| Bulletin tables parsed into one sentence per city, 5 cities per chunk | PDF tables extract as column soup; sentences embed and quote cleanly |
| Hybrid retrieval: top 50 by cosine, then IDF-weighted keyword rerank | Dense vectors blur proper nouns: "Delhi's AQI" first retrieved Cuttack's chunk. Rare exact words (city, station) now decide ties |
| Delhi day-count table transcribed from the PDF, with a check that each year sums to 26 days | That table extracts as an unreadable grid of numbers |
| Deterministic scorer | Repeatable and cheap; an LLM judge would add its own errors |

## Run it

Locally against DuckDB (copy `aq.duckdb` built by the lakehouse project into `data/`):

```bash
pip install -r requirements.txt
export GOOGLE_API_KEY=...            # free key from aistudio.google.com
python rag/build_corpus.py           # needs the 3 PDFs in data/pdfs/ (links below)
python eval/run_eval.py
adk web                              # chat with the agent in a browser
```

On BigQuery (Cloud Shell, after the lakehouse deploy):

```bash
bash scripts/run_on_bigquery.sh
```

Source documents (CPCB):
- [National AQI Bulletin, 1 Nov 2025](https://cpcb.nic.in/upload/Downloads/AQI_Bulletin_20251101.pdf)
- [Air Quality Status for Delhi and NCR, 26 Jan 2025](https://cpcb.nic.in/uploads/AQM/AQ-NCR-26012025.pdf)

## Limits

- Historical marts end in July 2020; recent figures come only from the two 2025 CPCB documents.
- Free Gemini tier allows 15 requests per minute, so a full evaluation takes about 20 minutes.
- BigQuery sandbox tables expire after 60 days; rerun the lakehouse deploy to restore them.

## Repo map

| Path | What it does |
| --- | --- |
| `aq_agent/agent.py` | ADK `LlmAgent`, connects to the MCP server over stdio |
| `aq_agent/mcp_server.py` | MCP server with 3 tools |
| `aq_agent/backends.py` | SQL guard, DuckDB and BigQuery execution, embeddings, hybrid retrieval |
| `rag/build_corpus.py` | PDF parsing, chunking, embedding |
| `data/doc_chunks.jsonl` | 59 embedded chunks (loaded into BigQuery by the run script) |
| `eval/` | Question sets, gold SQL, scorer, results |
