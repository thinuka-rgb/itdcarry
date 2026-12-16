from pipeline.summarize import summarize


def report(acc, status, ref, recovered, missed, extra, calls):
    profile = {
        "calls": [{"length_bp": n} for n in calls],
        "reference_lengths_recovered_bp": recovered,
        "reference_lengths_not_recovered_bp": missed,
        "additional_getitd_lengths_bp": extra,
    }
    return {
        "run_accession": acc,
        "reference_status": status,
        "reference_calls": [{"length_bp": n} for n in ref],
        "getitd_profiles": {
            "default_unique_support_threshold": profile,
            "stricter_unique_support_threshold": {**profile, "calls": profile["calls"][:1]},
        },
        "prefilter": {"read_pairs_retained": 10, "read_pairs_total": 1000},
    }


def test_summary_counts_and_skips_non_itd_reference():
    text = summarize([
        report("SRR1", "positive", [21], [21], [], [42], [21, 42]),
        report("SRR2", "positive", [24, 60], [24], [60], [], [24]),
        report("SRR3", "positive", [-3], [], [], [], []),
        report("SRR4", "negative", [], [], [], [9], [9]),
    ])
    assert "| 2 | 2/3 (67%) | 1/2 | 2/2 |" in text
    assert "Not scored (non-positive published length): SRR3." in text
    assert "| 2 | 1/1 | 1 |" in text


def test_trailing_only_recoveries_are_listed():
    def profile(calls, recovered):
        return {"calls": calls, "reference_lengths_recovered_bp": recovered,
                "reference_lengths_not_recovered_bp": [], "additional_getitd_lengths_bp": []}
    r = {
        "run_accession": "SRR1", "reference_status": "positive", "reference_calls": [{"length_bp": 63}, {"length_bp": 21}],
        "getitd_profiles": {
            "default_unique_support_threshold": profile(
                [{"length_bp": 63, "trailing": True, "sequence": "CCGATTT"},
                 {"length_bp": 21, "trailing": True, "sequence": "ACGT"},
                 {"length_bp": 21, "trailing": False, "sequence": "A" * 21}], [63, 21]),
            "stricter_unique_support_threshold": profile([], []),
        },
        "prefilter": {"read_pairs_retained": 1, "read_pairs_total": 2},
    }
    text = summarize([r])
    assert "| SRR1 | 63 | 2 | 7 |" in text
    assert "| SRR1 | 21 |" not in text
