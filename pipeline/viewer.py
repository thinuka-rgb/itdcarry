"""Build a single static HTML page from a directory of ITDCarry report.json files.

Usage: python -m pipeline.viewer REPORTS_DIR OUTPUT_HTML [--run-label TEXT]

Every number on the page is computed from the reports. The hand-written text
(explanations, per-sample NOTES and the open-questions list) describes the
2026-12-15 15-sample run and must be revised if the sample set changes.
"""
from __future__ import annotations

import argparse
import json
from html import escape
from pathlib import Path

from pipeline.summarize import trailing_only

PROFILES = (("2", "default_unique_support_threshold"), ("5", "stricter_unique_support_threshold"))

# Observations that the reports alone do not explain. Keep them factual.
NOTES = {
    "SRR15006418": "Published length is -3 (not a duplication), so this sample is not scored.",
    "SRR15006395": "The extra 6 bp call (min 2 only, 2 unique reads) is not explained or classified.",
    "SRR15006453": "192 bp missed at both thresholds; cause not established.",
    "SRR15006544": "210 bp missed at both thresholds; 90 bp found at min 2 only (2 unique reads). Cause not established.",
}


def esc(value) -> str:
    return escape(str(value), quote=True)


def load(directory: Path) -> list[dict]:
    paths = sorted(directory.rglob("report.json"))
    if not paths:
        raise SystemExit(f"no report.json files under {directory}")
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def scored(report: dict) -> bool:
    return report["reference_status"] == "positive" and all(c["length_bp"] > 0 for c in report["reference_calls"])


def stats(reports: list[dict]) -> dict:
    pos = [r for r in reports if scored(r)]
    neg = [r for r in reports if r["reference_status"] == "negative"]
    out = {"n": len(reports), "pos": len(pos), "neg": len(neg),
           "unscored": sorted(r["run_accession"] for r in reports
                              if r["reference_status"] == "positive" and not scored(r))}
    for t, key in PROFILES:
        prof = [r["getitd_profiles"][key] for r in pos]
        hit = sum(len(p["reference_lengths_recovered_bp"]) for p in prof)
        total = hit + sum(len(p["reference_lengths_not_recovered_bp"]) for p in prof)
        out[t] = {
            "hit": hit, "total": total,
            "full": sum(not p["reference_lengths_not_recovered_bp"] for p in prof),
            "neg_calls": sum(bool(r["getitd_profiles"][key]["calls"]) for r in neg),
            "excluded": sum(bool(r["getitd_profiles"][key].get("excluded_reference_boundary_calls")) for r in reports),
            "excluded_lengths": sorted({c["length_bp"] for r in reports
                                        for c in r["getitd_profiles"][key].get("excluded_reference_boundary_calls", [])}),
        }
    return out


def alleles(reports: list[dict]) -> list[dict]:
    rows = []
    for r in reports:
        if not scored(r):
            continue
        for c in r["reference_calls"]:
            rows.append({"acc": r["run_accession"], "len": c["length_bp"], "ratio": c.get("fragment_analysis_ratio"),
                         **{t: c["length_bp"] in r["getitd_profiles"][k]["reference_lengths_recovered_bp"]
                            for t, k in PROFILES}})
    return sorted(rows, key=lambda a: a["len"])


