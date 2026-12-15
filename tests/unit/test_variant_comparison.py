"""The csq-against-VEP comparison, on small synthetic inputs. No network, no pipeline run."""

import json
from pathlib import Path
from typing import Any

import pytest

import compare_consequences as cmp
import vep_snapshot as snap
from pipeline_io import PipelineError
from vep_snapshot import Response, Variant

HEADER = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"


def bcsq(*entries: str) -> str:
    return "BCSQ=" + ",".join(entries) if entries else "AC=1"


def entry(
    terms: str, transcript: str = "", gene: str = "GENE1", biotype: str = "protein_coding"
) -> str:
    """A BCSQ entry as csq prints it: with a transcript id, or with gene and biotype only."""
    if not transcript:
        return f"{terms}|{gene}||{biotype}"
    return f"{terms}|{gene}|{transcript}|{biotype}|+|10A>10G|100A>G"


def annotated(tmp_path: Path, records: dict[Variant, str], name: str = "annotated.vcf") -> Path:
    lines = [f"chr22\t{v.pos}\t.\t{v.ref}\t{v.alt}\t.\t.\t{info}\n" for v, info in records.items()]
    path = tmp_path / name
    path.write_bytes((HEADER + "".join(lines)).encode("utf-8"))
    return path


def vep_result(
    variant: Variant, transcripts: list[tuple[Any, ...]], **extra: Any
) -> dict[str, Any]:
    """`(transcript id, terms)` or `(transcript id, terms, biotype)` per transcript."""
    result: dict[str, Any] = {
        "input": variant.vep_line(),
        "transcript_consequences": [
            {
                "transcript_id": item[0],
                "consequence_terms": item[1],
                "gene_symbol": "GENE1",
                "biotype": item[2] if len(item) > 2 else "protein_coding",
            }
            for item in transcripts
        ],
    }
    result.update(extra)
    return result


def snapshot(
    tmp_path: Path, results: list[dict[str, Any]], *, reject: tuple[Variant, ...] = ()
) -> Path:
    """A real snapshot folder, written by the real script against a fake server."""
    by_input = {r["input"]: r for r in results}
    rejected = {v.vep_line() for v in reject}

    def transport(method: str, url: str, body: bytes | None) -> Response:
        if method == "GET":
            payload = {"releases": [116]} if url.endswith("data") else {"release": 116}
            return Response(200, {}, json.dumps(payload).encode())
        lines = json.loads(body or b"{}")["variants"]
        if rejected & set(lines):
            return Response(400, {}, b"{}")
        return Response(200, {}, json.dumps([by_input[line] for line in lines]).encode())

    variants = {cmp.parse_input(r["input"]) for r in results} | set(reject)
    snap.take_snapshot(
        sorted(variants),
        tmp_path / "snap",
        expected_release=116,
        set_description={},
        transport=transport,
        sleep=lambda _: None,
    )
    return tmp_path / "snap"


Counted = tuple[tuple[dict[str, Any], list[dict[str, str]]], list[Variant]]


def counts(
    tmp_path: Path,
    records: dict[Variant, str],
    results: list[dict[str, Any]],
    reject: tuple[Variant, ...] = (),
) -> Counted:
    csq = cmp.read_csq(annotated(tmp_path, records))
    vep, rejected = cmp.read_vep(snapshot(tmp_path, results, reject=reject))
    return cmp.compare(sorted(csq), csq, vep), rejected


A = Variant(100, "A", "G", "22")
B = Variant(200, "C", "T", "22")
C = Variant(300, "G", "A", "22")


def test_identical_terms_on_the_same_transcript_agree(tmp_path: Path) -> None:
    (summary, rows), _ = counts(
        tmp_path,
        {A: bcsq(entry("missense", "ENST1"))},
        [vep_result(A, [("ENST1", ["missense_variant"])])],
    )
    assert summary["agreement"]["transcript"]["agree"] == {"n": 1, "of": 1, "fraction": 1.0}
    assert [(r["kind"], r["category"]) for r in rows] == [("transcript", "agree")]


