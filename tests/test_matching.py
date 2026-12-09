"""Tests for position-, sequence- and ratio-level matching.

All ITDs here are constructed from the bundled reference so that expected
answers follow from the sequence itself; none are real caller output.
"""

import math
from pathlib import Path

import pytest

from pipeline.matching import (
    TruthITD,
    ar_to_vaf_percent,
    compare_profiles,
    compare_with_fragment_analysis,
    describe_call,
    group_alleles,
    match_to_truth,
    read_reference,
    vaf_percent_to_ar,
)
from pipeline.parse_getitd import ITD, DetectedITD, parse_high_confidence_itds

ROOT = Path(__file__).resolve().parents[1]
REF = read_reference(ROOT / "data" / "public_benchmark" / "flt3_exon14-15_GRCh38.fa")


def dup(start: int, length: int) -> str:
    return REF[start - 1 : start - 1 + length]


def call(start: int, length: int, vaf: float = 10.0, seq: str | None = None) -> DetectedITD:
    return DetectedITD(
        marker=ITD(position=start, length_bp=length, sequence=dup(start, length) if seq is None else seq),
        sample="constructed", vaf_percent=vaf, total_supporting_reads=100, unique_supporting_reads=10,
    )


def test_reference_is_670_bp_coding_orientation():
    assert len(REF) == 670
    # D-F-R-E-Y-E-Y in exon 14 (juxtamembrane domain) reads in frame.
    assert "GATTTCAGAGAATATGAATAT" in REF


def test_exact_duplication_and_equivalent_starts():
    geometry = describe_call(REF, 289, 21, dup(289, 21))
    assert geometry.exact_tandem_duplication
    assert geometry.mismatches_to_wt_tandem == 0
    # ref[s-1] == ref[s+L-1] shifts the same allele across 287..291.
    assert (geometry.equivalent_start_leftmost, geometry.equivalent_start_rightmost) == (287, 291)
    for start in range(287, 292):
        assert describe_call(REF, start, 21, dup(start, 21)).allele_keys == geometry.allele_keys
    assert describe_call(REF, 286, 21, dup(286, 21)).allele_keys != geometry.allele_keys


def test_mutant_haplotype_is_reference_with_insert():
    a = describe_call(REF, 300, 30, dup(300, 30))
    b = describe_call(REF, 300, 30, dup(300, 30))
    assert a.allele_keys == b.allele_keys and len(a.allele_keys) == 1


def test_non_duplicated_insert_is_flagged_not_hidden():
    seq = dup(300, 30)
    altered = seq[:10] + ("A" if seq[10] != "A" else "C") + seq[11:]
    geometry = describe_call(REF, 300, 30, altered)
    assert not geometry.exact_tandem_duplication
    assert geometry.mismatches_to_wt_tandem == 1
    assert geometry.equivalent_start_leftmost is None
    assert any("not an exact copy" in note for note in geometry.notes)


def test_trailing_length_mismatch_is_noted():
    geometry = describe_call(REF, 300, 30, dup(300, 20))
    assert not geometry.exact_tandem_duplication
    assert geometry.mismatches_to_wt_tandem is None
    assert any("trailing" in note for note in geometry.notes)


def test_out_of_range_start_raises():
    with pytest.raises(ValueError):
        describe_call(REF, 0, 21, "A" * 21)


def test_equivalent_calls_collapse_and_vaf_sums():
    calls = [call(287, 21, 20.0), call(291, 21, 5.0), call(286, 21, 3.0)]
    alleles = group_alleles(REF, calls)
    assert len(alleles) == 2
    lead = next(a for a in alleles if a["calls_collapsed"] == 2)
    assert lead["summed_vaf_percent"] == pytest.approx(25.0)
    assert lead["allele_label"] == "dup21@287-291"


def test_ratio_conversion_round_trip():
    assert ar_to_vaf_percent(1.0) == pytest.approx(50.0)
    assert ar_to_vaf_percent(1.8) == pytest.approx(1.8 / 2.8 * 100)
    assert vaf_percent_to_ar(50.0) == pytest.approx(1.0)
    assert vaf_percent_to_ar(100.0) is None
    with pytest.raises(ValueError):
        ar_to_vaf_percent(-0.1)


