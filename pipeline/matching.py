"""Position-, sequence- and allele-level comparison of getITD calls.

Coordinates follow getITD's high-confidence ITD output: ``start`` is the
1-based position of the first base of the wild-type (WT) tandem copy in the
caller reference, ``end = start + length - 1`` and ``seq`` is the inserted
sequence. The bundled reference is in FLT3 coding (transcript) orientation.

Three comparisons are provided:

* ``describe_call`` checks a call against the reference: does the inserted
  sequence equal the WT tandem at the reported position, which equivalent
  positions describe the same mutant allele, and what the mutant haplotype is.
* ``compare_with_fragment_analysis`` matches calls to a length-and-ratio
  reference (the published cohort) and compares getITD VAF with the
  fragment-analysis allelic ratio. Fragment analysis has no sequence, so this
  can never be a sequence-level match.
* ``match_to_truth`` matches calls to a sequence-resolved truth set, as a
  simulation would provide, at allele, position and length levels.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from pipeline.parse_getitd import DetectedITD


def read_reference(path) -> str:
    """Return the single-sequence FASTA (or bare sequence) at ``path``, upper case."""
    with open(path, encoding="ascii") as handle:
        return "".join(line.strip() for line in handle if not line.startswith(">")).upper()


def ar_to_vaf_percent(ar: float) -> float:
    """Allelic ratio (mutant:WT) to mutant fraction in percent."""
    if ar < 0:
        raise ValueError("allelic ratio must be non-negative")
    return ar / (1 + ar) * 100


def vaf_percent_to_ar(vaf: float) -> float | None:
    """Mutant fraction in percent to allelic ratio (mutant:WT); None at 100 %."""
    if not 0 <= vaf <= 100:
        raise ValueError("VAF must be between 0 and 100 percent")
    return None if vaf == 100 else vaf / (100 - vaf)


def _equivalent_duplication_starts(reference: str, start0: int, length: int) -> tuple[int, int]:
    """0-based leftmost and rightmost starts that yield the same duplicated allele.

    Duplicating ``ref[s:s+L]`` gives the same sequence as duplicating
    ``ref[s-1:s-1+L]`` exactly when ``ref[s-1] == ref[s+L-1]``.
    """
    left = start0
    while left > 0 and reference[left - 1] == reference[left + length - 1]:
        left -= 1
    right = start0
    while right + length < len(reference) and reference[right] == reference[right + length]:
        right += 1
    return left, right


def _allele_key(haplotype: str) -> str:
    return hashlib.sha1(haplotype.encode("ascii"), usedforsecurity=False).hexdigest()[:12]


@dataclass(frozen=True)
class CallGeometry:
    """Reference-based description of one ITD call."""

    start: int
    end: int
    length_bp: int
    inserted_sequence: str
    wt_tandem_sequence: str
    mismatches_to_wt_tandem: int | None
    exact_tandem_duplication: bool
    equivalent_start_leftmost: int | None
    equivalent_start_rightmost: int | None
    allele_label: str
    allele_keys: tuple[str, ...]
    placement_ambiguous: bool
    notes: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "start": self.start,
            "end": self.end,
            "length_bp": self.length_bp,
            "inserted_sequence": self.inserted_sequence,
            "wt_tandem_sequence": self.wt_tandem_sequence,
            "mismatches_to_wt_tandem": self.mismatches_to_wt_tandem,
            "exact_tandem_duplication": self.exact_tandem_duplication,
            "equivalent_start_leftmost": self.equivalent_start_leftmost,
            "equivalent_start_rightmost_3prime": self.equivalent_start_rightmost,
            "allele_label": self.allele_label,
            "allele_keys": list(self.allele_keys),
            "placement_ambiguous": self.placement_ambiguous,
            "notes": list(self.notes),
        }


def describe_call(reference: str, start: int, length_bp: int, sequence: str) -> CallGeometry:
    """Check a call's position and sequence against the reference.

    ``start`` is 1-based, as written by getITD.
    """
    reference = reference.upper()
    sequence = sequence.upper()
    notes: list[str] = []
    start0 = start - 1
    if not 0 <= start0 < len(reference):
        raise ValueError(f"start {start} lies outside the {len(reference)} bp reference")
    if length_bp <= 0:
        raise ValueError("ITD length must be positive")
    end0 = start0 + length_bp  # exclusive
    wt_tandem = reference[start0:end0]
    if end0 > len(reference):
        notes.append("WT tandem extends beyond the reference end")
    if len(sequence) != length_bp:
        notes.append(
            f"inserted sequence is {len(sequence)} bp but reported length is {length_bp} bp "
            "(expected for trailing ITDs, whose length getITD infers from the tandem offset)"
        )

    mismatches = None
    if len(sequence) == len(wt_tandem):
        mismatches = sum(a != b for a, b in zip(sequence, wt_tandem))
    exact = mismatches == 0 and len(wt_tandem) == length_bp

    if exact:
        left0, right0 = _equivalent_duplication_starts(reference, start0, length_bp)
        haplotype = reference[:end0] + sequence + reference[end0:]
        keys = (_allele_key(haplotype),)
        label = f"dup{length_bp}@{left0 + 1}" + (f"-{right0 + 1}" if right0 != left0 else "")
        return CallGeometry(
            start, start + length_bp - 1, length_bp, sequence, wt_tandem, 0, True,
            left0 + 1, right0 + 1, label, keys, False, tuple(notes),
        )

    # Not an exact copy of the WT tandem (external bases, mismatches, or a
    # trailing call). getITD does not write whether the insert lies before or
    # after the WT tandem, so both adjacent placements are kept as candidates.
    notes.append("inserted sequence is not an exact copy of the WT tandem at the reported start")
    candidates = sorted({
        reference[:start0] + sequence + reference[start0:],
        reference[: min(end0, len(reference))] + sequence + reference[min(end0, len(reference)):],
    })
    keys = tuple(sorted(_allele_key(h) for h in candidates))
    label = f"ins{len(sequence)}@{start}:{keys[0][:6]}"
    return CallGeometry(
        start, start + length_bp - 1, length_bp, sequence, wt_tandem, mismatches, False,
        None, None, label, keys, len(keys) > 1, tuple(notes),
    )


def _start_window(geometry: CallGeometry) -> tuple[int, int]:
    if geometry.equivalent_start_leftmost is None:
        return geometry.start, geometry.start
    return geometry.equivalent_start_leftmost, geometry.equivalent_start_rightmost


def _window_distance(a: tuple[int, int], b: tuple[int, int]) -> int:
    if a[1] < b[0]:
        return b[0] - a[1]
    if b[1] < a[0]:
        return a[0] - b[1]
    return 0


def same_allele(a: CallGeometry, b: CallGeometry) -> bool:
    """True when the two descriptions can produce the same mutant sequence."""
    return bool(set(a.allele_keys) & set(b.allele_keys))


def describe_calls(reference: str, calls: Sequence[DetectedITD]) -> list[dict]:
    """Per-call report rows with position and sequence verification."""
    rows = []
    for call in calls:
        geometry = describe_call(reference, call.marker.position, call.marker.length_bp, call.marker.sequence)
        row = {
            "length_bp": call.marker.length_bp,
            "start": call.marker.position,
            "sequence": call.marker.sequence,
            "vaf_percent": call.vaf_percent,
            "getitd_allelic_ratio": call.allelic_ratio,
            "coverage": call.coverage,
            "total_supporting_reads": call.total_supporting_reads,
            "unique_supporting_reads": call.unique_supporting_reads,
            "trailing": call.trailing,
            "external_bp": call.external_bp,
            "start_chr13_bp": call.start_chr13_bp,
            "end_chr13_bp": call.end_chr13_bp,
            "reference_check": geometry.as_dict(),
        }
        rows.append(row)
    return rows


def group_alleles(reference: str, calls: Sequence[DetectedITD]) -> list[dict]:
    """Collapse calls that describe the same mutant allele.

    getITD can report one ITD more than once when supporting reads place it at
    different but equivalent positions. Calls are grouped when their candidate
    haplotypes intersect; VAFs of grouped calls are summed because each read
    supports only one call.
    """
    geometries = [describe_call(reference, c.marker.position, c.marker.length_bp, c.marker.sequence) for c in calls]
    parent = list(range(len(calls)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(calls)):
        for j in range(i + 1, len(calls)):
            if same_allele(geometries[i], geometries[j]):
                parent[find(j)] = find(i)
    groups: dict[int, list[int]] = {}
    for i in range(len(calls)):
        groups.setdefault(find(i), []).append(i)
    alleles = []
    for members in groups.values():
        members.sort(key=lambda i: -calls[i].vaf_percent)
        lead = geometries[members[0]]
        vaf = sum(calls[i].vaf_percent for i in members)
        alleles.append({
            "allele_label": lead.allele_label,
            "length_bp": lead.length_bp,
            "exact_tandem_duplication": all(geometries[i].exact_tandem_duplication for i in members),
            "call_starts": [calls[i].marker.position for i in members],
            "calls_collapsed": len(members),
            "summed_vaf_percent": round(vaf, 6),
            "allele_keys": sorted({k for i in members for k in geometries[i].allele_keys}),
        })
    alleles.sort(key=lambda a: (a["length_bp"], -a["summed_vaf_percent"]))
    return alleles


def compare_profiles(reference: str, default_calls: Sequence[DetectedITD], strict_calls: Sequence[DetectedITD]) -> dict:
    """Allele-level consistency between two support thresholds of one sample."""
    default = group_alleles(reference, default_calls)
    strict = group_alleles(reference, strict_calls)
    default_keys = [set(a["allele_keys"]) for a in default]
    strict_keys = [set(a["allele_keys"]) for a in strict]
    lost = [a["allele_label"] for a, keys in zip(default, default_keys) if not any(keys & s for s in strict_keys)]
    gained = [a["allele_label"] for a, keys in zip(strict, strict_keys) if not any(keys & d for d in default_keys)]
    return {
        "alleles_lost_at_stricter_threshold": lost,
        # A stricter filter on the same reads should not create alleles; a
        # non-empty list points to caller non-determinism or a parsing error.
        "alleles_only_at_stricter_threshold": gained,
    }


def compare_with_fragment_analysis(
    reference: str,
    expected: Iterable[dict],
    calls: Sequence[DetectedITD],
    length_tolerance_bp: int = 0,
) -> list[dict]:
    """Match length-and-ratio reference alleles to getITD calls.

    ``expected`` items need ``length_bp`` and ``fragment_analysis_ratio``
    (mutant:WT allelic ratio, as values above 1 in the published table show).
    Every call within the length tolerance is attributed to the reference
    allele, since co-migrating ITDs of equal length cannot be separated by
    fragment analysis. VAFs of attributed calls are summed for the ratio
    comparison. Nothing here is a sequence-level match.
    """
    rows = []
    for item in expected:
        length = int(item["length_bp"])
        ratio = float(item["fragment_analysis_ratio"])
        attributed = [c for c in calls if abs(c.marker.length_bp - length) <= length_tolerance_bp]
        nearest = min(calls, key=lambda c: (abs(c.marker.length_bp - length), -c.vaf_percent), default=None)
        alleles = group_alleles(reference, attributed)
        row = {
            "reference_length_bp": length,
            "fragment_analysis_ratio": ratio,
            "fragment_analysis_vaf_equivalent_percent": round(ar_to_vaf_percent(ratio), 6) if ratio >= 0 else None,
            "length_tolerance_bp": length_tolerance_bp,
            "length_recovered": bool(attributed),
            "nearest_call_length_bp": nearest.marker.length_bp if nearest else None,
            "nearest_call_length_delta_bp": (nearest.marker.length_bp - length) if nearest else None,
            "attributed_calls": len(attributed),
            "distinct_alleles_at_length": [a["allele_label"] for a in alleles],
            "getitd_summed_vaf_percent": None,
            "getitd_summed_allelic_ratio": None,
            "vaf_difference_percentage_points": None,
            "log2_allelic_ratio_fold_change": None,
        }
        if attributed:
            vaf = min(100.0, sum(c.vaf_percent for c in attributed))
            ar = vaf_percent_to_ar(vaf)
            row["getitd_summed_vaf_percent"] = round(vaf, 6)
            row["getitd_summed_allelic_ratio"] = None if ar is None else round(ar, 6)
            if row["fragment_analysis_vaf_equivalent_percent"] is not None:
                row["vaf_difference_percentage_points"] = round(vaf - row["fragment_analysis_vaf_equivalent_percent"], 6)
            if ar and ratio > 0:
                row["log2_allelic_ratio_fold_change"] = round(math.log2(ar / ratio), 6)
        rows.append(row)
    return rows


@dataclass(frozen=True)
class TruthITD:
    """A sequence-resolved ITD with known representation (e.g. simulated)."""

    start: int
    length_bp: int
    sequence: str
    vaf_percent: float | None = None
    label: str = ""


LEVELS = ("allele", "length_and_position", "length_only")


def match_to_truth(
    reference: str,
    truth: Sequence[TruthITD],
    calls: Sequence[DetectedITD],
    position_tolerance_bp: int = 0,
) -> dict:
    """One-to-one matching of calls to a sequence-resolved truth set.

    Levels, strictest first:

    * ``allele``: identical mutant sequence (representation-independent).
    * ``length_and_position``: same length and equivalent-start windows within
      ``position_tolerance_bp``, but a different inserted sequence.
    * ``length_only``: same length elsewhere in the reference.

    Each truth ITD and call is used once; pairs are taken strictest level
    first, then smallest position distance, then highest call VAF. Counts are
    cumulative: ``true_positives["length_only"]`` includes the stricter levels.
    """
    t_geo = [describe_call(reference, t.start, t.length_bp, t.sequence) for t in truth]
    c_geo = [describe_call(reference, c.marker.position, c.marker.length_bp, c.marker.sequence) for c in calls]
    candidates = []
    for i, tg in enumerate(t_geo):
        for j, cg in enumerate(c_geo):
            distance = _window_distance(_start_window(tg), _start_window(cg))
            if same_allele(tg, cg):
                level = 0
            elif tg.length_bp == cg.length_bp and distance <= position_tolerance_bp:
                level = 1
            elif tg.length_bp == cg.length_bp:
                level = 2
            else:
                continue
            candidates.append((level, distance, -calls[j].vaf_percent, i, j))
    candidates.sort()
    used_t: dict[int, tuple[int, int, int]] = {}
    used_c: set[int] = set()
    for level, distance, _, i, j in candidates:
        if i in used_t or j in used_c:
            continue
        used_t[i] = (level, j, distance)
        used_c.add(j)

    truth_rows = []
    for i, t in enumerate(truth):
        row = {"label": t.label or t_geo[i].allele_label, "start": t.start, "length_bp": t.length_bp,
               "truth_vaf_percent": t.vaf_percent, "match_level": None, "call_start": None,
               "position_distance_bp": None, "call_vaf_percent": None, "vaf_error_percentage_points": None}
        if i in used_t:
            level, j, distance = used_t[i]
            row.update(match_level=LEVELS[level], call_start=calls[j].marker.position,
                       position_distance_bp=distance, call_vaf_percent=calls[j].vaf_percent)
            if t.vaf_percent is not None:
                row["vaf_error_percentage_points"] = round(calls[j].vaf_percent - t.vaf_percent, 6)
        truth_rows.append(row)
    tp = {name: sum(1 for i in used_t.values() if i[0] <= k) for k, name in enumerate(LEVELS)}
    return {
        "position_tolerance_bp": position_tolerance_bp,
        "truth": truth_rows,
        "unmatched_calls": [c_geo[j].allele_label for j in range(len(calls)) if j not in used_c],
        "true_positives": tp,
        "false_negatives": {name: len(truth) - n for name, n in tp.items()},
        "false_positives": {name: len(calls) - n for name, n in tp.items()},
    }
