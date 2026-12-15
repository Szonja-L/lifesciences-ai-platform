"""Task 5.6: variant burden by superpopulation (ADR 0026).

The committed-result tests read only files in evaluation/variant_burden/v1/, so they run
anywhere, with no download, pipeline or database.
"""

import json
import math
from pathlib import Path

import pytest

from lifesciences_platform.analysis.variant_burden import __main__ as cli
from lifesciences_platform.analysis.variant_burden.analysis import Point as P
from lifesciences_platform.analysis.variant_burden.analysis import (
    analyse,
    holdout_metrics,
    quantile,
)
from lifesciences_platform.analysis.variant_burden.counts import (
    COUNTS_HEADER,
    PROTEIN_ALTERING_TERMS,
    CountRow,
    PscCounts,
    SampleCounts,
    build_rows,
    consequence_terms,
    count_genotypes,
    has_alt,
    parse_psc,
    read_counts,
    sha256_file,
)
from lifesciences_platform.analysis.variant_burden.samples import (
    SUPERPOPULATIONS,
    TEST,
    TRAIN,
    AnalysisInputError,
    Sample,
    check_no_overlap,
    make_split,
    parse_sample_table,
    read_split,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/variants"
FIXTURE_VCF = FIXTURES / "chr22_30300000_30399999.7samples.vcf"
FIXTURE_TABLE = FIXTURES / "7samples_ped_population.txt"

# From `bcftools query -f "[%SAMPLE\t%GT\n]"` on the fixture with structural variants
# removed (bcftools 1.25, WSL2, 2026-12-15): an independent count of the same definition.
# Equal to PSC nNonRefHom + nHets + nIndels from `bcftools stats --samples -`.
FIXTURE_NONREF = {
    "HG00403": 86,
    "HG00551": 77,
    "HG01583": 105,
    "HG01879": 207,
    "NA12878": 198,
    "NA12891": 193,
    "NA12892": 167,
}
FIXTURE_PSC = (
    "# PSC\t[2]id\t[3]sample\t[4]nRefHom\t[5]nNonRefHom\t[6]nHets\t[7]nTransitions\n"
    "PSC\t0\tNA12878\t83\t28\t131\t111\t48\t39\t0.0\t0\t0\t0\t0\n"
    "PSC\t0\tHG00403\t196\t61\t8\t46\t23\t17\t0.0\t12\t0\t0\t0\n"
)


def sample(sample_id: str, family: str, group: str = "EUR", pop: str = "CEU") -> Sample:
    return Sample(sample_id=sample_id, family_id=family, population=pop, superpopulation=group)


def synthetic_rows() -> list[CountRow]:
    """Five families of two per superpopulation; values differ by group and by member."""
    rows = []
    for offset, group in enumerate(SUPERPOPULATIONS):
        for family in range(5):
            for member in range(2):
                s = sample(f"{group}{family}{member}", f"{group}F{family}", group, f"P{group}")
                value = 100 * (offset + 1) + 10 * family + member
                rows.append(CountRow(s, PscCounts(value, 0, 0), SampleCounts(value, value, value)))
    return rows


def synthetic_split(rows: list[CountRow]) -> dict[str, str]:
    return {r.sample.sample_id: TEST if r.sample.family_id.endswith("F0") else TRAIN for r in rows}


# ------------------------------------------------------------------ committed results


def test_committed_split_has_no_overlap_and_is_reproducible() -> None:
    """Train and test share no sample and no family, and the split is the seeded one."""
    rows = read_counts(cli.COUNTS)
    samples = [r.sample for r in rows]
    committed = read_split(cli.SPLIT)
    sides = {sample_id: side for sample_id, (_, _, side) in committed.items()}

    train = {s for s, side in sides.items() if side == TRAIN}
    test = {s for s, side in sides.items() if side == TEST}
    assert train and test and not train & test
    assert train | test == {s.sample_id for s in samples}
    family = {s.sample_id: s.family_id for s in samples}
    assert not {family[s] for s in train} & {family[s] for s in test}
    check_no_overlap(samples, sides)
    assert make_split(samples) == sides


def test_rerun_matches_committed_results() -> None:
    """The analysis rebuilt from the committed inputs equals the committed outputs."""
    results, tables = cli.build_outputs()
    assert results == cli.RESULTS_JSON.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert tables == cli.TABLES.read_text(encoding="utf-8").replace("\r\n", "\n")
    inputs = json.loads(cli.INPUTS.read_text(encoding="utf-8"))
    assert inputs["split_sha256"] == sha256_file(cli.SPLIT)
    assert inputs["per_sample_counts_sha256"] == sha256_file(cli.COUNTS)


def test_committed_inputs_record_matches_files() -> None:
    inputs = json.loads(cli.INPUTS.read_text(encoding="utf-8"))
    assert inputs["pipeline_config_version"] == "3.0.0"
    assert inputs["sample_table_sha256"] == (
        "4e164b717433fc9bfc16e29b20e5b4659b4216185b3275322d421fe3d323c132"
    )
    assert inputs["annotation"]["ensembl_release"] == 116
    assert inputs["annotation"]["mode"].startswith("local")
    assert inputs["protein_altering_terms"] == sorted(PROTEIN_ALTERING_TERMS)
    rows = read_counts(cli.COUNTS)
    assert len(rows) == 3202
    assert {r.sample.superpopulation for r in rows} == set(SUPERPOPULATIONS)


# ------------------------------------------------------------------ split


def test_split_holds_out_whole_families_per_superpopulation() -> None:
    rows = synthetic_rows()
    samples = [r.sample for r in rows]
    split = make_split(samples, seed=1, test_fraction=0.2)
    check_no_overlap(samples, split)
    for group in SUPERPOPULATIONS:
        test_families = {
            s.family_id
            for s in samples
            if s.superpopulation == group and split[s.sample_id] == TEST
        }
        assert len(test_families) == 1  # round(0.2 * 5)
    assert make_split(samples, seed=1) == split


def test_overlap_is_detected() -> None:
    samples = [sample("A", "F1"), sample("B", "F1"), sample("C", "F2")]
    with pytest.raises(AnalysisInputError, match="both sides"):
        check_no_overlap(samples, {"A": TRAIN, "B": TEST, "C": TRAIN})
    with pytest.raises(AnalysisInputError, match="does not match"):
        check_no_overlap(samples, {"A": TRAIN, "B": TRAIN})
    with pytest.raises(AnalysisInputError, match="unknown split side"):
        check_no_overlap(samples, {"A": TRAIN, "B": TRAIN, "C": "validation"})


def test_sample_table_errors() -> None:
    header = " ".join(("FamilyID", "SampleID", "FatherID", "MotherID", "Sex"))
    header += " Population Superpopulation"
    with pytest.raises(AnalysisInputError, match="empty"):
        parse_sample_table([])
    with pytest.raises(AnalysisInputError, match="header"):
        parse_sample_table(["a b c\n"])
    with pytest.raises(AnalysisInputError, match="duplicate"):
        parse_sample_table([header, "F A 0 0 1 CEU EUR", "G A 0 0 1 CEU EUR"])
    with pytest.raises(AnalysisInputError, match="unknown superpopulation"):
        parse_sample_table([header, "F A 0 0 1 CEU XYZ"])
    with pytest.raises(AnalysisInputError, match="spans"):
        parse_sample_table([header, "F A 0 0 1 CEU EUR", "F B 0 0 1 YRI AFR"])
    with pytest.raises(AnalysisInputError, match="fields"):
        parse_sample_table([header, "F A 0 0 1 CEU"])


def test_fixture_sample_table_parses() -> None:
    samples = parse_sample_table(FIXTURE_TABLE.read_text(encoding="utf-8").splitlines())
    assert {s.sample_id for s in samples} == set(FIXTURE_NONREF)


def test_extract_refuses_to_run_before_a_split(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "SPLIT", tmp_path / "split.csv")
    assert cli.main(["extract", "--samples", str(FIXTURE_TABLE)]) == 2


# ------------------------------------------------------------------ counts


def test_genotype_count_matches_bcftools_on_fixture() -> None:
    lines = [
        line
        for line in FIXTURE_VCF.read_text(encoding="utf-8").splitlines()
        if line.startswith("#") or "SVTYPE=" not in line.split("\t")[7]
    ]
    counts = count_genotypes(lines)
    assert {s: c.nonref_sites for s, c in counts.items()} == FIXTURE_NONREF


def test_psc_sum_is_the_outcome() -> None:
    psc = parse_psc(FIXTURE_PSC.splitlines())
    assert psc["NA12878"].nonref_sites == FIXTURE_NONREF["NA12878"]
    assert psc["HG00403"].nonref_sites == FIXTURE_NONREF["HG00403"]


@pytest.mark.parametrize(
    ("genotype", "expected"),
    [
        ("0|0", False),
        ("0/0", False),
        ("./.", False),
        ("0|1", True),
        ("1|0", True),
        ("1/1", True),
        ("0|2", True),
        ("1", True),
        (".|1", True),
        ("0|0:35", False),
        ("0|1:35", True),
    ],
)
def test_has_alt(genotype: str, expected: bool) -> None:
    assert has_alt(genotype) is expected


def test_vcf_errors() -> None:
    with pytest.raises(AnalysisInputError, match="no #CHROM"):
        count_genotypes(["##fileformat=VCFv4.2"])
    head = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tA"
    with pytest.raises(AnalysisInputError, match="fields"):
        count_genotypes([head, "chr22\t1\t.\tA\tG\t.\t.\t.\tGT"])
    with pytest.raises(AnalysisInputError, match="structural"):
        count_genotypes([head, "chr22\t1\t.\tA\t<DEL>\t.\t.\tSVTYPE=DEL\tGT\t0|1"])
    with pytest.raises(AnalysisInputError, match="GT is not"):
        count_genotypes([head, "chr22\t1\t.\tA\tG\t.\t.\t.\tDP:GT\t3:0|1"])


def test_psc_errors() -> None:
    with pytest.raises(AnalysisInputError, match="no PSC"):
        parse_psc(["SN\t0\tnumber of samples:\t7"])
    with pytest.raises(AnalysisInputError, match="fields"):
        parse_psc(["PSC\t0\tA\t1"])
    with pytest.raises(AnalysisInputError, match="non-integer"):
        parse_psc(["PSC\t0\tA\t1\tx\t1\t1\t1\t1"])
    line = "PSC\t0\tA\t1\t1\t1\t1\t1\t1"
    with pytest.raises(AnalysisInputError, match="duplicate"):
        parse_psc([line, line])


def test_build_rows_rejects_missing_extra_and_disagreeing_samples() -> None:
    samples = [sample("A", "F1"), sample("B", "F2")]
    psc = {"A": PscCounts(1, 2, 3), "B": PscCounts(0, 1, 0)}
    a, b = SampleCounts(6, 4, 1), SampleCounts(1, 0, 0)
    rows = build_rows(samples, psc, {"A": a, "B": b})
    assert [r.outcome("nonref_sites") for r in rows] == [6, 1]
    assert [r.outcome("protein_altering_sites") for r in rows] == [1, 0]
    with pytest.raises(AnalysisInputError, match="PSC samples differ"):
        build_rows(samples, {"A": psc["A"]}, {"A": a, "B": b})
    with pytest.raises(AnalysisInputError, match="VCF samples differ"):
        build_rows(samples, psc, {"A": a, "B": b, "C": b})
    with pytest.raises(AnalysisInputError, match="disagree for 1"):
        build_rows(samples, psc, {"A": SampleCounts(5, 4, 1), "B": b})


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("1,2,3,7,5,1", "does not add up"),
        ("1,2,3,6,5,6", "not nested"),
        ("1,2,3,6,x,1", "non-integer"),
    ],
)
def test_read_counts_rejects_bad_rows(tmp_path: Path, row: str, message: str) -> None:
    path = tmp_path / "counts.csv"
    header = ",".join(COUNTS_HEADER)
    path.write_text(f"{header}\nA,F,CEU,EUR,{row}\n", encoding="utf-8")
    with pytest.raises(AnalysisInputError, match=message):
        read_counts(path)