def test_fragment_analysis_comparison_pools_same_length_calls():
    expected = [{"length_bp": 21, "fragment_analysis_ratio": "0.74"},
                {"length_bp": 48, "fragment_analysis_ratio": "0.2"}]
    calls = [call(287, 21, 30.0), call(286, 21, 10.0), call(300, 42, 2.0)]
    rows = compare_with_fragment_analysis(REF, expected, calls)
    first, second = rows
    assert first["length_recovered"] and first["attributed_calls"] == 2
    assert len(first["distinct_alleles_at_length"]) == 2
    assert first["getitd_summed_vaf_percent"] == pytest.approx(40.0)
    assert first["fragment_analysis_vaf_equivalent_percent"] == pytest.approx(0.74 / 1.74 * 100)
    assert first["log2_allelic_ratio_fold_change"] == pytest.approx(math.log2((40 / 60) / 0.74), abs=1e-6)
    assert not second["length_recovered"]
    assert second["nearest_call_length_delta_bp"] == -6
    assert second["getitd_summed_vaf_percent"] is None


def test_fragment_analysis_length_tolerance_is_explicit():
    rows = compare_with_fragment_analysis(REF, [{"length_bp": 24, "fragment_analysis_ratio": "0.1"}],
                                          [call(300, 21)], length_tolerance_bp=3)
    assert rows[0]["length_recovered"] and rows[0]["length_tolerance_bp"] == 3


def test_threshold_consistency():
    result = compare_profiles(REF, [call(287, 21), call(300, 42)], [call(291, 21)])
    assert result["alleles_lost_at_stricter_threshold"] == ["dup42@299-300"]
    assert result["alleles_only_at_stricter_threshold"] == []


def test_truth_matching_levels():
    truth = [
        TruthITD(start=287, length_bp=21, sequence=dup(287, 21), vaf_percent=30.0, label="A"),
        TruthITD(start=400, length_bp=30, sequence=dup(400, 30), label="B"),
        TruthITD(start=200, length_bp=36, sequence=dup(200, 36), label="C"),
        TruthITD(start=500, length_bp=45, sequence=dup(500, 45), label="D"),
    ]
    altered = dup(402, 30)
    altered = altered[:5] + ("A" if altered[5] != "A" else "C") + altered[6:]
    calls = [
        call(291, 21, 27.5),          # same allele, different representation
        call(402, 30, 5.0, altered),  # right length, 2 bp away, wrong sequence
        call(100, 36, 4.0),           # right length, wrong place
        call(600, 15, 1.0),           # unmatched call
    ]
    result = match_to_truth(REF, truth, calls, position_tolerance_bp=3)
    levels = {row["label"]: row["match_level"] for row in result["truth"]}
    assert levels == {"A": "allele", "B": "length_and_position", "C": "length_only", "D": None}
    assert result["truth"][0]["vaf_error_percentage_points"] == pytest.approx(-2.5)
    assert result["true_positives"] == {"allele": 1, "length_and_position": 2, "length_only": 3}
    assert result["false_negatives"] == {"allele": 3, "length_and_position": 2, "length_only": 1}
    assert result["false_positives"] == {"allele": 3, "length_and_position": 2, "length_only": 1}
    assert result["unmatched_calls"] == ["dup15@600"]


def test_truth_matching_is_one_to_one():
    truth = [TruthITD(start=287, length_bp=21, sequence=dup(287, 21))]
    calls = [call(287, 21, 5.0), call(291, 21, 9.0)]
    result = match_to_truth(REF, truth, calls)
    assert result["true_positives"]["allele"] == 1
    assert result["false_positives"]["allele"] == 1
    assert result["truth"][0]["call_vaf_percent"] == 9.0


def test_parser_reads_optional_getitd_columns(tmp_path):
    path = tmp_path / "itds_hc.tsv"
    header = ["sample", "length", "start", "vaf", "ar", "coverage", "counts", "trailing", "seq", "sense",
              "external_bp", "domains", "start_chr13_bp", "end_chr13_bp", "file", "counts_unique_each",
              "counts_unique_total"]
    row = ["s", "21", "287", "25.0", "0.333", "400", "100", "False", dup(287, 21), "{1, -1}",
           "0", "[]", "28034143", "28034123", "[]", "[]", "12"]
    path.write_text("\t".join(header) + "\n" + "\t".join(row) + "\n", encoding="utf-8")
    parsed = parse_high_confidence_itds(path)[0]
    assert parsed.allelic_ratio == pytest.approx(0.333)
    assert parsed.coverage == 400 and parsed.trailing is False and parsed.external_bp == 0
    assert parsed.start_chr13_bp == 28034143
