#!/usr/bin/env bash
# Runs the agent against your BigQuery sandbox (the lakehouse marts from india-aq-lakehouse)
# and re-runs the 54-question evaluation there. Run in Cloud Shell from the repo root:
#   bash scripts/run_on_bigquery.sh
set -euo pipefail
LOCATION="asia-south1"

if [[ -z "${GOOGLE_API_KEY:-}" ]]; then
  read -rsp "Paste your Gemini API key (input hidden): " GOOGLE_API_KEY; echo
  export GOOGLE_API_KEY
fi

echo "== 1/4 Python packages"
pip install --quiet --user -r requirements.txt
export PATH="${HOME}/.local/bin:${PATH}"

echo "== 2/4 Check the lakehouse marts exist (from india-aq-lakehouse)"
bq --location="${LOCATION}" show aq_analytics.fct_city_daily >/dev/null \
  || { echo "aq_analytics.fct_city_daily not found: run the india-aq-lakehouse deploy first"; exit 1; }

echo "== 3/4 Load the CPCB document chunks + embeddings into BigQuery (aq_rag.doc_chunks)"
bq --location="${LOCATION}" show aq_rag >/dev/null 2>&1 || bq --location="${LOCATION}" mk -d aq_rag
bq --location="${LOCATION}" load --replace --source_format=NEWLINE_DELIMITED_JSON \
  aq_rag.doc_chunks data/doc_chunks.jsonl rag/doc_chunks_schema.json

echo "== 4/4 Evaluation on BigQuery (about 15 to 20 minutes on the free Gemini tier)"
AQ_BACKEND=bigquery python3 eval/run_eval.py --pause 3
if git rev-parse --git-dir >/dev/null 2>&1; then
  git add eval/ && git commit -qm "Evaluation on BigQuery backend" && git push -q && echo "Results pushed to GitHub."
fi
echo
echo "Done. Screenshot the results table above and send it back."
echo "To chat with the agent in a browser: AQ_BACKEND=bigquery adk web --port 8080, then Web Preview > port 8080"