# ------------------------------------------------------------------ metrics


def test_holdout_metrics_by_hand() -> None:
    points = [P("f1", "AFR", 10), P("f2", "AFR", 14), P("f3", "EUR", 4)]
    metrics = holdout_metrics(points, grand_mean=8.0, group_means={"AFR": 12.0, "EUR": 4.0})
    assert metrics["mae_baseline"] == pytest.approx((2 + 6 + 4) / 3)
    assert metrics["mae_model"] == pytest.approx((2 + 2 + 0) / 3)
    assert metrics["mae_ratio"] == pytest.approx(4 / 12)
    assert metrics["rmse_baseline"] == pytest.approx(math.sqrt((4 + 36 + 16) / 3))
    assert metrics["r2"] == pytest.approx(1 - 8 / 56)


def test_quantile_matches_linear_interpolation() -> None:
    assert quantile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5
    assert quantile([5.0], 0.975) == 5.0
    assert quantile([4.0, 1.0, 3.0, 2.0], 0.25) == pytest.approx(1.75)


def test_analyse_is_seeded_and_uses_training_means_only() -> None:
    rows = synthetic_rows()
    split = synthetic_split(rows)
    first = analyse(rows, split, resamples=50)
    assert analyse(rows, split, resamples=50) == first
    # Test families are F0 (values 100*k + 0 or 1); training means are 100*k + 25.5.
    outcomes = first["outcomes"]
    assert isinstance(outcomes, dict)
    assert list(outcomes) == ["protein_altering_sites", "annotated_sites", "nonref_sites"]
    result = outcomes["protein_altering_sites"]
    assert isinstance(result, dict)
    groups = result["superpopulations"]
    assert isinstance(groups, list)
    eur = next(g for g in groups if isinstance(g, dict) and g["superpopulation"] == "EUR")
    assert isinstance(eur, dict) and isinstance(eur["train"], dict)
    assert eur["train"]["mean"] == 425.5
    metrics = result["metrics"]
    assert isinstance(metrics, dict) and isinstance(metrics["mae_model"], dict)
    assert metrics["mae_model"]["value"] == 25.0


