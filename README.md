# ITDCarry

ITDCarry runs getITD on public FLT3 sequencing reads and compares detected ITD
lengths with the fragment-analysis calls published for each sample. It is now a
local, reproducible analysis workflow; no web service or cloud account is
required.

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

## Run an analysis

Python 3.11–3.14 and `curl` are required. Install the small Python dependency
set and run one sample from the published cohort:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m pipeline.benchmark --accession SRR15006397
```

That sample has a published 21 bp reference ITD. The command downloads its
paired FASTQs from ENA, verifies the published MD5 checksums, streams the reads
to retain pairs with a matching FLT3 reference k-mer, runs the vendored getITD
1.5.17 caller twice on the same read pairs (minimum two versus five unique
supporting reads), and writes a JSON report plus raw caller logs under
`results/real_benchmark/`. Raw downloads live under `data/raw/`; both locations
are ignored by Git.

The caller uses four workers by default; lower or raise this with `--threads`.

## First real-data result

The first run, `SRR15006397`, retained 8,551 of 4,360,381 read pairs after
the exact spaced-k-mer prefilter. With read-direction inference enabled, 13,600
of 17,102 reads (80%) passed alignment, up from 6,682 (39%) when R1 was assumed
to be in the reference direction. getITD reported two 21 bp calls and one 42 bp
call at both support thresholds. The main 21 bp call (443 supporting reads,
VAF 19.5%) is non-trailing; the second 21 bp call and the 42 bp call are
trailing, meaning only part of the insert was sequenced. The published
fragment-analysis table reports a 21 bp ITD at ratio 0.74, so the expected
length was recovered and the extra 42 bp call remains unresolved. Without
direction inference, the five-read threshold kept only the main 21 bp call.
This is one sample, not a cohort performance estimate; the prefilter also still
needs its own sensitivity benchmark before aggregate recall claims are
meaningful.

Use `python -m pipeline.benchmark --list positive` to inspect the available
positive samples. `--list negative` and `--list all` are also supported.
Multiple accessions can be supplied to `--accession`.

For this capture-sequencing dataset, ITDCarry disables getITD's amplicon-primer
and duplicate-read filters, following the maintainer's guidance for
hybrid-capture reads in [upstream issue #6](https://github.com/tjblaette/getitd/issues/6).
Because capture fragments can come from either DNA strand, it also lets getITD
infer each read's direction by aligning it both ways and keeping the better
alignment (`-infer_sense_from_alignment True`, as advised in the same issue),
instead of assuming R1 is always in the reference direction. It compares
the documented two-unique-read threshold with a stricter five-read threshold.
Other caller thresholds retain getITD 1.5.17 defaults and are recorded in each
report.

## Scope

This is a computational reproduction on an archived cohort. The reference
fragment-analysis assay does not provide exact ITD sequences and may have
different detection limits from sequencing. Results are not a clinical
validation, diagnosis, or treatment recommendation. The reference calls, run
list, and target sequence are transcribed from FiLT3r repository commit
[`f9d7e47`](https://gitlab.univ-lille.fr/filt3r/filt3r/-/tree/f9d7e47beacb4679329123d4ada0e802322f000c), specifically its
[reproducibility files](https://gitlab.univ-lille.fr/filt3r/filt3r/-/tree/f9d7e47beacb4679329123d4ada0e802322f000c/reproducibility),
[real-data reference table](https://gitlab.univ-lille.fr/filt3r/filt3r/-/blob/f9d7e47beacb4679329123d4ada0e802322f000c/tests/real_data/genescan_sra_corrected.csv),
and [target FASTA](https://gitlab.univ-lille.fr/filt3r/filt3r/-/blob/f9d7e47beacb4679329123d4ada0e802322f000c/data/flt3_exon14-15.fa).

## Included caller

The `vendor/getitd/` directory contains the MIT-licensed getITD 1.5.17 core,
pinned to commit `d5b80410bdf8dfe00474cd8b51fdf27c5ba0911b`. ITDCarry adds the
public cohort data manifest and analysis runner; it does not modify the caller.
