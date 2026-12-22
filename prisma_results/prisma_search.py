#!/usr/bin/env python3
"""PRISMA 2020 step 1-2: run the search protocol, de-duplicate, and write a screening sheet.
Run on a computer with internet access:   python3 prisma_search.py
Optional: add exports from Scopus / Web of Science / IEEE Xplore with  --import file.csv --source scopus|wos|ieee
Everything is logged with a timestamp so that the search can be reported and repeated (PRISMA items 6, 7, 16a)."""
import argparse, csv, json, re, sys, time, datetime, urllib.parse, urllib.request, xml.etree.ElementTree as ET, os

YEARS = "2021-2026"            # publication window (inclusion criterion I1), as in the reference review
OA = "https://api.openalex.org/works"
# Each query: label, OpenAlex search string (boolean operators must be upper-case), arXiv search_query
QUERIES = [
 ("Q1 ATPG + open tools",       'ATPG AND ("open-source" OR "open source" OR OpenROAD OR Yosys OR Verilator OR OpenLane OR SKY130)',
                                'all:ATPG AND (all:"open source" OR all:OpenROAD OR all:Yosys OR all:Verilator)'),
 ("Q2 scan insertion + open tools", '("scan chain" OR "scan insertion" OR "scan stitching") AND ("open-source" OR "open source" OR OpenROAD OR Yosys OR OpenLane OR SKY130)',
                                'all:"scan chain" AND (all:"open source" OR all:OpenROAD OR all:Yosys)'),
 ("Q3 DFT + open tools",        '("design for testability" OR "design-for-test" OR "design for test" OR DFT) AND ("open-source" OR "open source" OR OpenROAD OR Yosys OR OpenLane)',
                                'all:"design for testability" AND (all:"open source" OR all:OpenROAD OR all:Yosys)'),
 ("Q4 BIST + open hardware",    '("built-in self-test" OR BIST OR LBIST OR MBIST) AND ("open-source" OR "open source" OR "RISC-V" OR OpenTitan OR SKY130)',
                                'all:"built-in self-test" AND (all:"open source" OR all:"RISC-V")'),
 ("Q5 fault simulation / test generation tools", '("fault simulation" OR "test pattern generation" OR "fault simulator") AND ("open-source" OR "open source" OR Verilator OR Yosys OR "SAT solver")',
                                'all:"test pattern generation" AND (all:"open source" OR all:Verilator OR all:Yosys)'),
 ("Q6 commercial vs open DFT",  '(TestMAX OR Tessent OR "DFT Compiler" OR TetraMAX OR "Modus DFT") AND (ATPG OR "scan chain" OR "scan insertion")',
                                'all:ATPG AND (all:Tessent OR all:TestMAX OR all:"DFT Compiler")'),
 ("Q7 test and security / ML with scan", '(ATPG OR "scan chain") AND ("machine learning" OR "reinforcement learning" OR "large language model" OR "hardware Trojan" OR "scan-based attack")',
                                'all:ATPG AND (all:"machine learning" OR all:"large language model")'),
]
STOP = re.compile(r"[^a-z0-9]+")
def norm(t): return STOP.sub(" ", (t or "").lower()).strip()

def http(url):
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": os.environ.get("PRISMA_USER_AGENT", "prisma-search/1.0")}), timeout=60) as r:
                return r.read()
        except Exception as e:
            print("  retry", k, e, file=sys.stderr); time.sleep(3 * (k + 1))
    raise SystemExit("network failure: " + url)

def abstract_of(w):
    inv = w.get("abstract_inverted_index")
    if not inv: return ""
    pos = {}
    for word, idx in inv.items():
        for i in idx: pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))

def openalex(query):
    recs, cursor, count = [], "*", None
    while cursor:
        q = {"search": query, "filter": f"publication_year:{YEARS},language:en", "per-page": "200", "cursor": cursor,
             "select": "id,doi,title,publication_year,type,primary_location,abstract_inverted_index"}
        d = json.loads(http(OA + "?" + urllib.parse.urlencode(q)))
        count = d["meta"]["count"]
        for w in d["results"]:
            src = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
            recs.append(dict(id=w["id"], doi=(w.get("doi") or "").replace("https://doi.org/", "").lower(), title=w.get("title") or "",
                             year=w.get("publication_year"), venue=src, type=w.get("type") or "", abstract=abstract_of(w), db="OpenAlex"))
        cursor = d["meta"].get("next_cursor"); time.sleep(0.2)
        if not d["results"]: break
    return count, recs

