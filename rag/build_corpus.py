"""
Builds the RAG corpus from official CPCB PDFs: extract, clean, chunk, embed.

- AQI bulletin tables are parsed into one readable sentence per city, so a retrieved
  chunk says "Delhi had AQI 303 (Very Poor) ..." instead of a column soup.
- Other pages are cleaned and split into ~900 character chunks with overlap.
- Each chunk is embedded with gemini-embedding-001 (768 dims, RETRIEVAL_DOCUMENT).

Input:  data/pdfs/*.pdf  (download links in README)
Output: data/doc_chunks.jsonl  (chunk_id, doc_title, source_url, page, text, embedding)
"""
import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aq_agent.backends import embed  # noqa: E402

DOCS = {
    "AQI_Bulletin_20251101.pdf": {
        "title": "CPCB National Air Quality Index Bulletin, 1 November 2025 (4 PM)",
        "url": "https://cpcb.nic.in/upload/Downloads/AQI_Bulletin_20251101.pdf",
        "date_text": "1 November 2025",
    },
    "AQ-NCR-26012025.pdf": {
        "title": "CPCB Air Quality Status for Delhi and NCR, 26 January 2025",
        "url": "https://cpcb.nic.in/uploads/AQM/AQ-NCR-26012025.pdf",
    },
}
CATS = r"(Good|Satisfactory|Moderate|Poor|Very Poor|Severe)"
ROW = re.compile(rf"(\d{{1,3}})\s+(.+?)\s+{CATS}\s+(\d{{1,3}})\s+(.+?)\s+(\d+/\d+)")


def clean(t: str) -> str:
    t = t.replace("\u2013", "-").replace("\u2014", "-")
    t = re.sub(r"[\ue000-\uf8ff]", "", t)  # private-use glyphs (trend arrows)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s*\n\s*", "\n", t)
    return t.strip()


def bulletin_chunks(text_by_page, meta):
    chunks = []
    for page, raw in text_by_page:
        body = re.sub(r"Air Quality Index on .*?Total Stations", " ", raw, flags=re.S)
        body = re.sub(r"Page \d+ of \d+", " ", body)
        flat = re.sub(r"\s+", " ", body)
        rows = ROW.findall(flat)
        if rows:
            lines = [f"On {meta['date_text']} (24-hour average at 4 PM), {city.strip()} had an AQI "
                     f"of {val} ({cat}); prominent pollutant {pol.strip()}; {st} monitoring "
                     f"stations reporting." for _, city, cat, val, pol, st in rows]
            # 5 cities per chunk keeps each passage specific enough to retrieve
            chunks += [(page, "\n".join(lines[i:i + 5])) for i in range(0, len(lines), 5)]
        else:  # notes and health statement page
            chunks += [(page, c) for c in split(clean(raw))]
    return chunks


def split(text, size=900, overlap=150):
    if len(text) <= size:
        return [text]
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        cut = text.rfind("\n", start + size // 2, end)
        end = cut if cut > 0 and end < len(text) else end
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return out


# The Delhi day-count table on page 1 of the NCR report extracts as a jumble of numbers.
# Transcribed from that table; checked that every year's categories sum to 26 days.
NCR_TABLE = {  # year: (Good, Satisfactory, Moderate, Poor, Very Poor, Severe)
    2016: (0, 0, 0, 2, 19, 5), 2017: (0, 0, 0, 7, 19, 0), 2018: (0, 0, 0, 7, 16, 3),
    2019: (0, 0, 2, 6, 11, 7), 2020: (0, 0, 1, 14, 9, 2), 2021: (0, 0, 2, 8, 10, 6),
    2022: (0, 2, 3, 8, 12, 1), 2023: (0, 0, 1, 8, 14, 3), 2024: (0, 0, 0, 1, 22, 3),
    2025: (0, 0, 2, 11, 13, 0),
}
assert all(sum(v) == 26 for v in NCR_TABLE.values())


def ncr_table_chunk():
    names = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]
    lines = ["Comparative status of AQI in Delhi, number of days in each AQI category "
             "between 1 January and 26 January of each year (26 days):"]
    for y, v in NCR_TABLE.items():
        lines.append(f"{y}: " + ", ".join(f"{n} {d} days" for n, d in zip(names, v)) + ".")
    return (1, "\n".join(lines))


STATUS_ROW = re.compile(
    rf"(Delhi|Faridabad|Ghaziabad|Greater Noida|Gurugram|Noida) {CATS} (\d+) (.+?) {CATS} (\d+) (.+?) {CATS} (\d+) "
    rf"(PM ?2\.5|PM10, PM2\.5|PM10|O3)")


def ncr_status_chunk(page1_text):
    """'Delhi Poor 216 PM2.5 Severe 409 ...' -> one sentence per city and year."""
    flat = re.sub(r"\s+", " ", re.sub(r"[\ue000-\uf8ff]", "", page1_text))  # drop arrow glyphs
    lines = ["AQI on 26 January (24-hour average at 4 PM) in Delhi and NCR cities, "
             "compared with the same date in the two previous years:"]
    for m in STATUS_ROW.finditer(flat):
        city = m.group(1)
        for year, (cat, val, pol) in zip((2025, 2024, 2023), (m.group(2, 3, 4), m.group(5, 6, 7),
                                                             m.group(8, 9, 10))):
            lines.append(f"{city}, 26 January {year}: AQI {val} ({cat}), prominent pollutant "
                         f"{pol.replace('PM 2.5', 'PM2.5')}.")
    return (1, "\n".join(lines))


def main():
    records = []
    for fname, meta in DOCS.items():
        path = ROOT / "data" / "pdfs" / fname
        if not path.exists():
            print("missing", path, "(see README for the download link)")
            continue
        pages = [(i + 1, p.extract_text() or "") for i, p in enumerate(PdfReader(path).pages)]
        chunks = (bulletin_chunks(pages, meta) if "Bulletin" in fname
                  else [(pg, c) for pg, t in pages for c in split(clean(t))])
        if fname.startswith("AQ-NCR"):
            chunks += [ncr_table_chunk(), ncr_status_chunk(pages[0][1])]
        for j, (pg, text) in enumerate(chunks):
            records.append({"chunk_id": f"{path.stem}_p{pg}_{j}", "doc_title": meta["title"],
                            "source_url": meta["url"], "page": pg,
                            "text": f"[{meta['title']}, page {pg}]\n{text}"})
    vecs = embed([r["text"] for r in records], "RETRIEVAL_DOCUMENT")
    out = ROOT / "data" / "doc_chunks.jsonl"
    with out.open("w") as f:
        for r, v in zip(records, vecs):
            f.write(json.dumps(r | {"embedding": [round(float(x), 6) for x in v]}) + "\n")
    cities = sum(t["text"].count("had an AQI") for t in records)
    print(f"{len(records)} chunks ({cities} city rows) -> {out}")


if __name__ == "__main__":
    main()
