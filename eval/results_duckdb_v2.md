# Evaluation results v2 (duckdb backend, model gemini-3.5-flash-lite)

Run: 20261217_061245. Data and document questions only: the run stopped at the 5 combined
questions when the free tier's daily limit (500 requests per model) was reached.

| Slice | Answer accuracy | Correct tool routing |
| --- | --- | --- |
| data | 100% (32/32) | 100% (32/32) |
| doc | 100% (17/17) | 100% (17/17) |
| **data + doc** | **100% (49/49)** | 100% (49/49) |

Median latency: 5.3 s per question