def arxiv(sq):
    recs, start, total = [], 0, None
    ns = {"a": "http://www.w3.org/2005/Atom", "o": "http://a9.com/-/spec/opensearch/1.1/"}
    while True:
        u = "http://export.arxiv.org/api/query?" + urllib.parse.urlencode({"search_query": sq, "start": start, "max_results": 200, "sortBy": "submittedDate"})
        root = ET.fromstring(http(u)); total = int(root.find("o:totalResults", ns).text)
        ents = root.findall("a:entry", ns)
        for e in ents:
            y = int(e.find("a:published", ns).text[:4])
            if y < 2021: continue
            doi = ""
            for l in e.findall("a:link", ns):
                pass
            recs.append(dict(id=e.find("a:id", ns).text, doi="", title=" ".join(e.find("a:title", ns).text.split()), year=y, venue="arXiv",
                             type="preprint", abstract=" ".join(e.find("a:summary", ns).text.split()), db="arXiv"))
        start += 200; time.sleep(3.1)
        if start >= total or not ents: break
    return total, recs

def read_import(path, source):
    cols = {"scopus": ("Title", "DOI", "Year", "Abstract", "Source title"), "wos": ("Article Title", "DOI", "Publication Year", "Abstract", "Source Title"),
            "ieee": ("Document Title", "DOI", "Publication Year", "Abstract", "Publication Title")}[source]
    out = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try: y = int(str(r.get(cols[2]) or 0)[:4])
            except ValueError: y = 0
            if not (2021 <= y <= 2026): continue
            out.append(dict(id=f"{source}:{norm(r.get(cols[0]))[:40]}", doi=(r.get(cols[1]) or "").lower().strip(), title=(r.get(cols[0]) or "").strip(), year=y,
                            venue=r.get(cols[4]) or "", type="", abstract=r.get(cols[3]) or "", db=source))
    return len(out), out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--import", dest="imp", action="append", default=[]); ap.add_argument("--source", action="append", default=[])
    ap.add_argument("--out", default="prisma_out"); a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    log = dict(run_started=datetime.datetime.utcnow().isoformat() + "Z", window=YEARS, searches=[])
    allrecs = []
    for lab, oa_q, ax_q in QUERIES:
        c, r = openalex(oa_q); log["searches"].append(dict(db="OpenAlex", query_label=lab, query=oa_q, filters=f"publication_year:{YEARS},language:en", hits=c, retrieved=len(r)))
        print(f"OpenAlex {lab}: {c} hits, {len(r)} retrieved"); allrecs += [dict(x, query=lab) for x in r]
        c, r = arxiv(ax_q); log["searches"].append(dict(db="arXiv", query_label=lab, query=ax_q, filters="published>=2021", hits=c, retrieved=len(r)))
        print(f"arXiv    {lab}: {c} hits, {len(r)} retrieved"); allrecs += [dict(x, query=lab) for x in r]
    for p, s in zip(a.imp, a.source):
        c, r = read_import(p, s); log["searches"].append(dict(db=s, query_label="manual export", query=p, filters="2021-2026", hits=c, retrieved=len(r)))
        print(f"{s} import: {len(r)} records"); allrecs += [dict(x, query="manual export") for x in r]
    json.dump(allrecs, open(f"{a.out}/raw_records.json", "w"))
    # de-duplication: DOI first, then normalized title + year
    seen_doi, seen_t, uniq, dup = {}, {}, [], 0
    for r in allrecs:
        k = r["doi"] or None; t = (norm(r["title"]), r["year"])
        tgt = seen_doi.get(k) if k else None
        tgt = tgt or seen_t.get(t)
        if tgt is not None:
            tgt["found_by"].add(r["db"] + ":" + r["query"]); dup += 1; continue
        r = dict(r, found_by={r["db"] + ":" + r["query"]}); uniq.append(r)
        if k: seen_doi[k] = r
        seen_t[t] = r
    log.update(records_identified=len(allrecs), duplicates_removed=dup, records_after_dedup=len(uniq))
    KW = re.compile(r"scan|atpg|test pattern|fault|testab|dft|design.for.test|bist|self.test|boundary|jtag|1149|test (point|access|compression|compaction|generation)|stuck.at", re.I)
    with open(f"{a.out}/screening.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["id", "doi", "year", "type", "venue", "title", "abstract", "found_by", "auto_flag",
                                       "stage1_decision(include/exclude)", "stage1_reason", "stage2_decision(include/exclude)", "stage2_reason",
                                       "theme", "q1_aim", "q2_method", "q3_open_tools", "q4_benchmarks", "q5_claims", "quality_basis(abstract/full text)"])
        for r in uniq:
            flag = "" if KW.search(r["title"] + " " + r["abstract"]) else "no test keyword in title/abstract"
            w.writerow([r["id"], r["doi"], r["year"], r["type"], r["venue"], r["title"], r["abstract"], "; ".join(sorted(r["found_by"])), flag, "", "", "", "", "", "", "", "", "", "", ""])
    json.dump(log, open(f"{a.out}/search_log.json", "w"), indent=1)
    print(json.dumps({k: v for k, v in log.items() if k != "searches"}, indent=1)); print("wrote", a.out)
main()