def test_analyse_needs_every_group_on_both_sides() -> None:
    rows = synthetic_rows()
    split = {r.sample.sample_id: TRAIN for r in rows}
    with pytest.raises(AnalysisInputError, match="no test samples"):
        analyse(rows, split, resamples=5)


# ------------------------------------------------------------------ consequences

HEAD = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tA\tB\tC"


def record(alt: str, info: str, *genotypes: str) -> str:
    return "\t".join(("chr22", "1", ".", "A", alt, ".", ".", info, "GT", *genotypes))


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        ("AC=1", None),
        ("AC=1;BCSQ=intron|G||protein_coding", {"intron"}),
        ("BCSQ=missense|G|T|protein_coding|+|1A>V|1C>T,intron|G||NMD", {"missense", "intron"}),
        ("BCSQ=missense&inframe_altering|G|T|pc", {"missense", "inframe_altering"}),
        ("BCSQ=*missense|G|T|pc", {"missense"}),
    ],
)
def test_consequence_terms(info: str, expected: set[str] | None) -> None:
    assert consequence_terms(info) == expected


def test_consequence_terms_errors() -> None:
    with pytest.raises(AnalysisInputError, match="haplotype"):
        consequence_terms("BCSQ=@123")
    with pytest.raises(AnalysisInputError, match="empty"):
        consequence_terms("BCSQ=")


