import json
from pathlib import Path

from pipeline.viewer import build, stats

REPORTS = sorted(Path(__file__).parents[1].glob("docs/results/2026-12-15/reports/*/report.json"))


def load():
    return [json.loads(p.read_text(encoding="utf-8")) for p in REPORTS]


def test_stats_match_published_run_summary():
    s = stats(load())
    assert (s["n"], s["pos"], s["neg"], s["unscored"]) == (15, 9, 5, ["SRR15006418"])
    assert (s["2"]["hit"], s["2"]["total"], s["5"]["hit"], s["5"]["total"]) == (8, 10, 7, 10)
    assert s["2"]["neg_calls"] == s["5"]["neg_calls"] == 0
    assert (s["2"]["excluded"], s["2"]["excluded_lengths"]) == (15, [33, 42])
    assert (s["5"]["excluded"], s["5"]["excluded_lengths"]) == (12, [42])


def test_page_escapes_report_text():
    reports = load()
    reports[0]["getitd_profiles"]["default_unique_support_threshold"]["calls"][0]["sequence"] = "<script>"
    page = build(reports, "")
    assert "<code>&lt;script&gt;</code>" in page
