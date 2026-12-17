"""
Runs the agent on every question in eval/questions_*.jsonl and scores it.

Scoring (deterministic, no LLM judge):
  number  any number in the answer within the question's relative tolerance of the gold value
  text    the gold string appears in the answer (case-insensitive)
  date    the gold date appears in ISO or written form (13 November 2019, November 13, 2019)
  doc     every required phrase appears in the answer ("a|b" accepts either form)
  both    the number check AND the required phrases
Also checks tool routing: data questions must call run_sql, doc questions search_cpcb_docs.

Usage:  python eval/run_eval.py [--limit N] [--only D01,X02] [--pause 4]
Writes: eval/runs/<timestamp>.jsonl and eval/results_<backend>.md
"""
import argparse
import asyncio
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from aq_agent.agent import MODEL, root_agent  # noqa: E402
from aq_agent.backends import BACKEND  # noqa: E402

MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"], 1)}


def numbers(text):
    return [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*\.?\d*", text)]


def dates(text, year=None):
    found = set(re.findall(r"\d{4}-\d{2}-\d{2}", text))
    if year:  # "November 13" is a full answer when the question asks about one year
        for m, d in re.findall(r"([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\b", text):
            if m.lower() in MONTHS:
                found.add(f"{year}-{MONTHS[m.lower()]:02d}-{int(d):02d}")
        for d, m in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)", text):
            if m.lower() in MONTHS:
                found.add(f"{year}-{MONTHS[m.lower()]:02d}-{int(d):02d}")
    for d, m, y in re.findall(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+),?\s+(\d{4})", text):
        if m.lower() in MONTHS:
            found.add(f"{y}-{MONTHS[m.lower()]:02d}-{int(d):02d}")
    for m, d, y in re.findall(r"([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", text):
        if m.lower() in MONTHS:
            found.add(f"{y}-{MONTHS[m.lower()]:02d}-{int(d):02d}")
    return found


def score(q, answer, tools):
    a = answer or ""
    kind = q["answer_kind"]
    if kind == "number":
        gold, tol = float(q["answer"]), q.get("tolerance", 0.02)
        ok = any(abs(abs(n) - abs(gold)) <= max(tol * abs(gold), 0.05 if tol else 0) for n in numbers(a))
    elif kind == "text":
        ok = q["answer"].lower() in a.lower()
    elif kind == "date":
        year = q["answer"][:4] if q["answer"][:4] in q["question"] else None
        ok = q["answer"] in dates(a, year)
    elif kind == "doc":
        ok = True
    else:
        raise ValueError(kind)
    # every required phrase must appear; "a|b" means either form is accepted
    for phrase in q.get("must_include", []):
        ok = ok and any(alt.lower() in a.lower() for alt in phrase.split("|"))
    need = {"data": {"run_sql"}, "doc": {"search_cpcb_docs"},
            "both": {"run_sql", "search_cpcb_docs"}}[q["type"]]
    routed = need <= set(tools)
    return ok, routed


async def ask(runner, question, retries=4):
    for attempt in range(retries):
        try:
            session = await runner.session_service.create_session(
                app_name=runner.app_name, user_id="eval")
            msg = types.Content(role="user", parts=[types.Part(text=question)])
            tools, answer = [], ""
            async for ev in runner.run_async(user_id="eval", session_id=session.id, new_message=msg):
                tools += [fc.name for fc in ev.get_function_calls()]
                if ev.is_final_response() and ev.content and ev.content.parts:
                    answer = "".join(p.text or "" for p in ev.content.parts)
            return answer, tools
        except Exception as e:  # free-tier rate limits: back off and retry
            if attempt == retries - 1:
                return f"ERROR: {e}", []
            wait = 30 * (attempt + 1) if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e) else 5
            print(f"   retry in {wait}s: {str(e)[:120]}")
            await asyncio.sleep(wait)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--only")
    ap.add_argument("--pause", type=float, default=4.0)
    args = ap.parse_args()

    qs = []
    for f in sorted((ROOT / "eval").glob("questions_*.jsonl")):
        qs += [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    if args.only:
        keep = set(args.only.split(","))
        qs = [q for q in qs if q["id"] in keep]
    if args.limit:
        qs = qs[:args.limit]

    runner = InMemoryRunner(agent=root_agent, app_name="aq_eval")
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    (ROOT / "eval" / "runs").mkdir(exist_ok=True)
    log = (ROOT / "eval" / "runs" / f"{BACKEND}_{stamp}.jsonl").open("w")
    rows = []
    for i, q in enumerate(qs, 1):
        t0 = time.time()
        answer, tools = await ask(runner, q["question"])
        ok, routed = score(q, answer, tools)
        r = {"id": q["id"], "type": q["type"], "correct": ok, "routed": routed,
             "tools": tools, "seconds": round(time.time() - t0, 1),
             "question": q["question"], "gold": q.get("answer", q.get("must_include")),
             "answer": answer}
        rows.append(r)
        log.write(json.dumps(r) + "\n"); log.flush()
        print(f"[{i}/{len(qs)}] {q['id']} {'PASS' if ok else 'FAIL'} "
              f"tools={tools} {r['seconds']}s")
        await asyncio.sleep(args.pause)
    await runner.close()

    def pct(xs):
        return f"{100 * sum(xs) / len(xs):.0f}% ({sum(xs)}/{len(xs)})" if xs else "n/a"

    lines = [f"# Evaluation results ({BACKEND} backend, model {MODEL})", "",
             f"Run: {stamp}, {len(rows)} questions", "",
             "| Slice | Answer accuracy | Correct tool routing |", "| --- | --- | --- |"]
    for t in ["data", "doc", "both"]:
        sub = [r for r in rows if r["type"] == t]
        if sub:
            lines.append(f"| {t} | {pct([r['correct'] for r in sub])} | {pct([r['routed'] for r in sub])} |")
    lines.append(f"| **all** | **{pct([r['correct'] for r in rows])}** | {pct([r['routed'] for r in rows])} |")
    secs = sorted(r["seconds"] for r in rows)
    lines += ["", f"Median latency: {secs[len(secs)//2]} s per question", "", "## Failures", ""]
    for r in rows:
        if not r["correct"]:
            lines.append(f"- **{r['id']}** {r['question']}  \n  gold: `{r['gold']}`  \n  "
                         f"agent: {r['answer'][:300].replace(chr(10), ' ')}")
    out = ROOT / "eval" / f"results_{BACKEND}.md"
    out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))
    print("Wrote", out)


if __name__ == "__main__":
    asyncio.run(main())