def test_counts_by_consequence() -> None:
    lines = [
        HEAD,
        record("G", "AC=1", "0|1", "0|0", "1|1"),  # not annotated
        record("G", "BCSQ=synonymous|G|T|pc", "1|0", "0|0", "0|0"),  # annotated only
        record("G", "BCSQ=intron|G||pc,missense|G|T|pc", "0|1", "1|1", "0|0"),  # altering
        record("G", "BCSQ=splice_donor|G|T|pc", "0|0", "0|1", "0|0"),  # excluded term
        record("G", "BCSQ=stop_gained|G|T|pc", "0|0", "0|0", "0|0"),  # nobody carries it
    ]
    counts = count_genotypes(lines)
    assert counts == {
        "A": SampleCounts(nonref_sites=3, annotated_sites=2, protein_altering_sites=1),
        "B": SampleCounts(nonref_sites=2, annotated_sites=2, protein_altering_sites=1),
        "C": SampleCounts(nonref_sites=1, annotated_sites=0, protein_altering_sites=0),
    }


def test_multi_allelic_record_with_consequence_is_refused() -> None:
    lines = [HEAD, record("G,T", "BCSQ=missense|G|T|pc", "0|1", "0|2", "0|0")]
    with pytest.raises(AnalysisInputError, match="multi-allelic"):
        count_genotypes(lines)


def test_excluded_terms_are_not_protein_altering() -> None:
    for term in ("synonymous", "splice_donor", "splice_acceptor", "stop_retained", "intron"):
        assert term not in PROTEIN_ALTERING_TERMS
