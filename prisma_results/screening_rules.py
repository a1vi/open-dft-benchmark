import csv,sys,re,collections,json
csv.field_size_limit(10**9)
STRONG=re.compile(r"\bATPG\b|automatic test pattern|test pattern generation|scan[- ]chain|scan[- ]insertion|scan[- ]design|scan[- ]based|scan[- ]flip|scan[- ]cell|scan[- ]test|scan[- ]path|scan[- ]compression|design[- ]for[- ]test|built[- ]in self[- ]test|\b(?:L|M|A)?BIST\b|fault simulat|stuck[- ]at|fault coverage|test (?:compression|compaction|point insertion)|boundary scan|\bJTAG\b|IEEE 1149|transition[- ]delay fault|delay fault|DFT (?:insertion|flow|tool|compiler)|(?:scan|ATPG|testability|VLSI|ASIC|SoC|BIST|fault)\W+(?:\w+\W+){0,6}DFT\b|\bDFT\W+(?:\w+\W+){0,6}(?:scan|ATPG|testability|VLSI|ASIC|SoC|BIST)",re.I)
WEAK=re.compile(r"testability|test generation|fault model|self[- ]test|test access|fault injection|test vector|test pattern|test cost|test time",re.I)
BAD=re.compile(r"density[- ]functional|first[- ]principles|\bDFT\s*(?:\+|-)?\s*(?:U|D3|calc)|ab initio|Kohn|exchange[- ]correlation|B3LYP|adsorption|molecular dynamics|nanoparticle|catalys|perovskite|graphene|battery|protein|gene\b|genes\b|ATP synthase",re.I)
OPEN=re.compile(r"open[- ]source|open[- ]hardware|open[- ]access (?:tool|flow)|OpenROAD|Yosys|Verilator|OpenLane|SKY130|SkyWater|OpenTitan|RISC-V|\bQuaigh\b|\bAtalanta\b|Icarus|GitHub|FOSS|Chipyard|PicoRV|\bIbex\b|\bSERV\b|LiteX|OpenSTA|SAT[- ]based|SAT solver|PySAT|Tessent|TestMAX|DFT Compiler|TetraMAX|Modus|commercial|Synopsys|Cadence|Siemens|ISCAS|ITC'?99|benchmark",re.I)
def classify(r):
    x=r['title']+' '+r['abstract']
    if r['auto_flag']!='': return 'X1','no test keyword in title/abstract (flagged by search kit)'
    s=bool(STRONG.search(x)); w=bool(WEAK.search(x)); b=bool(BAD.search(x)); o=bool(OPEN.search(x))
    if b and not s: return 'X2','keyword match in another field (e.g. density functional theory, chemistry, biology)'
    if not s and not w: return 'X3','no digital IC test/DFT terminology in title/abstract'
    if not s: return 'X4','only generic test terms (testability, test vectors) without DFT/ATPG/scan/BIST/fault-simulation context'
    if b and s and not re.search(r"\bATPG\b|scan[- ]chain|design[- ]for[- ]test|BIST|stuck[- ]at|fault simulat",x,re.I): return 'X2','keyword match in another field (e.g. density functional theory, chemistry, biology)'
    if not o: return 'X5','DFT/test topic but no open-source tool, benchmark or commercial-tool context in title/abstract (I3 not met)'
    return 'K','candidate: advance to reading'
if __name__=='__main__':
    R=list(csv.DictReader(open(sys.argv[1],encoding='utf-8',errors='replace')))
    c=collections.Counter(); 
    for r in R: c[classify(r)[0]]+=1
    print(c)
    K=[r for r in R if classify(r)[0]=='K']; print(collections.Counter(r['year'] for r in K)); print(sum(1 for r in K if r['abstract']),'with abstract')
