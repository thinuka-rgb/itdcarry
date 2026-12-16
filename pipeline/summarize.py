from __future__ import annotations

import json
import sys
from pathlib import Path

PROFILES = {"2": "default_unique_support_threshold", "5": "stricter_unique_support_threshold"}


def trailing_only(reports: list[dict]) -> list[tuple[str, int, str, int]]:
    """Recovered lengths whose matching calls are all trailing (partial insert, length estimated by getITD).

    Returns (accession, length_bp, threshold, longest inserted sequence seen in bp).
    """
    rows = []
    for r in reports:
        for threshold, key in PROFILES.items():
            p = r["getitd_profiles"][key]
            for length in p["reference_lengths_recovered_bp"]:
                matches = [c for c in p["calls"] if c["length_bp"] == length]
                if matches and all(c.get("trailing") for c in matches):
                    rows.append((r["run_accession"], length, threshold, max(len(c.get("sequence", "")) for c in matches)))
    return sorted(rows, key=lambda row: (row[1], row[0], row[2]))


def summarize(reports: list[dict]) -> str:
    # Reference lengths <= 0 (e.g. a published deletion) cannot be ITD lengths: reported, not scored.
    pos = [r for r in reports if r["reference_status"] == "positive"]
    neg = [r for r in reports if r["reference_status"] == "negative"]
    lines = [
        "# ITDCarry benchmark summary",
        "",
        f"{len(pos)} positive and {len(neg)} negative samples completed. Matching is by ITD length only; "
        "extra calls are not classified as false positives. Not a clinical validation.",
        "",
        "## Positives: reference lengths recovered",
        "",
        "| min unique reads | lengths recovered | samples fully recovered | samples with a call |",
        "|---|---|---|---|",
    ]
    skipped = sorted(r["run_accession"] for r in pos if any(c["length_bp"] <= 0 for c in r["reference_calls"]))
    scored = [r for r in pos if r["run_accession"] not in skipped]
    for threshold, key in PROFILES.items():
        found = total = full = any_call = 0
        for r in scored:
            p = r["getitd_profiles"][key]
            hit, miss = len(p["reference_lengths_recovered_bp"]), len(p["reference_lengths_not_recovered_bp"])
            found, total = found + hit, total + hit + miss
            full += miss == 0
            any_call += bool(p["calls"])
        pct = f" ({100 * found / total:.0f}%)" if total else ""
        lines.append(f"| {threshold} | {found}/{total}{pct} | {full}/{len(scored)} | {any_call}/{len(scored)} |")
    if skipped:
        lines += ["", f"Not scored (non-positive published length): {', '.join(skipped)}."]
    partial = trailing_only(reports)
    if partial:
        lines += ["", "Recovered only by trailing calls (getITD saw part of the insert and estimated the full length; "
                  "the stored sequence is partial):", "",
                  "| sample | length (bp) | min unique reads | insert bases seen |", "|---|---|---|---|"]
        lines += [f"| {acc} | {length} | {t} | {seen} |" for acc, length, t, seen in partial]
    lines += ["", "## Negatives: getITD calls in samples with no fragment-analysis call", "",
              "| min unique reads | samples with any call | total calls |", "|---|---|---|"]
    for threshold, key in PROFILES.items():
        calls = [len(r["getitd_profiles"][key]["calls"]) for r in neg]
        lines.append(f"| {threshold} | {sum(c > 0 for c in calls)}/{len(neg)} | {sum(calls)} |")
    lines += ["", "## Excluded reference-boundary calls", "",
              "Trailing calls starting at reference base 1 are excluded before scoring (see call_exclusion_rule in each report).", "",
              "| min unique reads | samples with an excluded call | excluded lengths (bp) |", "|---|---|---|"]
    for threshold, key in PROFILES.items():
        excluded = [r["getitd_profiles"][key].get("excluded_reference_boundary_calls", []) for r in reports]
        lengths = sorted({c["length_bp"] for calls in excluded for c in calls})
        lines.append(f"| {threshold} | {sum(bool(c) for c in excluded)}/{len(reports)} | {';'.join(map(str, lengths)) or '-'} |")
    lines += ["", "## Per sample (min 2 unique reads)", "",
              "| sample | reference | recovered | not recovered | additional getITD lengths | pairs kept |", "|---|---|---|---|---|---|"]
    for r in sorted(reports, key=lambda r: (r["reference_status"], r["run_accession"])):
        p = r["getitd_profiles"][PROFILES["2"]]
        ref = ";".join(str(c["length_bp"]) for c in r["reference_calls"]) or "none"
        join = lambda values: ";".join(map(str, values)) or "-"
        pre = r["prefilter"]
        lines.append(f"| {r['run_accession']} | {ref} | {join(p['reference_lengths_recovered_bp'])} | "
                     f"{join(p['reference_lengths_not_recovered_bp'])} | {join(p['additional_getitd_lengths_bp'])} | "
                     f"{pre['read_pairs_retained']:,}/{pre['read_pairs_total']:,} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    paths = sorted(Path(sys.argv[1]).rglob("report.json"))
    if not paths:
        sys.exit("no report.json files found")
    print(summarize([json.loads(p.read_text(encoding="utf-8")) for p in paths]))


if __name__ == "__main__":
    main()
