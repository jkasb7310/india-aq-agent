"""
Data access for the agent's tools, shared by the MCP server and the evaluation.

AQ_BACKEND=duckdb   (default) reads the dbt marts from the local DuckDB file
AQ_BACKEND=bigquery reads aq_analytics.* and runs VECTOR_SEARCH on aq_rag.doc_chunks
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parents[1]
BACKEND = os.environ.get("AQ_BACKEND", "duckdb")
DUCKDB_PATH = os.environ.get("AQ_DUCKDB_PATH", str(ROOT / "data" / "aq.duckdb"))
CHUNKS_PATH = ROOT / "data" / "doc_chunks.jsonl"
EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768
MAX_ROWS = 200

ALLOWED_TABLES = {"fct_city_daily", "city_monthly_ranking", "station_data_coverage"}
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|drop|create|alter|truncate|grant|revoke|call|export|"
    r"load|attach|detach|copy|pragma|install|set|execute)\b"
    r"|\b(read_\w+|glob|sniff_csv|query_table|external_query|duckdb_\w+)\s*\(", re.I)

SCHEMA_DOC = """
Tables (daily and monthly air quality marts built from CPCB hourly data, Jan 2015 to Jul 2020, 26 cities):

fct_city_daily: one row per city per day
  city, state, reading_date (DATE), avg_pm2_5, avg_pm10, avg_no2 (ug/m3), avg_aqi, max_aqi,
  station_hours, stations_reporting, daily_aqi_bucket (Good, Satisfactory, Moderate, Poor, Very Poor, Severe)

city_monthly_ranking: one row per city per month
  city, month (first day of month), avg_aqi, avg_pm2_5, unhealthy_days (days rated Poor or worse),
  days_reported, pollution_rank (1 = highest average AQI among cities that month)

station_data_coverage: one row per monitoring station
  station_id, station_name, city, first_day, last_day, hours_loaded, pm2_5_coverage_pct,
  aqi_coverage_pct, aqi_values_fixed, saturated_values_nulled
