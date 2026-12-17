"""ADK agent: answers India air quality questions from data (SQL) and official documents (RAG)."""
import os
import sys
from pathlib import Path

from google.adk.agents import LlmAgent
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from mcp import StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
MODEL = os.environ.get("AQ_AGENT_MODEL", "gemini-3.5-flash-lite")
# ADK reads GOOGLE_API_KEY; accept GEMINI_API_KEY too
if "GOOGLE_API_KEY" not in os.environ and "GEMINI_API_KEY" in os.environ:
    os.environ["GOOGLE_API_KEY"] = os.environ.pop("GEMINI_API_KEY")
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")

INSTRUCTION = """
You are an air quality analyst for India. Answer using your tools, never from memory.

- For numbers about cities, dates, rankings or station coverage: call describe_tables once,
  then run_sql. Write SQL in the dialect describe_tables reports. Prefer one aggregate query.
- For what AQI categories mean, health impacts, or recent CPCB bulletins and Delhi NCR
  status reports (2025): call search_cpcb_docs and use only what the passages say.
- Many questions need both: get the number with SQL, then explain it with the documents.
- If a tool returns an error, fix the query and retry once.
- The SQL marts cover Jan 2015 to Jul 2020 only. For anything dated later (2021 to 2025),
  call search_cpcb_docs first: the documents include the CPCB national AQI bulletin of
  1 Nov 2025 (every city's AQI, category and prominent pollutant) and the CPCB Delhi NCR
  report of 26 Jan 2025 (Delhi AQI by category for 1 to 26 January of 2016 to 2025, the
  same day's AQI in 2023 to 2025, hotspots, forecast, PM2.5). Only say data is missing
  after the documents also lack it.

Answer in 2 to 4 sentences. State the key number with its unit. End with a "Sources:" line
listing the tables you queried and the documents (title, page) you used.
"""

aq_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=["-m", "aq_agent.mcp_server"],
            cwd=str(ROOT),
            env={**os.environ},
        ),
        timeout=60,
    )
)

root_agent = LlmAgent(
    name="india_air_quality_agent",
    model=MODEL,
    description="Answers questions about India air quality using BigQuery marts and CPCB documents.",
    instruction=INSTRUCTION,
    tools=[aq_toolset],
)