def chart(rows: list[dict]) -> str:
    top = max(a["len"] for a in rows)
    scale = 10 * -(-top // 10) + 10
    items = []
    for a in rows:
        state = "both" if a["2"] and a["5"] else "two" if a["2"] else "none"
        label = {"both": "found at min 2 and min 5", "two": "found at min 2 only", "none": "missed at both"}[state]
        items.append(
            f'<li class="{state}"><span class="acc">{esc(a["acc"])}</span>'
            f'<span class="track"><span class="bar" style="width:{100 * a["len"] / scale:.1f}%"></span>'
            f'<span class="len">{esc(a["len"])} bp</span></span><span class="st">{label}</span></li>')
    return '<ul class="alleles">' + "".join(items) + "</ul>"


def fmt_calls(calls: list[dict]) -> str:
    if not calls:
        return "-"
    return ", ".join(f'{c["length_bp"]} bp at {c["start_amplicon_bp"]}{" (trailing)" if c["trailing"] else ""}' for c in calls)


def lengths(values) -> str:
    return ", ".join(f"{v}" for v in values) or "-"


def sample_rows(reports: list[dict]) -> str:
    order = {"positive": 0, "negative": 1}
    out = []
    for r in sorted(reports, key=lambda r: (order.get(r["reference_status"], 2), r["run_accession"])):
        ref = "; ".join(f'{c["length_bp"]} bp (ratio {c.get("fragment_analysis_ratio")})' for c in r["reference_calls"]) or "none"
        status = r["reference_status"] + ("" if scored(r) or r["reference_status"] == "negative" else ", not scored")
        cells = [f'<td><a href="#{esc(r["run_accession"])}">{esc(r["run_accession"])}</a></td>', f"<td>{esc(status)}</td>", f"<td>{esc(ref)}</td>"]
        for _, key in PROFILES:
            p = r["getitd_profiles"][key]
            if r["reference_status"] == "negative":
                txt = "no call" if not p["calls"] else f'{len(p["calls"])} call(s)'
                cls = "ok" if not p["calls"] else "warn"
            elif not scored(r):
                txt, cls = "not scored", "muted"
            else:
                hit, miss = p["reference_lengths_recovered_bp"], p["reference_lengths_not_recovered_bp"]
                txt = ("found " + lengths(hit) if hit else "") + ("; " if hit and miss else "") + ("missed " + lengths(miss) if miss else "")
                cls = "ok" if not miss else "warn" if hit else "bad"
            extra = p["additional_getitd_lengths_bp"]
            if extra:
                txt += f"; other: {lengths(extra)} bp"
            cells.append(f'<td class="{cls}">{esc(txt)}</td>')
        excl = r["getitd_profiles"][PROFILES[0][1]].get("excluded_reference_boundary_calls", [])
        cells.append(f"<td>{esc(lengths(sorted({c['length_bp'] for c in excl})))}</td>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    return "".join(out)


def call_table(calls: list[dict]) -> str:
    if not calls:
        return '<p class="none">No calls.</p>'
    head = "<tr><th>Length</th><th>Start-end (window bp)</th><th>Trailing</th><th>chr13 start</th><th>VAF %</th><th>Unique reads</th><th>Total reads</th><th>Inserted sequence</th></tr>"
    body = "".join(
        f'<tr><td>{esc(c["length_bp"])}</td><td>{esc(c["start_amplicon_bp"])}-{esc(c["end_amplicon_bp"])}</td>'
        f'<td>{"yes" if c["trailing"] else "no"}</td><td>{esc(c["start_chr13_bp"])}</td><td>{c["vaf_percent"]:.2f}</td>'
        f'<td>{esc(c["unique_supporting_reads"])}</td><td>{esc(c["total_supporting_reads"])}</td><td><code>{esc(c["sequence"])}</code></td></tr>'
        for c in calls)
    return f'<div class="scroll"><table class="stack calls"><thead>{head}</thead><tbody>{body}</tbody></table></div>'


def details(reports: list[dict]) -> str:
    out = []
    order = {"positive": 0, "negative": 1}
    for r in sorted(reports, key=lambda r: (order.get(r["reference_status"], 2), r["run_accession"])):
        acc = r["run_accession"]
        pre = r["prefilter"]
        ref = "; ".join(f'{c["length_bp"]} bp' for c in r["reference_calls"]) or "no ITD"
        parts = [f'<details id="{esc(acc)}"><summary><b>{esc(acc)}</b> <span>fragment analysis: {esc(ref)}</span></summary>']
        if acc in NOTES:
            parts.append(f'<p class="note">{esc(NOTES[acc])}</p>')
        parts.append(f'<p class="meta">Read pairs kept by the prefilter: {pre["read_pairs_retained"]:,} of {pre["read_pairs_total"]:,}. '
                     f'Completed {esc(r["completed_at_utc"][:10])}.</p>')
        for t, key in PROFILES:
            p = r["getitd_profiles"][key]
            parts.append(f"<h4>Minimum {t} unique reads: kept calls</h4>" + call_table(p["calls"]))
            parts.append(f"<h4>Minimum {t} unique reads: excluded boundary calls</h4>" + call_table(p.get("excluded_reference_boundary_calls", [])))
        parts.append("</details>")
        out.append("".join(parts))
    return "".join(out)


CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#0d1416);--ink:light-dark(#14161a,#e8ecec);--mute:light-dark(#5b6168,#9aa5a7);--rule:light-dark(#d9dcdf,#2a3437);--teal:light-dark(#0b5d63,#5fc3c9);--soft:light-dark(#e7f1f1,#14282a);--bad:light-dark(#a3302a,#ff8a80);--warn:light-dark(#8a5a00,#ffc46b)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif;overflow-x:clip}
.band{padding:clamp(24px,4vw,56px) max(5vw,16px);max-width:1240px;margin:auto}
h1{font:400 clamp(30px,4.6vw,48px)/1.08 'Libre Caslon Text',Georgia,serif;margin:0 0 14px;max-width:22em}
h2{font:400 26px/1.2 'Libre Caslon Text',Georgia,serif;margin:0 0 12px}
h4{font-size:14px;margin:18px 0 6px;color:var(--mute)}
p{max-width:70ch}.lede{color:var(--mute);font-size:17px}
.caveat{border-left:3px solid var(--teal);background:var(--soft);padding:12px 16px;max-width:80ch}
.figs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:0;border-top:2px solid var(--ink);margin:28px 0}
.figs div{padding:14px 16px 14px 0;border-bottom:1px solid var(--rule)}
.figs b{display:block;font:400 40px/1 'Libre Caslon Text',Georgia,serif;color:var(--teal)}
.figs span{font-size:14px;color:var(--mute)}
.grid{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:40px}
@media(max-width:860px){.grid{grid-template-columns:minmax(0,1fr)}}
.alleles{list-style:none;padding:0;margin:0}
.alleles li{display:grid;grid-template-columns:8.5em minmax(0,1fr) 13em;gap:10px;align-items:center;padding:6px 0;border-bottom:1px solid var(--rule);font-size:14px}
@media(max-width:600px){.alleles li{grid-template-columns:minmax(0,1fr)}}
.track{position:relative;height:22px;display:flex;align-items:center;gap:8px}
.bar{display:block;height:14px;background:var(--teal)}
.two .bar{background:linear-gradient(90deg,var(--teal) 50%,transparent 50%);background-size:8px 100%;outline:1px solid var(--teal)}
.none .bar{background:transparent;outline:1.5px dashed var(--bad)}
.none .st{color:var(--bad)}.two .st{color:var(--warn)}
.len{white-space:nowrap;font-variant-numeric:tabular-nums}
.side dl{margin:0}.side dt{font-weight:600;margin-top:12px}.side dd{margin:2px 0 0;color:var(--mute);font-size:15px}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{text-align:left;padding:7px 10px 7px 0;border-bottom:1px solid var(--rule);vertical-align:top}
th{font-weight:600;border-bottom:2px solid var(--ink)}
td.ok{color:var(--teal)}td.bad{color:var(--bad)}td.warn{color:var(--warn)}td.muted{color:var(--mute)}
a{color:var(--teal)}code{font-size:13px;overflow-wrap:anywhere}
.scroll{overflow-x:auto}
details{border-top:1px solid var(--rule);padding:10px 0}
summary{cursor:pointer;min-height:32px}summary span{color:var(--mute);margin-left:8px}
.note{color:var(--warn)}.meta,.none{color:var(--mute);font-size:14px}
ol li{margin-bottom:8px;max-width:80ch}
footer{color:var(--mute);font-size:14px}
@media(max-width:600px){table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px}.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:8em;text-align:start}.stack td::before{content:attr(data-l);float:inline-start;width:7.5em;margin-inline-start:-8em;white-space:normal;color:var(--mute)}.stack td:empty{display:none}}
"""

LABEL_SCRIPT = ("<script>{for(const c of document.querySelectorAll('.stack td')){let i=0,p=c;"
                "while(p=p.previousElementSibling)i+=p.colSpan;"
                "c.dataset.l=c.closest('table').querySelector('tr').cells[i]?.textContent||''}}</script>")


def trailing_note(reports: list[dict]) -> str:
    rows = trailing_only(reports)
    if not rows:
        return ""
    by_len: dict[tuple[str, int], list] = {}
    for acc, length, t, seen in rows:
        by_len.setdefault((acc, length), []).append((t, seen))
    parts = [f"{length} bp ({esc(acc)}, {max(s for _, s in v)} bases seen, min {' and '.join(t for t, _ in v)})"
             for (acc, length), v in sorted(by_len.items(), key=lambda kv: kv[0][1])]
    return ('<p class="caveat">Recovered only by trailing calls: ' + "; ".join(parts) +
            ". For a trailing call the reads cover part of the insert and getITD estimates the full length, "
            "so these lengths are estimates and the stored sequence is partial.</p>")


def build(reports: list[dict], run_label: str) -> str:
    s = stats(reports)
    two, five = s["2"], s["5"]
    r0 = reports[0]
    settings = r0["caller_settings"]
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ITDCarry pilot results</title>
<meta name="claude:search" content="Static results page for a 15-sample pilot benchmark of the getITD FLT3-ITD caller on public AML capture sequencing reads. It compares detected ITD lengths with published fragment-analysis lengths at two read-support thresholds, lists every call with position and sequence, and shows excluded reference-boundary calls. Laid out like a printed bulletin with a length chart and per-sample tables.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Libre+Caslon+Text&display=swap">
<style>{CSS}</style></head><body>
<header class="band">
<h1>getITD found {two["hit"]} of {two["total"]} published FLT3-ITD lengths in a {s["n"]}-sample pilot, and no calls in the {s["neg"]} negatives</h1>
<p class="lede">ITDCarry ran getITD {esc(r0["caller"].split()[-1])} on public capture-sequencing reads from the Boudry et al. (2022) AML cohort and compared each detected ITD length with the length published from fragment analysis. {esc(run_label)}</p>
<p class="caveat">This is a length-only pilot on {s["n"]} of 185 cohort samples. It is not a clinical validation. Fragment analysis reports length and ratio but not sequence, so a matching length does not prove the same duplication, and extra calls are listed rather than counted as false positives.</p>
<div class="figs">
<div><b>{two["hit"]}/{two["total"]}</b><span>published lengths found, minimum 2 unique reads</span></div>
<div><b>{five["hit"]}/{five["total"]}</b><span>published lengths found, minimum 5 unique reads</span></div>
<div><b>{two["neg_calls"]}/{s["neg"]}</b><span>fragment-analysis negatives with any kept call, at either threshold</span></div>
<div><b>{two["excluded"]}/{s["n"]}</b><span>samples with an excluded reference-boundary call at minimum 2 ({esc(", ".join(map(str, two["excluded_lengths"])))} bp)</span></div>
</div>
{trailing_note(reports)}
</header>
<section class="band grid">
<div><h2>Each published ITD, by length</h2>
<p class="meta">Solid bar: found at both thresholds. Striped: found at minimum 2 only. Dashed red outline: missed at both. {esc(", ".join(s["unscored"]) or "No sample")} is not shown because its published length is not positive.</p>
{chart(alleles(reports))}</div>
<aside class="side"><h2>How it was scored</h2><dl>
<dt>Match rule</dt><dd>A published length counts as found if getITD reports a call of exactly that length in the sample. Position and inserted sequence are stored but not yet used for matching.</dd>
<dt>Thresholds</dt><dd>The same reads are called twice: minimum 2 unique supporting reads (getITD default) and minimum 5.</dd>
<dt>Excluded calls</dt><dd>{esc(r0["call_exclusion_rule"])}</dd>
<dt>Caller settings</dt><dd>infer_sense_from_alignment = {esc(settings["infer_sense_from_alignment"])}, require_indel_free_primers = {esc(settings["require_indel_free_primers"])}, min_read_copies = {esc(settings["min_read_copies"])}, filter_ins_vaf = {esc(settings["filter_ins_vaf"])}.</dd>
<dt>Prefilter</dt><dd>Read pairs need an exact spaced {esc(r0["prefilter"]["kmer_size"])}-mer from the FLT3 reference. Its sensitivity has not been measured.</dd>
</dl></aside>
</section>
<section class="band"><h2>Per sample</h2>
<div class="scroll"><table class="stack"><thead><tr><th>Sample</th><th>Fragment analysis</th><th>Published ITD (ratio)</th><th>Min 2 unique reads</th><th>Min 5 unique reads</th><th>Excluded at base 1 (bp)</th></tr></thead>
<tbody>{sample_rows(reports)}</tbody></table></div>
</section>
<section class="band"><h2>Open questions this pilot does not answer</h2><ol>
<li>Why 192 bp (SRR15006453) and 210 bp (SRR15006544) are missed at both thresholds. Long ITDs may exceed what a single read spans, but this was not tested.</li>
<li>Whether the 6 bp, 0.2% VAF call in SRR15006395 is real, an artifact, or something fragment analysis cannot see.</li>
<li>Whether the 3' edge of the reference window causes a similar artifact. Only the 5' edge was examined, because that is where every observed artifact started.</li>
<li>How sensitive the read prefilter is, and how getITD VAF relates to the published fragment-analysis ratio. Neither was measured.</li>
<li>How these figures would change on the full 185-sample cohort, with confidence intervals. Fifteen samples are too few to estimate sensitivity or specificity.</li>
</ol></section>
<section class="band"><h2>Every call, with position and sequence</h2>
<p class="meta">Window positions are on the 670 bp FLT3 exon 14-15 reference (GRCh38 chr13, minus strand). Open a sample to see its kept and excluded calls at both thresholds.</p>
{details(reports)}
</section>
<footer class="band">Generated by <code>python -m pipeline.viewer</code> from {s["n"]} report.json files (schema {esc(", ".join(sorted({str(r["report_schema"]) for r in reports})))}). Caller commit {esc(r0["caller_commit"][:12])}. Reference SHA-256 {esc(r0["reference_sha256"][:12])}.</footer>
{LABEL_SCRIPT}
</body></html>
"""
    return page


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a static HTML results page from report.json files")
    parser.add_argument("reports", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--run-label", default="")
    args = parser.parse_args()
    args.output.write_text(build(load(args.reports), args.run_label), encoding="utf-8")


if __name__ == "__main__":
    main()
