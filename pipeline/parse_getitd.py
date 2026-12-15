from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ITD:
    position: int
    length_bp: int
    sequence: str


class GetITDParseError(RuntimeError):
    """Raised when a completed caller output cannot be interpreted safely."""


@dataclass(frozen=True)
class DetectedITD:
    marker: ITD
    sample: str
    vaf_percent: float
    total_supporting_reads: int
    unique_supporting_reads: int
    # Optional getITD columns (absent from minimal fixtures): None when not reported.
    trailing: bool | None = None
    start_chr13_bp: int | None = None
    end_chr13_bp: int | None = None
    insertion_site_chr13_bp: int | None = None

    @property
    def end_position(self) -> int:
        return self.marker.position + self.marker.length_bp - 1


def _optional_int(value: str | None) -> int | None:
    if value is None or value in ("", "."):
        return None
    return int(value)


def _optional_bool(value: str | None) -> bool | None:
    if value is None or value == "":
        return None
    if value in ("True", "False"):
        return value == "True"
    raise ValueError(f"not a boolean: {value!r}")


def is_reference_boundary_artifact(call: DetectedITD) -> bool:
    """True for a trailing call whose duplicated segment starts at reference base 1.

    Capture reads extend past the 5' edge of the reference window. getITD treats
    the overhang as a trailing insert at base 1 and sizes it by a downstream
    look-alike, which produced a 42 bp call in every sample of the first 15-sample
    run. A call that both touches the window edge and is trailing cannot be told
    apart from that overhang, so it is excluded and reported separately. Length is
    deliberately not part of the rule.
    """
    return call.trailing is True and call.marker.position == 1


def parse_high_confidence_itds(path: str | Path) -> list[DetectedITD]:
    """Parse getITD's final high-confidence TSV without relaxing exact fields."""
    source = Path(path)
    if not source.is_file():
        # getITD does not create an ITD TSV when it finds no ITDs. The caller
        # runner must establish successful completion before invoking this.
        return []

    try:
        with source.open("r", encoding="utf-8", newline="") as handle:
            rows = csv.DictReader(handle, delimiter="\t")
            required = {
                "sample",
                "start",
                "length",
                "seq",
                "vaf",
                "counts",
                "counts_unique_total",
            }
            if rows.fieldnames is None or not required.issubset(rows.fieldnames):
                missing = sorted(required.difference(rows.fieldnames or []))
                raise GetITDParseError(f"Missing getITD columns: {missing}")

            parsed: list[DetectedITD] = []
            for line_number, row in enumerate(rows, start=2):
                try:
                    parsed.append(
                        DetectedITD(
                            marker=ITD(
                                position=int(row["start"]),
                                length_bp=int(row["length"]),
                                sequence=row["seq"],
                            ),
                            sample=row["sample"],
                            vaf_percent=float(row["vaf"]),
                            total_supporting_reads=int(row["counts"]),
                            unique_supporting_reads=int(row["counts_unique_total"]),
                            trailing=_optional_bool(row.get("trailing")),
                            start_chr13_bp=_optional_int(row.get("start_chr13_bp")),
                            end_chr13_bp=_optional_int(row.get("end_chr13_bp")),
                            insertion_site_chr13_bp=_optional_int(row.get("insertion_site_chr13_bp")),
                        )
                    )
                except (TypeError, ValueError) as exc:
                    raise GetITDParseError(
                        f"Invalid value in {source.name} at line {line_number}"
                    ) from exc
            return parsed
    except UnicodeDecodeError as exc:
        raise GetITDParseError(f"Output is not valid UTF-8: {source}") from exc