def test_intron_and_non_coding_are_compared_per_gene_and_biotype_not_per_transcript(
    tmp_path: Path,
) -> None:
    # csq prints `intron|GENE1||protein_coding` once; VEP says it for two transcripts.
    (summary, rows), _ = counts(
        tmp_path,
        {A: bcsq(entry("intron"))},
        [vep_result(A, [("ENST1", ["intron_variant"]), ("ENST2", ["intron_variant"])])],
    )
    block = summary["agreement"]["gene_biotype"]
    assert block["agree"] == {"n": 1, "of": 1, "fraction": 1.0}
    assert summary["agreement"]["transcript"]["features_reported_by_either"] == 0
    assert rows[0]["feature"] == "GENE1|protein_coding"
    assert summary["collapsed"]["vep_gene_biotype_features_with_several_entries"] == 1


def test_the_nmd_biotype_is_matched_as_csq_prints_it_and_nmd_transcript_is_set_aside(
    tmp_path: Path,
) -> None:
    nmd = "nonsense_mediated_decay"
    (summary, _), _ = counts(
        tmp_path,
        {
            A: bcsq(
                entry("3_prime_utr&NMD_transcript", "ENST1", biotype="NMD"),
                entry("intron", biotype="NMD"),
            ),
            B: bcsq(),
        },
        [
            vep_result(
                A,
                [("ENST1", ["3_prime_UTR_variant", "NMD_transcript_variant"], nmd)],
            ),
            vep_result(B, [("ENST9", ["intron_variant"], nmd)]),
        ],
    )
    agreement = summary["agreement"]
    assert agreement["transcript"]["agree"]["n"] == 1
    # The intron of the NMD transcript exists for VEP at B only, and for csq at A only.
    assert agreement["gene_biotype"]["only_vep"]["n"] == 1
    assert agreement["gene_biotype"]["only_csq"]["n"] == 1
    assert summary["transcript_property_terms_set_aside"] == {
        "csq:NMD_transcript": 1,
        "vep:NMD_transcript_variant": 1,
    }


def test_terms_csq_cannot_produce_are_a_coverage_gap_and_not_a_disagreement(tmp_path: Path) -> None:
    (summary, rows), _ = counts(
        tmp_path,
        {A: bcsq(entry("intron")), B: bcsq()},
        [
            vep_result(A, [("ENST1", ["intron_variant"]), ("ENST9", ["upstream_gene_variant"])]),
            vep_result(
                B, [], intergenic_consequences=[{"consequence_terms": ["intergenic_variant"]}]
            ),
        ],
    )
    everything = summary["agreement"]["all_features"]
    assert everything["agree"] == {"n": 1, "of": 1, "fraction": 1.0}
    assert everything["only_vep"]["n"] == 0  # ENST9 has only a gap term: not a feature
    assert summary["gap_terms_not_producible_by_csq"]["upstream_gene_variant"]["variants"] == 1
    assert summary["gap_terms_not_producible_by_csq"]["intergenic_variant"]["entries"] == 1
    coverage = summary["coverage"]
    assert coverage["neither_mapped"] == {"n": 1, "of": 2, "fraction": 0.5}
    assert coverage["neither_mapped_but_vep_names_a_gap_or_modifier_term"]["n"] == 1
    assert len(rows) == 1


def test_a_term_set_inside_the_other_is_reported_as_superset(tmp_path: Path) -> None:
    (summary, rows), _ = counts(
        tmp_path,
        {
            A: bcsq(entry("splice_region", "ENST1")),
            B: bcsq(entry("missense&splice_region", "ENST2")),
        },
        [
            vep_result(A, [("ENST1", ["splice_region_variant", "synonymous_variant"])]),
            vep_result(B, [("ENST2", ["missense_variant"])]),
        ],
    )
    block = summary["agreement"]["transcript"]
    assert block["vep_superset"]["n"] == 1 and block["csq_superset"]["n"] == 1
    assert block["agree"] == {"n": 0, "of": 2, "fraction": 0.0}
    assert {r["category"] for r in rows} == {"vep_superset", "csq_superset"}


def test_a_splice_region_next_to_an_intron_is_a_transcript_feature_only_vep_names(
    tmp_path: Path,
) -> None:
    (summary, _), _ = counts(
        tmp_path,
        {A: bcsq(entry("intron"))},
        [vep_result(A, [("ENST1", ["intron_variant", "splice_region_variant"])])],
    )
    assert summary["agreement"]["gene_biotype"]["agree"]["n"] == 1
    assert summary["agreement"]["transcript"]["only_vep"]["n"] == 1


