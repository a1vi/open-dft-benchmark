# Design for Testability in Open-Source Chip Design Flows

Code and compact results for the systematic review and benchmark of scan insertion, automatic test pattern generation (ATPG) and fault simulation by Md. Atair Rahman Alvi, BRAC University.

**Cite [version v1.0 on Zenodo](https://doi.org/10.5281/zenodo.25532360)** (DOI `10.5281/zenodo.25532360`) for the results in the paper. This [GitHub repository](https://github.com/a1vi/open-dft-benchmark) tracks ongoing work. The full reproduction package, `zenodo_upload.zip`, also contains the RTL, netlists, exported patterns, synthesis logs, figures and screening tables. These files are excluded from Git.

## Check the results with Python

Run the commands from the repository root. The first check uses only the Python standard library. It compares the predicted shift and capture cycles with the measured cycles in all 25 replay logs.

```sh
python3 - <<'PY'
import json
from pathlib import Path

runs = [json.loads(path.read_text()) for path in Path("log2").glob("replay_*.json")]
matches = sum((r["patterns"] + 1) * r["Lmax"] + r["patterns"] == r["fault_free"]["cycles"] for r in runs)
print(f"{matches} of {len(runs)} cycle counts match")
assert matches == len(runs) == 25
PY
```

To regenerate the analysis and plots from the small logs, run the following in a working copy. The analysis rewrites `log2/analysis.json`.

```sh
python3 -m pip install numpy scipy matplotlib
mkdir -p fig
python3 analysis.py
python3 figs2.py
```

| Start here | What to inspect |
| --- | --- |
| [atpg.py](atpg.py), [core.py](core.py), [exp.py](exp.py) | Bit-parallel fault simulation, random patterns, SAT top-up and compaction |
| [scan_or.py](scan_or.py), [aggregate.py](aggregate.py) | Scan insertion and structural checks for seven designs and up to eight chains |
| [shiftsim.py](shiftsim.py), [replay.py](replay.py) | Shift and capture tests, pattern replay and sampled stuck-at faults |
| [models_final.py](models_final.py), [log3/models.json](log3/models.json) | Model calculations and saved results |
| [log](log), [log2](log2), [vsim](vsim) | Scan, ATPG, transition-fault, logic BIST, replay and verification results |
| [prisma_results](prisma_results) | Search log, screening criteria, scripts and review counts |

## Check the systematic review

The search covered OpenAlex, IEEE Xplore and arXiv for 2021–2026. The [search log](prisma_results/search_log.json) records the queries and deduplication procedure. The [review counts](prisma_results/prisma_counts.json) report 63,750 retrieved records, 61,730 screened records and 342 included studies.

Extract the full package in a separate directory. Set `DATA` to its extracted `zenodo_upload` directory. The flow script writes a new counts file and diagram, so use a copy of the screening sheet and search log.

```sh
DATA=/path/to/zenodo_upload
mkdir -p review_check
cp "$DATA/prisma_results/screening.csv" "$DATA/prisma_results/search_log.json" review_check/
python3 prisma_results/screening_rules.py review_check/screening.csv
python3 prisma_results/prisma_flow.py review_check
```

The four automated exclusions in the paper correspond to X1–X4. The supplied classifier splits the remaining 563 records into X5 (302) and K (261). Both groups went on to assessment. Use the recorded decisions in the screening sheet to count the final inclusions.

The original search utility, [prisma_search.py](prisma_results/prisma_search.py), runs live OpenAlex and arXiv queries and can import an IEEE CSV export. It accepts a custom `PRISMA_USER_AGENT` environment variable. Its original title-and-year matching merges empty normalized titles. The final review used database and record ID for those records, as documented in the search log. A fresh search can also differ as databases change.

## Run the hardware experiments

Work in a copy of the extracted package. The study used Python 3.13, Yosys 0.71 via yowasp-yosys, OpenROAD with Python bindings, python-sat with CaDiCaL 1.5.3 and Verilator. Check the `VER` path in `shiftsim.py` against your Verilator installation. The comparison scripts in [fault](fault) also use Fault, nl2bench and Quaigh.

Copy the following SKY130HD files from [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/master/flow/platforms/sky130hd) into `pdk/` by basename.

- `lib/sky130_fd_sc_hd__tt_025C_1v80.lib`
- `lef/sky130_fd_sc_hd.tlef`
- `lef/sky130_fd_sc_hd_merged.lef`

```sh
mkdir -p net log log2 log3 fig vsim
for design in alu8 mac4 fir8 crc32 mult8p cmp32 matchfsm
do
    bash synth.sh "$design"
    python3 -I atpg.py "$design" 8192
done
python3 -I run_scan.py
python3 aggregate.py
python3 -I run_shift.py
python3 -I run_exp.py tf alu8
python3 -I run_exp.py lbist alu8
python3 -I replay.py alu8 4 log2/real_alu8_patterns.json 135
```

Seeds were 12345 for random ATPG, 777 for shift stimulus and 4242 for launch on capture. ISCAS'89 benchmarks and Atalanta test sets are separate inputs from [Atalanta](https://github.com/hsluoyz/Atalanta).

### Limits of the supplied inputs

`models_final.py` requires the exported patterns and two additional inputs absent from the ZIP. The area calculation reads `log/picorv32.stat.txt` and `log/serv_top.stat.txt`. The agreement calculation reads the original spot-check files under `../screen/`. The saved area and agreement values are in [log3/models.json](log3/models.json). The ZIP also lacks the stitched four-chain netlists for PicoRV32 and SERV, so replaying those cores requires generating them first.

## License

Original code, documentation and data are licensed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). Third-party material retains its own terms, including the PicoRV32 and SERV license notices and the rights associated with bibliographic content.
