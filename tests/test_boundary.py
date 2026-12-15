from pipeline.parse_getitd import DetectedITD, ITD, is_reference_boundary_artifact, parse_high_confidence_itds

HEADER = "sample\tlength\tstart\tvaf\tcounts\ttrailing\tseq\tstart_chr13_bp\tend_chr13_bp\tinsertion_site_chr13_bp\tcounts_unique_total\n"


def call(position, length, trailing):
    return DetectedITD(ITD(position, length, "A" * length), "s", 1.0, 10, 5, trailing=trailing)


def test_boundary_rule_uses_position_and_trailing_not_length():
    assert is_reference_boundary_artifact(call(1, 42, True))
    assert is_reference_boundary_artifact(call(1, 21, True))
    assert not is_reference_boundary_artifact(call(1, 42, False))
    assert not is_reference_boundary_artifact(call(2, 42, True))
    assert not is_reference_boundary_artifact(call(287, 21, True))
    assert not is_reference_boundary_artifact(call(1, 42, None))


def test_parser_reads_trailing_and_chr13_coordinates(tmp_path):
    tsv = tmp_path / "hc.tsv"
    tsv.write_text(HEADER
                   + "S\t42\t1\t24.6\t40\tTrue\tATCGCT\t28034429\t28034388\t.\t12\n"
                   + "S\t21\t295\t19.5\t443\tFalse\tGAGAATATGAATATGATCTCA\t28034135\t28034115\t28034114\t63\n",
                   encoding="utf-8")
    edge, real = parse_high_confidence_itds(tsv)
    assert edge.trailing is True and edge.start_chr13_bp == 28034429 and edge.insertion_site_chr13_bp is None
    assert edge.end_position == 42
    assert real.trailing is False and real.insertion_site_chr13_bp == 28034114
    assert [is_reference_boundary_artifact(c) for c in (edge, real)] == [True, False]