def test_overlapping_but_different_sets_are_reported_as_different(tmp_path: Path) -> None:
    (summary, _), _ = counts(
        tmp_path,
        {A: bcsq(entry("synonymous&splice_region", "ENST1"))},
        [vep_result(A, [("ENST1", ["missense_variant", "splice_region_variant"])])],
    )
    assert summary["agreement"]["transcript"]["different"]["n"] == 1


def test_a_transcript_only_one_tool_names_is_a_presence_difference(tmp_path: Path) -> None:
    (summary, rows), _ = counts(
        tmp_path,
        {A: bcsq(entry("missense", "ENST1"), entry("missense", "ENST2"))},
        [vep_result(A, [("ENST1", ["missense_variant"]), ("ENST3", ["missense_variant"])])],
    )
    block = summary["agreement"]["transcript"]
    assert block["reported_by_both"] == {"n": 1, "of": 3, "fraction": 0.3333}
    assert block["only_vep"]["n"] == 1 and block["only_csq"]["n"] == 1
    assert block["agree"]["of"] == 1
    assert sorted(r["category"] for r in rows) == ["agree", "only_csq", "only_vep"]


def test_several_entries_and_terms_for_one_feature_become_one_set_and_are_counted(
    tmp_path: Path,
) -> None:
    (summary, _), _ = counts(
        tmp_path,
        {A: bcsq(entry("non_coding"), entry("non_coding"))},
        [
            vep_result(
                A,
                [
                    ("ENST1", ["non_coding_transcript_exon_variant", "mature_miRNA_variant"]),
                    ("ENST2", ["non_coding_transcript_exon_variant"]),
                ],
            )
        ],
    )
    assert summary["agreement"]["gene_biotype"]["agree"] == {"n": 1, "of": 1, "fraction": 1.0}
    assert summary["collapsed"]["csq_gene_biotype_features_with_several_entries_or_terms"] == 1
    assert summary["collapsed"]["vep_gene_biotype_features_with_several_entries"] == 1


def test_transcript_ids_are_compared_without_their_version(tmp_path: Path) -> None:
    (summary, _), _ = counts(
        tmp_path,
        {A: bcsq(entry("missense", "ENST00000001"))},
        [vep_result(A, [("ENST00000001.4", ["missense_variant"])])],
    )
    assert summary["agreement"]["transcript"]["reported_by_both"]["n"] == 1


def test_an_unknown_term_is_reported_and_does_not_cause_a_disagreement(tmp_path: Path) -> None:
    (summary, _), _ = counts(
        tmp_path,
        {A: bcsq(entry("missense&a_csq_term_of_the_future", "ENST1"))},
        [vep_result(A, [("ENST1", ["missense_variant", "a_vep_term_of_the_future"])])],
    )
    assert summary["unknown_terms"] == {
        "csq:a_csq_term_of_the_future": 1,
        "vep:a_vep_term_of_the_future": 1,
    }
    assert summary["agreement"]["transcript"]["agree"]["n"] == 1


def test_pointers_and_downstream_markers_of_csq_are_handled(tmp_path: Path) -> None:
    # "*" marks a consequence that is not on the haplotype shown; "@" points to another record.
    csq = cmp.read_csq(
        annotated(tmp_path, {A: "BCSQ=@123,*missense|G|ENST1|protein_coding|+|1A>1G|x"})
    )
    assert csq[A].features == {("transcript", "ENST1"): {"missense"}}


def test_variant_level_compares_the_union_over_all_features(tmp_path: Path) -> None:
    (summary, _), _ = counts(
        tmp_path,
        {A: bcsq(entry("intron"), entry("missense", "ENST2")), B: bcsq(entry("intron"))},
        [
            vep_result(A, [("ENST1", ["intron_variant"]), ("ENST2", ["missense_variant"])]),
            vep_result(B, [("ENST1", ["intron_variant"]), ("ENST2", ["missense_variant"])]),
        ],
    )
    level = summary["variant_level"]
    assert level["agree"]["n"] == 1 and level["disagree"]["n"] == 1 and level["agree"]["of"] == 2


