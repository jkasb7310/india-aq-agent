"""
MCP server exposing the air quality lakehouse to any MCP client (the ADK agent, Claude, an IDE).

Tools:
  describe_tables   schema of the three dbt marts and the SQL dialect
  run_sql           one read-only SELECT over the marts (guarded, row-limited, byte-capped)
  search_cpcb_docs  semantic search over official CPCB documents (RAG)
Run:  python -m aq_agent.mcp_server   (stdio transport)
"""
from mcp.server.mcpserver import MCPServer

from aq_agent import backends

server = MCPServer(
    name="india-air-quality",
    instructions="Read-only access to India air quality marts (2015 to 2020) and CPCB documents.",
)


@server.tool()
def describe_tables() -> str:
    """Return the tables, columns and SQL dialect available to run_sql. Call this first."""
    return f"SQL dialect: {backends.sql_dialect()}\n\n{backends.SCHEMA_DOC}"


@server.tool()
def run_sql(query: str) -> dict:
    """Run ONE read-only SELECT query over fct_city_daily, city_monthly_ranking or
    station_data_coverage. Returns columns and up to 200 rows. Use aggregates instead of
    pulling many rows."""
    try:
        return backends.run_sql(query)
    except backends.QueryRejected as e:
        return {"error": f"Query rejected: {e}"}
    except Exception as e:  # surface SQL errors so the agent can fix its query
        return {"error": f"SQL error: {str(e)[:500]}"}


@server.tool()
def search_cpcb_docs(question: str, k: int = 4) -> list[dict]:
    """Search official CPCB documents (National AQI report 2014 with AQI bands, breakpoints and
    health impacts; CPCB daily AQI bulletin; CPCB Delhi NCR air quality status report).
    Returns the most relevant passages with document title, page and source URL for citation."""
    return backends.search_docs(question, k=max(1, min(int(k), 8)))


if __name__ == "__main__":
    server.run("stdio")