""".strip()


class QueryRejected(ValueError):
    pass


def check_sql(sql: str) -> str:
    """Allow one read-only SELECT over the three marts; add a row limit."""
    s = sql.strip().rstrip(";").strip()
    if ";" in s:
        raise QueryRejected("Only one statement is allowed.")
    if not re.match(r"^(select|with)\b", s, re.I):
        raise QueryRejected("Only SELECT queries are allowed.")
    if FORBIDDEN.search(s):
        raise QueryRejected("Query contains a forbidden keyword.")
    referenced = {t.lower() for t in re.findall(r"\b(?:from|join)\s+`?([\w.]+)`?", s, re.I)}
    referenced = {t.split(".")[-1] for t in referenced}
    ctes = {c.lower() for c in re.findall(r"\b(\w+)\s+as\s*\(", s, re.I)}
    unknown = referenced - ALLOWED_TABLES - ctes
    if unknown:
        raise QueryRejected(f"Unknown table(s): {sorted(unknown)}. Use: {sorted(ALLOWED_TABLES)}")
    if not re.search(r"\blimit\s+\d+\s*$", s, re.I):
        s = f"{s}\nLIMIT {MAX_ROWS}"
    return s


def sql_dialect() -> str:
    return "BigQuery GoogleSQL" if BACKEND == "bigquery" else "DuckDB SQL"


def run_sql(sql: str) -> dict:
    s = check_sql(sql)
    if BACKEND == "bigquery":
        from google.cloud import bigquery
        client = _bq()
        cfg = bigquery.QueryJobConfig(
            default_dataset=f"{client.project}.aq_analytics",
            maximum_bytes_billed=2 * 1024**3,  # hard cap: 2 GB scanned per query
        )
        rows = client.query(s, job_config=cfg).result()
        cols = [f.name for f in rows.schema]
        data = [[_plain(v) for v in r.values()] for r in rows]
    else:
        import duckdb
        con = duckdb.connect(DUCKDB_PATH, read_only=True)
        try:
            cur = con.execute(s)
            cols = [d[0] for d in cur.description]
            data = [[_plain(v) for v in r] for r in cur.fetchall()]
        finally:
            con.close()
    return {"columns": cols, "rows": data, "row_count": len(data)}


def _plain(v):
    if v is None or isinstance(v, (int, str, bool)):
        return v
    if isinstance(v, float):
        return round(v, 2)
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return str(v)


@lru_cache(maxsize=1)
def _bq():
    from google.cloud import bigquery
    return bigquery.Client()


@lru_cache(maxsize=1)
def _genai():
    return genai.Client(api_key=os.environ.get("GOOGLE_API_KEY") or os.environ["GEMINI_API_KEY"])


def embed(texts: list[str], task: str) -> np.ndarray:
    import time
    out = []
    for i in range(0, len(texts), 20):
        for attempt in range(6):
            try:
                r = _genai().models.embed_content(
                    model=EMBED_MODEL, contents=texts[i:i + 20],
                    config=types.EmbedContentConfig(task_type=task, output_dimensionality=EMBED_DIM))
                break
            except Exception as e:  # free tier: 100 embedding requests per minute
                if "429" not in str(e) or attempt == 5:
                    raise
                time.sleep(15 * (attempt + 1))
        out.extend(e.values for e in r.embeddings)
        if len(texts) > 20:
            time.sleep(13)  # stay under the per-minute quota on bulk builds
    v = np.array(out, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


@lru_cache(maxsize=1)
def _local_chunks():
    rows = [json.loads(l) for l in CHUNKS_PATH.read_text().splitlines() if l.strip()]
    mat = np.array([r["embedding"] for r in rows], dtype=np.float32)
    mat /= np.linalg.norm(mat, axis=1, keepdims=True)
    return rows, mat


STOP = set("what which when where who how many much does did was were is are the a an of in on for "
           "and or to at by with from that this it its as be has have had do any".split())


def _keywords(question: str) -> list[str]:
    toks = re.findall(r"[A-Za-z][A-Za-z0-9.]+|\d{4}", question)
    return [t for t in toks if t.lower() not in STOP and len(t) > 2]


def _hybrid(question: str, cands: list[dict], k: int) -> list[dict]:
    """Rerank dense hits with an IDF-weighted keyword boost. Dense vectors blur proper nouns
    (every bulletin chunk 'looks like' every other), so rare exact words such as a city or
    station name decide the ranking; words found in every candidate count for nothing."""
    import math
    kws = _keywords(question)
    has = {w: [bool(re.search(rf"\b{re.escape(w)}\b", c["text"], re.I)) for c in cands]
           for w in kws}
    n = len(cands)
    idf = {w: math.log((n + 1) / (sum(h) + 1)) for w, h in has.items()}
    total = sum(idf.values()) or 1.0
    for i, c in enumerate(cands):
        boost = sum(idf[w] for w in kws if has[w][i]) / total
        c["score"] = round(c["score"] + 0.5 * boost, 3)
    return sorted(cands, key=lambda c: -c["score"])[:k]


def search_docs(question: str, k: int = 4) -> list[dict]:
    """Hybrid retrieval: top 50 by embedding cosine, reranked with keyword matches."""
    q = embed([question], "RETRIEVAL_QUERY")[0]
    if BACKEND == "bigquery":
        from google.cloud import bigquery
        sql = """
        SELECT base.chunk_id, base.doc_title, base.source_url, base.page, base.text, distance
        FROM VECTOR_SEARCH(TABLE aq_rag.doc_chunks, 'embedding',
                           (SELECT @q AS embedding), top_k => 50, distance_type => 'COSINE')
        ORDER BY distance"""
        cfg = bigquery.QueryJobConfig(query_parameters=[
            bigquery.ArrayQueryParameter("q", "FLOAT64", q.tolist())])
        res = _bq().query(sql, job_config=cfg).result()
        return _hybrid(question, [{"chunk_id": r.chunk_id, "doc_title": r.doc_title, "source_url": r.source_url,
                 "page": r.page, "score": round(1 - r.distance, 3), "text": r.text} for r in res], k)
    rows, mat = _local_chunks()
    scores = mat @ q
    top = np.argsort(-scores)[:50]
    return _hybrid(question, [
        {k_: rows[i][k_] for k_ in ("chunk_id", "doc_title", "source_url", "page", "text")}
        | {"score": round(float(scores[i]), 3)} for i in top], k)