def test_a_variant_vep_rejected_has_no_answer_and_is_not_in_the_split(tmp_path: Path) -> None:
    both = {A: bcsq(entry("intron")), B: bcsq(entry("intron"))}
    answers = [vep_result(v, [("ENST1", ["intron_variant"])]) for v in both]
    (summary, _), rejected = counts(tmp_path, both, answers, reject=(B,))
    assert rejected == [B]
    assert summary["variants"] == 2 and summary["vep_answered"] == 1
    assert summary["vep_no_answer"] == 1
    assert summary["coverage"]["denominator_of_the_four_way_split"] == 1
    assert summary["coverage"]["both_mapped"] == {"n": 1, "of": 1, "fraction": 1.0}


def test_a_fraction_with_nothing_to_divide_is_not_a_number(tmp_path: Path) -> None:
    result = vep_result(
        A, [], intergenic_consequences=[{"consequence_terms": ["intergenic_variant"]}]
    )
    (summary, _), _ = counts(tmp_path, {A: bcsq()}, [result])
    assert summary["agreement"]["all_features"]["agree"] == {"n": 0, "of": 0, "fraction": None}


def test_the_results_are_written_deterministically_with_their_inputs_recorded(
    tmp_path: Path,
) -> None:
    records = {A: bcsq(entry("intron")), B: bcsq(entry("missense", "ENST2")), C: bcsq()}
    results = [
        vep_result(A, [("ENST1", ["intron_variant"])]),
        vep_result(B, [("ENST2", ["synonymous_variant"])]),
        vep_result(C, [("ENST5", ["downstream_gene_variant"])]),
    ]
    path = annotated(tmp_path, records)
    folder = snapshot(tmp_path, results)
    fixture = tmp_path / "fixture.vcf"
    fixture.write_bytes(
        (
            HEADER + "chr22\t100\t.\tA\tG\t.\t.\tAC=1\nchr22\t200\t.\tC\t<DEL>\t.\t.\tSVTYPE=DEL\n"
        ).encode("utf-8")
    )
    kwargs: dict[str, Any] = {"fixture_vcf": fixture, "fixture_annotated": path}
    first = cmp.run_comparison(path, folder, tmp_path / "out1", **kwargs)
    cmp.run_comparison(path, folder, tmp_path / "out2", **kwargs)
    for name in ("summary.json", "tables.md", "pairs.csv.gz", "disagreements.csv"):
        assert (tmp_path / "out1" / name).read_bytes() == (tmp_path / "out2" / name).read_bytes()
    assert first["inputs"]["ensembl_release_before"] == 116
    assert len(first["inputs"]["annotated_vcf_content_sha256"]) == 64
    assert first["fixture_window"]["variants"] == 1  # the structural record is not in the set
    assert first["fixture_run_consistency"] == {
        "keys": 1,
        "present_in_both_runs": 1,
        "identical_consequences": 1,
    }
    text = (tmp_path / "out1" / "tables.md").read_text(encoding="utf-8")
    assert "Research and educational" in text and "not evidence that either is right" in text
    assert "athogen" not in text


def test_a_snapshot_variant_the_annotated_file_lacks_is_an_error(tmp_path: Path) -> None:
    path = annotated(tmp_path, {A: bcsq(entry("intron"))})
    answers = [vep_result(v, [("ENST1", ["intron_variant"])]) for v in (A, B)]
    folder = snapshot(tmp_path, answers)
    with pytest.raises(PipelineError, match="does not have"):
        cmp.run_comparison(path, folder, tmp_path / "out")


def test_the_command_line_stops_with_one_error_line_on_a_missing_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cmp.main(
        [
            "--annotated",
            str(tmp_path / "no.vcf.gz"),
            "--snapshot",
            str(tmp_path),
            "--out",
            str(tmp_path / "o"),
        ]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert captured.err.startswith("error:") and "Traceback" not in captured.err


def test_the_breakdown_names_the_vep_terms_and_the_biotype_behind_a_disagreement(
    tmp_path: Path,
) -> None:
    (summary, rows), _ = counts(
        tmp_path,
        {A: bcsq()},
        [vep_result(A, [("ENST1", ["intron_variant", "splice_polypyrimidine_tract_variant"])])],
    )
    row = next(r for r in rows if r["kind"] == "transcript")
    assert row["category"] == "only_vep"
    assert row["vep_terms_raw"] == "splice_polypyrimidine_tract_variant"
    group = summary["breakdown"]["transcript/only_vep"]
    assert group["vep_terms_raw"] == {"splice_polypyrimidine_tract_variant": 1}
    assert group["biotype"] == {"protein_coding": 1}
    assert group["gene"] == {"GENE1": 1}
