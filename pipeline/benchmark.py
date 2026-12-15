from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from itertools import zip_longest
from pathlib import Path

import Bio
import numpy
import pandas
from pipeline.parse_getitd import DetectedITD, is_reference_boundary_artifact, parse_high_confidence_itds


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_TABLE = ROOT / "data" / "public_benchmark" / "samples.tsv"
REFERENCE = ROOT / "data" / "public_benchmark" / "flt3_exon14-15_GRCh38.fa"
CALLER = ROOT / "vendor" / "getitd" / "getitd.py"
RUN_RE = re.compile(r"SRR\d+\Z")
ENA_API = "https://www.ebi.ac.uk/ena/portal/api/filereport"
ENA_ATTEMPTS = 6
DOWNLOAD_ATTEMPTS = 20
MD5_ATTEMPTS = 3


def load_samples() -> dict[str, dict[str, str]]:
    with SAMPLE_TABLE.open(encoding="utf-8", newline="") as handle:
        return {row["run_accession"]: row for row in csv.DictReader(handle, delimiter="\t")}


def md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def ena_fastqs(accession: str) -> list[dict[str, str]]:
    query = urllib.parse.urlencode(
        {
            "accession": accession,
            "result": "read_run",
            "fields": "run_accession,fastq_ftp,fastq_md5,fastq_bytes,library_layout",
            "format": "tsv",
            "download": "false",
        }
    )
    request = urllib.request.Request(f"{ENA_API}?{query}", headers={"User-Agent": "ITDCarry/0.2"})
    for attempt in range(1, ENA_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                rows = list(csv.DictReader(response.read().decode("utf-8").splitlines(), delimiter="\t"))
            break
        except (OSError, urllib.error.URLError) as exc:  # TimeoutError and HTTP errors are OSErrors
            if attempt == ENA_ATTEMPTS:
                raise RuntimeError(f"ENA lookup for {accession} failed after {ENA_ATTEMPTS} attempts: {exc}") from exc
            wait = 15 * 2 ** (attempt - 1)
            print(f"ENA lookup attempt {attempt} failed ({exc}); retrying in {wait}s", file=sys.stderr, flush=True)
            time.sleep(wait)
    if len(rows) != 1 or rows[0].get("library_layout") != "PAIRED":
        raise RuntimeError(f"ENA did not return one paired-end run for {accession}")

    row = rows[0]
    paths = row["fastq_ftp"].split(";")
    checksums = row["fastq_md5"].split(";")
    if len(paths) != 2 or len(checksums) != 2:
        raise RuntimeError(f"Expected paired FASTQs and checksums for {accession}")
    files = []
    for index, (remote_path, checksum) in enumerate(zip(paths, checksums), start=1):
        parsed = urllib.parse.urlsplit("https://" + remote_path)
        if parsed.hostname != "ftp.sra.ebi.ac.uk" or not parsed.path.endswith(f"_{index}.fastq.gz"):
            raise RuntimeError(f"Unexpected ENA FASTQ URL for {accession}")
        files.append({"url": parsed.geturl(), "md5": checksum.lower(), "mate": str(index)})
    return files


def download_fastqs(accession: str, data_dir: Path) -> tuple[list[Path], list[dict[str, str]]]:
    remote_files = ena_fastqs(accession)
    data_dir.mkdir(parents=True, exist_ok=True)
    local_files = []
    for info in remote_files:
        target = data_dir / f"{accession}_{info['mate']}.fastq.gz"
        if not target.is_file() or md5(target) != info["md5"]:
            partial = target.with_suffix(target.suffix + ".part")
            curl = shutil.which("curl")
            if not curl:
                raise RuntimeError("curl is required to download large ENA FASTQ files")
            command = [curl, "--fail", "--location", "--continue-at", "-", "--retry", "5",
                       "--retry-all-errors", "--connect-timeout", "30", "--speed-limit", "1000",
                       "--speed-time", "120", "--progress-bar", "--output", str(partial), info["url"]]
            # ENA drops long transfers; keep resuming the same .part file instead of failing the sample.
            # A resumed file can still be corrupt, so a checksum mismatch discards it and starts over.
            for fresh in range(1, MD5_ATTEMPTS + 1):
                for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
                    if subprocess.run(command, check=False).returncode == 0:
                        break
                    if attempt == DOWNLOAD_ATTEMPTS:
                        raise RuntimeError(f"Download of {target.name} failed after {DOWNLOAD_ATTEMPTS} attempts")
                    wait = min(15 * attempt, 120)
                    print(f"Download attempt {attempt} for {target.name} failed; resuming in {wait}s", file=sys.stderr, flush=True)
                    time.sleep(wait)
                if md5(partial) == info["md5"]:
                    break
                partial.unlink(missing_ok=True)
                if fresh == MD5_ATTEMPTS:
                    raise RuntimeError(f"MD5 verification failed for {target.name} after {MD5_ATTEMPTS} fresh downloads")
                print(f"MD5 mismatch for {target.name}; discarding and downloading again", file=sys.stderr, flush=True)
            partial.replace(target)
        local_files.append(target)
    return local_files, remote_files


def fastq_records(handle):
    while header := handle.readline():
        record = (header, handle.readline(), handle.readline(), handle.readline())
        if not record[1] or not record[2] or not record[3]:
            raise RuntimeError("Truncated FASTQ record")
        if not header.startswith(b"@") or not record[2].startswith(b"+"):
            raise RuntimeError("Invalid FASTQ record")
        if len(record[1].rstrip()) != len(record[3].rstrip()):
            raise RuntimeError("FASTQ sequence and quality lengths differ")
        yield record


def canonical_read_id(header: bytes) -> bytes:
    value = header[1:].split(maxsplit=1)[0]
    for suffix in (b"/1", b"/2", b".1", b".2", b"_1", b"_2"):
        if value.endswith(suffix):
            return value[: -len(suffix)]
    return value


def prefilter_pairs(
    r1: Path, r2: Path, output_dir: Path, source_md5: list[str], k: int = 15
) -> dict[str, int]:
    output_dir.mkdir(parents=True, exist_ok=True)
    out1, out2 = output_dir / "R1.fastq.gz", output_dir / "R2.fastq.gz"
    cache_path = output_dir / "prefilter.json"
    if cache_path.is_file() and out1.is_file() and out2.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if (
                cached["input_md5"] == source_md5
                and cached["reference_sha256"] == sha256(REFERENCE)
                and cached["kmer_size"] == k
                and cached["reference_seed_spacing"] == 15
                and cached["R1_sha256"] == sha256(out1)
                and cached["R2_sha256"] == sha256(out2)
            ):
                return {key: cached[key] for key in ("read_pairs_total", "read_pairs_retained", "kmer_size", "reference_seed_spacing")}
        except (KeyError, OSError, ValueError):
            pass

    reference = "".join(line.strip() for line in REFERENCE.read_text(encoding="ascii").splitlines() if not line.startswith(">"))
    if not reference or len(reference) < k:
        raise ValueError("Benchmark reference is missing or shorter than the k-mer size")
    starts = set(range(0, len(reference) - k + 1, 15))
    starts.add(len(reference) - k)
    kmers = {reference[i : i + k] for i in starts}
    complement = str.maketrans("ACGTNacgtn", "TGCANtgcan")
    kmers |= {word.translate(complement)[::-1] for word in tuple(kmers)}
    matcher = re.compile(b"|".join(re.escape(word.encode("ascii")) for word in sorted(kmers)))

    def matches(sequence: bytes) -> bool:
        return matcher.search(sequence.strip().upper()) is not None

    # shortcut: requires an exact spaced 15-mer, review if sensitivity benchmarking shows lost support reads.
    total = kept = 0
    sentinel = object()
    with gzip.open(r1, "rb") as one, gzip.open(r2, "rb") as two:
        records1, records2 = fastq_records(one), fastq_records(two)
        with gzip.open(out1, "wb") as save1, gzip.open(out2, "wb") as save2:
            for read1, read2 in zip_longest(records1, records2, fillvalue=sentinel):
                if read1 is sentinel or read2 is sentinel:
                    raise RuntimeError("Paired FASTQ files contain different record counts")
                if canonical_read_id(read1[0]) != canonical_read_id(read2[0]):
                    raise RuntimeError(f"FASTQ mates are out of order near {read1[0].decode('ascii', 'replace').strip()}")
                total += 1
                if total % 500_000 == 0:
                    print(f"{total:,} read pairs scanned; {kept:,} retained", file=sys.stderr, flush=True)
                if matches(read1[1]) or matches(read2[1]):
                    save1.writelines(read1)
                    save2.writelines(read2)
                    kept += 1
    if not kept:
        raise RuntimeError("No read pairs matched the FLT3 reference k-mers")
    counts = {"read_pairs_total": total, "read_pairs_retained": kept, "kmer_size": k, "reference_seed_spacing": 15}
    cache_path.write_text(json.dumps({**counts, "input_md5": source_md5, "reference_sha256": sha256(REFERENCE), "R1_sha256": sha256(out1), "R2_sha256": sha256(out2)}, indent=2) + "\n", encoding="utf-8")
    return counts


def call_record(call: DetectedITD) -> dict:
    return {
        "length_bp": call.marker.length_bp,
        "start_amplicon_bp": call.marker.position,
        "end_amplicon_bp": call.end_position,
        "sequence": call.marker.sequence,
        "trailing": call.trailing,
        "start_chr13_bp": call.start_chr13_bp,
        "end_chr13_bp": call.end_chr13_bp,
        "insertion_site_chr13_bp": call.insertion_site_chr13_bp,
        "vaf_percent": call.vaf_percent,
        "total_supporting_reads": call.total_supporting_reads,
        "unique_supporting_reads": call.unique_supporting_reads,
    }


def write_annotation(path: Path, caller_reference: Path) -> None:
    lines = REFERENCE.read_text(encoding="ascii").splitlines()
    header, sequence = lines[0], "".join(lines[1:])
    match = re.search(r":(\d+)-(\d+):(-1|1)\Z", header.lstrip(">"))
    if not match or len(sequence) != int(match[2]) - int(match[1]) + 1:
        raise RuntimeError("Unexpected coordinate header in the bundled benchmark reference")
    caller_reference.write_text(sequence + "\n", encoding="ascii")
    start, end, strand = int(match[1]), int(match[2]), int(match[3])
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(["amplicon_bp", "region", "chr13_bp", "transcript_bp", "protein_as"])
        padding = 1000
        for position in range(1 - padding, len(sequence) + padding + 1):
            if 1 <= position <= len(sequence):
                genomic = end - position + 1 if strand == -1 else start + position - 1
                region = "FLT3 exon 14-15"
            else:
                genomic = region = "."
            writer.writerow([position, region, genomic, ".", "."])


def run_sample(accession: str, sample: dict[str, str], data_dir: Path, results_dir: Path, threads: int) -> Path:
    raw_fastqs, source_info = download_fastqs(accession, data_dir)
    sample_dir = results_dir / accession
    filtered_dir = sample_dir / "filtered"
    prefilter = prefilter_pairs(raw_fastqs[0], raw_fastqs[1], filtered_dir, [item["md5"] for item in source_info])
    annotation = sample_dir / "annotation.tsv"
    caller_reference = sample_dir / "reference.txt"
    write_annotation(annotation, caller_reference)
    expected_lengths = [int(value) for value in sample["expected_itd_lengths_bp"].split(";") if value and value != "NA"]
    expected_ratios = [value for value in sample["fragment_analysis_ratios"].split(";") if value and value != "NA"]
    if len(expected_lengths) != len(expected_ratios):
        raise RuntimeError(f"Published reference-call rows are inconsistent for {accession}")
    expected = [
        {"length_bp": length, "fragment_analysis_ratio": ratio}
        for length, ratio in zip(expected_lengths, expected_ratios)
    ]
    expected_set = set(expected_lengths)
    profiles = {}
    for threshold in (2, 5):
        caller_dir = sample_dir / "caller" / f"min-unique-{threshold}"
        caller_dir.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable, str(CALLER),
            "-reference", str(caller_reference), "-anno", str(annotation),
            "-require_indel_free_primers", "False", "-min_read_copies", "1",
            "-nkern", str(threads),
            "-filter_ins_unique_reads", str(threshold), "-filter_ins_vaf", "0.006",
            accession, str(filtered_dir / "R1.fastq.gz"), str(filtered_dir / "R2.fastq.gz"),
        ]
        process = subprocess.run(command, cwd=caller_dir, capture_output=True, text=True, check=False)
        (sample_dir / f"getitd-{threshold}.stdout.log").write_text(process.stdout, encoding="utf-8")
        (sample_dir / f"getitd-{threshold}.stderr.log").write_text(process.stderr, encoding="utf-8")
        if process.returncode:
            raise RuntimeError(f"getITD failed for {accession} at threshold {threshold}; see {sample_dir}")
        caller_outputs = list((caller_dir / f"{accession}_getitd").glob("itds_*_hc.tsv"))
        if len(caller_outputs) > 1:
            raise RuntimeError(f"Expected at most one high-confidence result file for {accession}")
        all_calls = parse_high_confidence_itds(caller_outputs[0]) if caller_outputs else []
        excluded = [call for call in all_calls if is_reference_boundary_artifact(call)]
        calls = [call for call in all_calls if not is_reference_boundary_artifact(call)]
        observed_lengths = {call.marker.length_bp for call in calls}
        profiles[str(threshold)] = {
            "minimum_unique_supporting_reads": threshold,
            "calls": [call_record(call) for call in calls],
            "excluded_reference_boundary_calls": [call_record(call) for call in excluded],
            "reference_lengths_recovered_bp": sorted(expected_set & observed_lengths),
            "reference_lengths_not_recovered_bp": sorted(expected_set - observed_lengths),
            "additional_getitd_lengths_bp": sorted(observed_lengths - expected_set),
        }
    report = {
        "completed_at_utc": datetime.now(UTC).isoformat(),
        "run_accession": accession,
        "reference_status": sample["fragment_analysis_status"],
        "reference_method": "fragment analysis; length and ratio only",
        "reference_calls": expected,
        "getitd_profiles": {
            "default_unique_support_threshold": profiles["2"],
            "stricter_unique_support_threshold": profiles["5"],
        },
        "expected_lengths_lost_at_stricter_threshold_bp": sorted(
            set(profiles["2"]["reference_lengths_recovered_bp"])
            - set(profiles["5"]["reference_lengths_recovered_bp"])
        ),
        "call_exclusion_rule": "Calls that getITD marks trailing and that start at reference base 1 (the 5' edge "
        "of the reference window) are excluded as reference-boundary artifacts and listed under "
        "excluded_reference_boundary_calls. No call is excluded by length.",
        "prefilter": prefilter,
        "prefilter_sensitivity_note": "Pairs without an exact spaced 15-mer are excluded; the filter has not yet been independently sensitivity-benchmarked.",
        "caller": "getITD 1.5.17",
        "caller_commit": "d5b80410bdf8dfe00474cd8b51fdf27c5ba0911b",
        "reference_sha256": sha256(REFERENCE),
        "runtime": {
            "python": sys.version.split()[0],
            "biopython": Bio.__version__,
            "numpy": numpy.__version__,
            "pandas": pandas.__version__,
        },
        "caller_settings": {
            "require_indel_free_primers": False,
            "min_read_copies": 1,
            "infer_sense_from_alignment": False,
            "filter_ins_vaf": 0.006,
            "threads": threads,
        },
        "fastq_md5": [item["md5"] for item in source_info],
        "report_schema": 2,
        "interpretation_limit": "Unmatched calls are not classified as false positives; fragment analysis does not report exact ITD sequence.",
    }
    report_path = sample_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run getITD against the published FLT3-ITD capture cohort")
    parser.add_argument("--accession", action="append", nargs="+", help="One or more SRR run accessions; repeatable")
    parser.add_argument("--list", choices=("positive", "negative", "all"), help="List cohort accessions without downloading data")
    parser.add_argument("--download-only", action="store_true", help="Download and checksum FASTQs without calling getITD")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    samples = load_samples()
    if args.list:
        print(json.dumps([row for row in samples.values() if args.list == "all" or row["fragment_analysis_status"] == args.list], indent=2))
        return
    if not args.accession:
        parser.error("provide --accession or --list")
    if args.threads < 1:
        parser.error("--threads must be at least 1")
    accessions = [accession for group in args.accession for accession in group]
    if len(set(accessions)) != len(accessions):
        parser.error("duplicate accession supplied")

    data_dir = ROOT / "data" / "raw"
    results_dir = ROOT / "results" / "real_benchmark"
    for accession in accessions:
        if not RUN_RE.fullmatch(accession) or accession not in samples:
            parser.error(f"{accession!r} is not in the published benchmark manifest")
        if args.download_only:
            files, remote = download_fastqs(accession, data_dir)
            print(json.dumps({"run_accession": accession, "fastqs": [str(path) for path in files], "md5": [item["md5"] for item in remote]}))
        else:
            report = run_sample(accession, samples[accession], data_dir, results_dir, args.threads)
            print(report.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
