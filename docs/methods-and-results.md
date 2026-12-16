# ITDCarry: methods and results of a 15-sample pilot

Draft for review · 15 December 2026 · repository: https://github.com/thinuka-rgb/itdcarry

## Question

How well does getITD 1.5.17, an open-source FLT3-ITD caller, recover the ITD
lengths published from fragment analysis when it is run on public
hybrid-capture sequencing reads from AML samples?

## Data

Boudry et al. (2022, BMC Bioinformatics, doi:10.1186/s12859-022-04983-6)
released capture-sequencing reads for 185 AML samples (114 FLT3-ITD positive,
71 negative by fragment analysis) with each sample's fragment-analysis ITD
length(s) and mutant-to-wild-type ratio. The run list, reference table and
670 bp FLT3 exon 14-15 target sequence were taken from the FiLT3r repository
(commit f9d7e47). The target sequence was checked against GRCh38
(chr13:28033760-28034429, minus strand) and matches exactly.

Ten positive and five negative samples were drawn with `random.seed(2026)`.
One positive (SRR15006418) is published with length -3, which is not a
duplication length, so 9 positive samples carrying 10 ITD alleles were scored.

## Methods

For each sample the pipeline downloads the paired FASTQs from ENA and checks
their MD5 sums, keeps read pairs that share an exact spaced 15-mer with the
target, and runs getITD 1.5.17 (pinned commit d5b8041) twice on the same reads:
with its default minimum of 2 unique supporting reads and with a stricter
minimum of 5. getITD's primer and duplicate filters are disabled for capture
data, as its maintainer advises; `infer_sense_from_alignment` is `False`.

A published length counts as recovered if getITD reports a call of exactly
that length in the sample. Other calls are listed but not scored. Trailing
calls that start at reference base 1 are excluded as reference-boundary
artifacts (next section). The 15 samples ran on GitHub Actions (run
49475713184); every report is committed to the repository.

## A flaw in the first version, and its fix

The first version reported a 42 bp ITD in all 15 samples, including all five
negatives. Inspection showed reads that extend past the 5' edge of the
reference window: getITD treated the overhang as a trailing insertion at base
1 and sized it from a look-alike sequence 42 bp downstream. The overhanging
bases match GRCh38 immediately upstream of the window. The fix excludes calls
that are both trailing and start at base 1, and lists them separately; no call
is filtered by length, and no recovered allele was affected. Reports now also
store each call's position, inserted sequence and chr13 coordinates.

## Results

| | Min 2 unique reads | Min 5 unique reads |
|---|---|---|
| Published ITD lengths recovered | 8 / 10 | 7 / 10 |
| Scored positives with every length recovered | 7 / 9 | 7 / 9 |
| Negatives with any kept call | 0 / 5 | 0 / 5 |
| Samples with an excluded boundary call | 15 / 15 | 12 / 15 |

Recovered: 21 bp (three samples), 27, 48, 63 and 78 bp at both thresholds, and
90 bp at minimum 2 only (2 unique reads, 0.2% VAF). Missed at both thresholds:
192 bp (SRR15006453) and 210 bp (SRR15006544). One extra call was kept: 6 bp
at 0.2% VAF with 2 unique reads in SRR15006395 (minimum 2 only). Excluded
boundary calls were 42 bp in every sample plus one 33 bp call.

Three recovered lengths rest only on trailing calls, where the reads covered
part of the insert and getITD estimated the full length: 63 bp (SRR15006545,
7 insert bases seen) and 78 bp (SRR15006524, 45 bases seen) at both
thresholds, and 90 bp (SRR15006544, 18 bases seen) at minimum 2. For these
calls the sequence stored in `report.json` is partial. The 21, 27 and 48 bp
recoveries each include a non-trailing call.

## What this does not show

- Fifteen samples cannot estimate sensitivity or specificity; no confidence
  intervals are given and none would be meaningful at this size.
- Matching is by exact length. Fragment analysis gives no sequence, so a
  matching length does not prove the same duplication.
- The two long-ITD misses and the 6 bp call are unexplained. Extra calls are
  not called false positives.
- Three of the recovered lengths (63, 78, 90 bp) are getITD estimates from
  partially seen inserts, not fully observed duplications.
- Only the 5' window edge was examined for boundary artifacts; the 3' edge
  was not checked.
- The read prefilter's sensitivity and the relation between getITD VAF and the
  fragment-analysis ratio were not measured.
- This is research software on an archived cohort, not a clinical validation.

## Next steps (proposed, not done)

Run the full cohort; match by position and sequence with ±3 bp tolerance and
one-to-one allele assignment; report agreement with Wilson confidence
intervals; test `infer_sense_from_alignment = True`; investigate the long-ITD
misses; benchmark the prefilter; and add a separate synthetic-read benchmark
with known insertions.
