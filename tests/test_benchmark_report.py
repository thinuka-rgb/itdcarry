"""End-to-end report assembly with the download, prefilter and caller stubbed.

The caller output written here is constructed from the reference; it checks
that report fields are wired up, not getITD's behaviour.
"""

import json
import subprocess
from pathlib import Path

from pipeline import benchmark
from pipeline.matching import read_reference

REF = read_reference(benchmark.REFERENCE)
HEADER = ["sample", "length", "start", "vaf", "ar", "coverage", "counts", "trailing", "seq", "sense",
          "external_bp", "counts_unique_total"]


def _row(start, length, vaf):
    seq = REF[start - 1 : start - 1 + length]
    return [benchmark_accession, str(length), str(start), str(vaf), str(vaf / (100 - vaf)), "1000", "50",
            "False", seq, "{1, -1}", "0", "8"]


benchmark_accession = "SRR15006397"


def test_report_contains_sequence_position_and_ratio_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(benchmark, "download_fastqs", lambda acc, d: ([tmp_path / "1", tmp_path / "2"], [{"md5": "x"}, {"md5": "y"}]))
    def fake_prefilter(r1, r2, output_dir, source_md5):
        output_dir.mkdir(parents=True, exist_ok=True)
        return {"read_pairs_total": 1, "read_pairs_retained": 1}

    monkeypatch.setattr(benchmark, "prefilter_pairs", fake_prefilter)

    def fake_run(command, cwd, **kwargs):
        threshold = int(command[command.index("-filter_ins_unique_reads") + 1])
        out = Path(cwd) / f"{benchmark_accession}_getitd"
        out.mkdir(parents=True, exist_ok=True)
        rows = [_row(287, 21, 30.0), _row(291, 21, 5.0)]
        if threshold == 2:
            rows.append(_row(300, 42, 1.0))
        (out / "itds_collapsed_hc.tsv").write_text(
            "\n".join("\t".join(r) for r in [HEADER, *rows]) + "\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(benchmark.subprocess, "run", fake_run)
    sample = benchmark.load_samples()[benchmark_accession]
    report = json.loads(benchmark.run_sample(benchmark_accession, sample, tmp_path, tmp_path / "out", 1).read_text())

    assert report["report_schema_version"] == 2
    default = report["getitd_profiles"]["default_unique_support_threshold"]
    assert default["calls"][0]["reference_check"]["exact_tandem_duplication"]
    # Two calls at 287 and 291 are one allele; the 42 bp call is another.
    assert [a["allele_label"] for a in default["distinct_alleles"]] == ["dup21@287-291", "dup42@299-300"]
    fa = default["fragment_analysis_comparison"][0]
    assert fa["reference_length_bp"] == 21 and fa["getitd_summed_vaf_percent"] == 35.0
    assert report["allele_consistency_between_thresholds"]["alleles_lost_at_stricter_threshold"] == ["dup42@299-300"]
    assert default["reference_lengths_recovered_bp"] == [21]
