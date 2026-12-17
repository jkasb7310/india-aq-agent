"""
Builds the data half of the evaluation set: questions whose gold answers are computed
directly from the marts with hand-written SQL (fixed seed, so the set is reproducible).
Output: eval/questions_data.jsonl
"""
import calendar
import json
import random
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
con = duckdb.connect(str(ROOT / "data" / "aq.duckdb"), read_only=True)
q = lambda sql: con.execute(sql).fetchall()
rng = random.Random(7)
out = []


def add(question, kind, answer, gold_sql, tol=0.02):
    out.append({"id": f"D{len(out)+1:02d}", "type": "data", "question": question,
                "answer_kind": kind, "answer": answer, "tolerance": tol, "gold_sql": gold_sql})


big = [r[0] for r in q("""select city from fct_city_daily group by 1
                         having count(*) > 1500 order by 1""")]
months = [r[0] for r in q("""select distinct month from city_monthly_ranking
                            where month between '2017-01-01' and '2020-06-01' order by 1""")]

# 1. Most polluted city in a month (rank 1)
for m in rng.sample(months, 6):
    sql = f"select city from city_monthly_ranking where month = '{m}' and pollution_rank = 1"
    label = f"{calendar.month_name[m.month]} {m.year}"
    add(f"Which city had the highest average AQI in {label}?", "text", q(sql)[0][0], sql)

# 2. Monthly average PM2.5 for a city
seen = set()
while len(seen) < 6:
    c, m = rng.choice(big), rng.choice(months)
    if (c, m) in seen:
        continue
    seen.add((c, m))
    sql = f"select avg_pm2_5 from city_monthly_ranking where city='{c}' and month='{m}'"
    r = q(sql)
    if r and r[0][0] is not None:
        add(f"What was the average PM2.5 concentration in {c} in "
            f"{calendar.month_name[m.month]} {m.year}?", "number", round(r[0][0], 1), sql, 0.03)

# 3. Unhealthy days in a year
pairs = []
while len(pairs) < 6:
    p_ = (rng.choice(big), rng.choice([2017, 2018, 2019]))
    if p_ not in pairs:
        pairs.append(p_)
for c, y in pairs:
    sql = (f"select sum(unhealthy_days) from city_monthly_ranking where city='{c}' "
           f"and extract(year from month)={y}")
    add(f"How many days in {y} was {c}'s daily air quality rated Poor or worse?",
        "number", int(q(sql)[0][0]), sql, 0.0)

# 4. Worst single day in a city and year (date)
for c, y in [("Delhi", 2019), ("Lucknow", 2018), ("Patna", 2019), ("Kolkata", 2018)]:
    sql = (f"select reading_date from fct_city_daily where city='{c}' and "
           f"extract(year from reading_date)={y} order by avg_aqi desc nulls last limit 1")
    d = q(sql)[0][0]
    add(f"On which date in {y} did {c} record its highest daily average AQI?",
        "date", d.isoformat(), sql, 0.0)

# 5. Station coverage facts
sql = "select count(*) from station_data_coverage where pm2_5_coverage_pct = 0"
add("How many monitoring stations have no PM2.5 readings at all (0% coverage)?",
    "number", q(sql)[0][0], sql, 0.0)
for c in ["Delhi", "Bengaluru", "Mumbai"]:
    sql = f"select count(*) from station_data_coverage where city='{c}'"
    add(f"How many monitoring stations in {c} have data in the dataset?",
        "number", q(sql)[0][0], sql, 0.0)

# 6. Lockdown effect: April 2020 vs April 2019 PM2.5
for c in ["Delhi", "Mumbai", "Chennai"]:
    sql = (f"select round(100.0*(a20.avg_pm2_5-a19.avg_pm2_5)/a19.avg_pm2_5,1) "
           f"from city_monthly_ranking a20 join city_monthly_ranking a19 on a20.city=a19.city "
           f"where a20.city='{c}' and a20.month='2020-04-01' and a19.month='2019-04-01'")
    add(f"By what percentage did {c}'s average PM2.5 change in April 2020 compared with "
        f"April 2019?", "number", q(sql)[0][0], sql, 0.05)

# 7. Cross-city aggregates
for y in [2018, 2019]:
    sql = (f"select city from fct_city_daily where extract(year from reading_date)={y} "
           f"group by city having count(*) >= 300 order by avg(avg_pm2_5) asc limit 1")
    add(f"Among cities with at least 300 days of data in {y}, which had the lowest average "
        f"PM2.5?", "text", q(sql)[0][0], sql)
sql = ("select city from city_monthly_ranking where pollution_rank=1 group by city "
       "order by count(*) desc limit 1")
add("Which city ranked as the most polluted (rank 1 by average AQI) in the most months?",
    "text", q(sql)[0][0], sql)

path = ROOT / "eval" / "questions_data.jsonl"
path.write_text("\n".join(json.dumps(r, default=str) for r in out) + "\n")
print(len(out), "data questions ->", path)
