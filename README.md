# ITDCarry

ITDCarry runs getITD on public FLT3 sequencing reads and compares detected ITD
lengths with the fragment-analysis calls published for each sample. It runs
locally or on GitHub Actions; no web service or cloud account is required.

**Current status:** a 15-sample pilot on a public AML cohort. getITD 1.5.17
recovered 8 of 10 published ITD lengths at its default read-support threshold
(7 of 10 at a stricter one) and made no calls in the 5 fragment-analysis
negatives. Three of the recovered lengths (63, 78 and 90 bp) rest only on
trailing calls, where getITD saw part of the insert and estimated the full
length (see [Trailing-only matches](#trailing-only-matches)). This is a
length-only pilot, not a validation; see
[Results](#results-15-sample-pilot-15-december-2026) and
[Limitations](#limitations).

## Public benchmark

The benchmark is the 185-sample AML capture-sequencing cohort described by
[Boudry et al. (2022)](https://doi.org/10.1186/s12859-022-04983-6): 114 samples with FLT3-ITD calls and 71 without calls by
fragment analysis. The study reports 2 x 121 bp sequencing, a median of 4.8
million read pairs per sample, and public SRA accessions. The bundled
`data/public_benchmark/samples.tsv` records those accessions and the reference
ITD lengths and ratios; `flt3_exon14-15_GRCh38.fa` is the study's target
reference sequence.

The reference method reports ITD length and ratio, not complete ITD sequence.
ITDCarry therefore measures length recovery against that reference and lists
additional getITD calls separately. It cannot distinguish different ITDs of
the same length, claim exact sequence concordance, or classify every extra
call as false positive. These archived
human sequencing reads are downloaded on demand and must not be committed to
the repository.

## What is implemented

- `pipeline/benchmark.py` downloads one or more cohort samples from ENA, checks
  the published MD5 checksums, keeps read pairs that share an exact spaced
  15-mer with the FLT3 reference, and runs the vendored getITD 1.5.17 twice on
  the same reads: minimum 2 unique supporting reads (getITD default) and
  minimum 5.
- Each sample gets a `report.json` (schema 2) with every call's length, start
  and end in the reference window, trailing flag, inserted sequence, chr13
  coordinates, VAF and read support, plus the caller settings, caller commit,
  reference checksum and FASTQ checksums.
- A published length counts as recovered when getITD reports a call of exactly
  that length in the same sample. Calls at other lengths are listed, not
  scored.
- Trailing calls that start at reference base 1 are excluded as
  reference-boundary artifacts and listed separately (see below).
- For capture reads, getITD's amplicon-primer and duplicate-read filters are
  disabled, following the maintainer's guidance in
  [upstream issue #6](https://github.com/tjblaette/getitd/issues/6). Read
  direction is taken from the R1/R2 files. Other caller thresholds keep the
  getITD 1.5.17 defaults and are recorded in each report.
- `pipeline/summarize.py` turns a folder of reports into a Markdown summary;
  `pipeline/viewer.py` turns it into a single static HTML results page.
- `.github/workflows/benchmark.yml` runs a chosen set of samples on GitHub
  Actions, one job per sample, and publishes the summary.

## Proposed, not implemented

These are planned and are not in the code yet: matching by position and
sequence (data is now stored but unused), tolerance matching (for example
±3 bp) with one-to-one allele assignment, sensitivity and specificity with
confidence intervals on the full cohort, comparison of getITD VAF with the
fragment-analysis ratio, a measured sensitivity for the read prefilter,
`infer_sense_from_alignment = True` for capture reads (tested on one sample on
a side branch only), and a separate synthetic-read benchmark with known
insertions.

## Run an analysis

### Locally

Python 3.11–3.14 and `curl` are required.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
pytest                              # unit tests, no downloads
python -m pipeline.benchmark --list positive
python -m pipeline.benchmark --accession SRR15006397 --threads 4
```

Each run downloads that sample's paired FASTQs (several hundred MB), so expect
minutes per sample. Raw reads go to `data/raw/` and reports to
`results/real_benchmark/<accession>/report.json`; both are ignored by Git and
the archived human reads must not be committed. Several accessions can be
given to `--accession`.

Summarize and view any folder of reports:

```bash
python -m pipeline.summarize results/real_benchmark > summary.md
python -m pipeline.viewer results/real_benchmark results.html
```

### On GitHub Actions

Open **Actions → Benchmark → Run workflow**. The default input is the
15-sample set below (10 positive and 5 negative samples drawn with
`random.seed(2026)` from `samples.tsv`); any space-separated SRR list can be
given instead. Each sample runs as its own job (three at a time) and uploads
its full output as an artifact named `report-<accession>`. A final job writes
the cohort summary to the run page and uploads it as `benchmark-summary`.

## Results: 15-sample pilot (15 December 2026)

Run: GitHub Actions run 49475713184 on commit 0bbbfae (the reference-boundary
fix, merged to main as 38bcbbd), getITD 1.5.17. The 15 reports are committed in
[`docs/pilot-2026-12-15/reports/`](docs/pilot-2026-12-15/reports/), the
generated summary in
[`docs/pilot-2026-12-15/summary.md`](docs/pilot-2026-12-15/summary.md), and a
static results page in
[`docs/pilot-2026-12-15/index.html`](docs/pilot-2026-12-15/index.html)
(download and open in a browser; no server needed).

| Sample | Fragment analysis | Published length (ratio) | Min 2 unique reads | Min 5 unique reads |
|---|---|---|---|---|
| SRR15006395 | positive | 21 (0.012) | found 21; also 6 bp | found 21 |
| SRR15006444 | positive | 27 (0.78) | found 27 | found 27 |
| SRR15006453 | positive | 192 (0.14) | missed | missed |
| SRR15006461 | positive | 48 (0.16) | found 48 | found 48 |
| SRR15006506 | positive | 21 (0.48) | found 21 | found 21 |
| SRR15006524 | positive | 78 (0.42) | found 78 | found 78 |
| SRR15006544 | positive | 90 (0.05); 210 (0.01) | found 90, missed 210 | missed both |
| SRR15006545 | positive | 63 (0.06) | found 63 | found 63 |
| SRR15195862 | positive | 21 (2.87) | found 21 | found 21 |
| SRR15006418 | positive | -3 (0.35) | not scored | not scored |
| SRR15006411, SRR15006473, SRR15006496, SRR15006511, SRR15006514 | negative | none | no call | no call |

| | Min 2 unique reads | Min 5 unique reads |
|---|---|---|
| Published lengths recovered (exact length) | 8 / 10 | 7 / 10 |
| Scored positives with every published length recovered | 7 / 9 | 7 / 9 |
| Negatives with any kept call | 0 / 5 | 0 / 5 |
| Samples with an excluded boundary call | 15 / 15 (33 and 42 bp) | 12 / 15 (42 bp) |

SRR15006418 is published as -3, which is not a duplication length, so it is
not scored. The 6 bp call in SRR15006395 (0.2% VAF, 2 unique reads, minimum 2
only) is not explained and is not classified as a false positive. Ratios are
the published fragment-analysis mutant-to-wild-type ratios and are shown for
context only; they were not compared with getITD's VAF.

### Trailing-only matches

getITD marks a call as trailing when the reads cover only part of the insert;
it then estimates the full ITD length from where the partial insert aligns.
Three recovered lengths are supported only by trailing calls:

| Sample | Published length | Thresholds | Insert bases seen (longest call) |
|---|---|---|---|
| SRR15006545 | 63 bp | min 2 and min 5 | 7 |
| SRR15006524 | 78 bp | min 2 and min 5 | 45 |
| SRR15006544 | 90 bp | min 2 only | 18 |

These still count as recovered under the exact-length rule, but the length
is getITD's estimate rather than an observed full insert, and the `sequence`
stored in `report.json` for these calls is partial. Every other recovered
length (21, 27 and 48 bp) has at least one non-trailing call of that length.

## Reference-boundary calls

The first version of this pipeline reported a 42 bp ITD in every sample of a
15-sample run, including all five fragment-analysis negatives. That call was an
artifact of the reference window, not a duplication: capture reads extend past
the 5' edge of the 670 bp reference, getITD treats the overhang as a trailing
insert starting at reference base 1, and sizes it from a look-alike sequence
42 bp downstream. The overhanging sequence matches GRCh38 immediately upstream
of the window (chr13:28034430 onward, minus strand).

Reports now exclude calls that getITD marks as trailing **and** that start at
reference base 1, and list them under `excluded_reference_boundary_calls`. No
call is excluded by length, so a real 42 bp ITD elsewhere in the window is still
scored. Widening the reference was not chosen because capture reads overhang any
window edge, so it would move the problem rather than remove it. Each call in
`report.json` now records its amplicon start and end, trailing flag, inserted
sequence and getITD's chr13 coordinates, so such calls can be checked later
without the full caller output.

## Limitations

- **Pilot size.** 15 of 185 cohort samples (10 alleles scored). This is far too
  few to estimate sensitivity or specificity, and no confidence intervals are
  reported.
- **Length only.** The reference method gives length and ratio, not sequence.
  An exact-length match does not prove the same duplication, and two different
  ITDs of the same length cannot be told apart. Position and sequence are
  stored but not used for matching.
- **Trailing-only matches.** 63, 78 and 90 bp are recovered only through
  trailing calls whose length getITD estimated from a partial insert (7, 45
  and 18 bp seen); their stored sequence is partial.
- **Unexplained misses.** 192 bp (SRR15006453) and 210 bp (SRR15006544) are
  missed at both thresholds, and 90 bp (SRR15006544) is missed at minimum 5.
  The causes have not been established; ITDs that are long relative to the read
  length are one hypothesis that has not been tested.
- **Unexplained extra call.** The 6 bp call in SRR15006395 is not explained.
  Extra calls are not counted as false positives, because fragment analysis
  may miss what sequencing finds and vice versa.
- **First-version artifact.** The first version reported a 42 bp ITD in all 15
  samples, including every negative; the exclusion rule above fixes it. Only
  the 5' edge of the reference window was examined; the 3' edge has not been
  checked for a similar effect.
- **Untested components.** The read prefilter's sensitivity has not been
  measured. `infer_sense_from_alignment` is still `False` on main, although the
  getITD maintainer recommends `True` for capture reads.
- **Not clinical.** This is a computational reproduction on an archived research
  cohort. It is not a clinical validation, diagnosis or treatment
  recommendation, and it has none of the analytical validation a clinical
  assay requires.

## Data sources

The reference calls, run
list, and target sequence are transcribed from FiLT3r repository commit
[`f9d7e47`](https://gitlab.univ-lille.fr/filt3r/filt3r/-/tree/f9d7e47beacb4679329123d4ada0e802322f000c), specifically its
[reproducibility files](https://gitlab.univ-lille.fr/filt3r/filt3r/-/tree/f9d7e47beacb4679329123d4ada0e802322f000c/reproducibility),
[real-data reference table](https://gitlab.univ-lille.fr/filt3r/filt3r/-/blob/f9d7e47beacb4679329123d4ada0e802322f000c/tests/real_data/genescan_sra_corrected.csv),
and [target FASTA](https://gitlab.univ-lille.fr/filt3r/filt3r/-/blob/f9d7e47beacb4679329123d4ada0e802322f000c/data/flt3_exon14-15.fa).

## Included caller

The `vendor/getitd/` directory contains the MIT-licensed getITD 1.5.17 core,
pinned to commit `d5b80410bdf8dfe00474cd8b51fdf27c5ba0911b`. ITDCarry adds the
public cohort data manifest and analysis runner; it does not modify the caller.
