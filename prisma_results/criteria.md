# Screening criteria (apply to title + abstract; full texts are NOT available)

Review topic: Design for Testability (DFT) and test generation (ATPG) for digital ICs, with emphasis on open-source tools/flows and comparison with commercial tools.
Window 2021-2026 (already applied). Language: English (already applied by the search where possible).

## Inclusion (ALL must hold)
I-a  Subject: the record is about DIGITAL integrated-circuit test: scan/DFT insertion or architecture, ATPG / test pattern generation, fault simulation or fault models, test compression/compaction, BIST (LBIST/MBIST), test access (JTAG/IEEE 1149/1687/1500, test wrappers, streaming scan), scan-based security, in-field/functional self-test of digital logic (e.g. software self-test libraries), or ML/LLM applied to those tasks.
I-b  Substance: it is a tool-, flow-, method-, benchmark- or evaluation-level contribution (or a survey/review of such work) with technical content. Standard benchmark circuits (ISCAS, ITC'99, open RISC-V cores), open-source tools or hardware, or named commercial DFT/ATPG tools count as evidence of tool/flow/method content.
I-c  Type: peer-reviewed article, conference paper, preprint, thesis, or technical report.

## Exclusion reasons (use exactly one code)
E1  analog-only, mixed-signal-only or board/system-level test with no digital scan/DFT/ATPG/BIST content
E2  keyword match in another field (chemistry, materials DFT, biology, finance e.g. BIST 30 index, geology faults, power-grid faults, machine/plant fault diagnosis, etc.)
E3  no technical content on scan/DFT/ATPG/fault simulation/BIST/test access: software testing, DNN/accelerator reliability or soft-error/fault-injection studies with no test-generation/DFT/BIST/fault-simulation-for-test content, hardware verification/fuzzing without test generation for manufacturing faults, general EDA or ML surveys without test content, fault-tolerance schemes, hardware-security papers without scan/test-infrastructure content
E5  on topic (digital IC test) but no usable substance (pure opinion, marketing, market overview, teaching-material fragments with no method/tool/benchmark detail)
E4  duplicate report of the same study already present in the batch (state which id)
Use "include" only when I-a, I-b and I-c all hold. If the abstract is missing and the title alone cannot establish I-a and I-b, exclude with E3 or E5 and say "title only". When unsure between include and exclude on a clear digital-test topic, include.

## Theme (one per included record)
scan/DFT insertion | ATPG | fault simulation | BIST | test access/security | ML for test | in-field/functional self-test | commercial comparison | other
(commercial comparison = the record compares or benchmarks named commercial and open tools)

## Quality score (MMAT-style, adapted for tool/benchmark studies), included records only
Score each 1 (yes) or 0 (no or cannot tell from the abstract):
q1_aim: the aim/question is clearly stated
q2_method: the method is described well enough that it could be repeated
q3_open_tools: open tools, open benchmarks, open data or code release are stated
q4_benchmarks: benchmarks/designs used are appropriate (standard or real designs, stated)
q5_claims: quantitative results are reported that support the claims
quality_basis: "abstract" if the abstract was available, otherwise "title only"
Be conservative: 1 only when the abstract explicitly supports it.
