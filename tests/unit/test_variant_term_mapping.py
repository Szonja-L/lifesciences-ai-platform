"""The frozen term mapping between VEP and bcftools csq (docs/decisions/0026)."""

import consequence_mapping as mapping

# The 41 terms of the Ensembl release 116 table, in the page's order (read 2026-12-15).
ENSEMBL_TABLE = [
    "transcript_ablation",
    "splice_acceptor_variant",
    "splice_donor_variant",
    "stop_gained",
    "frameshift_variant",
    "stop_lost",
    "start_lost",
    "transcript_amplification",
    "feature_elongation",
    "feature_truncation",
    "inframe_insertion",
    "inframe_deletion",
    "missense_variant",
    "protein_altering_variant",
    "splice_donor_5th_base_variant",
    "splice_region_variant",
    "splice_donor_region_variant",
    "splice_polypyrimidine_tract_variant",
    "incomplete_terminal_codon_variant",
    "start_retained_variant",
    "stop_retained_variant",
    "synonymous_variant",
    "coding_sequence_variant",
    "mature_miRNA_variant",
    "5_prime_UTR_variant",
    "3_prime_UTR_variant",
    "non_coding_transcript_exon_variant",
    "intron_variant",
    "NMD_transcript_variant",
    "non_coding_transcript_variant",
    "coding_transcript_variant",
    "upstream_gene_variant",
    "downstream_gene_variant",
    "TFBS_ablation",
    "TFBS_amplification",
    "TF_binding_site_variant",
    "regulatory_region_ablation",
    "regulatory_region_amplification",
    "regulatory_region_variant",
    "intergenic_variant",
    "sequence_variant",
]


def test_every_term_of_the_ensembl_table_is_in_exactly_one_group() -> None:
    assert len(ENSEMBL_TABLE) == len(set(ENSEMBL_TABLE)) == 41
    groups = [set(mapping.MAPPED), set(mapping.MODIFIERS), set(mapping.GAP_TERMS)]
    for term in ENSEMBL_TABLE:
        assert sum(term in group for group in groups) == 1, term
    # And nothing is mapped, or set aside, that the table does not contain.
    assert set().union(*groups) == set(ENSEMBL_TABLE)


def test_every_target_is_a_csq_term_and_every_csq_term_can_be_reached() -> None:
    assert len(mapping.CSQ_TERMS) == 21
    assert set(mapping.MAPPED.values()) <= mapping.CSQ_TERMS
    # `intergenic` is the one csq name that belongs to no transcript; VEP's
    # intergenic_variant is a coverage gap, so nothing maps to it.
    unreached = mapping.CSQ_TERMS - set(mapping.MAPPED.values())
    assert unreached == mapping.CSQ_NO_TRANSCRIPT


def test_several_vep_terms_can_give_one_csq_term() -> None:
    result = mapping.translate(["non_coding_transcript_exon_variant", "mature_miRNA_variant"])
    assert result.mapped == {"non_coding"}
    splice = mapping.translate(["splice_region_variant", "splice_donor_region_variant"])
    assert splice.mapped == {"splice_region"}


def test_a_term_csq_cannot_produce_is_a_gap_and_a_transcript_property_is_not() -> None:
    result = mapping.translate(
        ["upstream_gene_variant", "intron_variant", "NMD_transcript_variant"]
    )
    assert result.mapped == {"intron"}
    assert result.gaps == ("upstream_gene_variant",)
    assert result.modifiers == ("NMD_transcript_variant",)
    assert result.unknown == ()


def test_an_unknown_term_is_reported_and_not_dropped() -> None:
    result = mapping.translate(["missense_variant", "a_term_of_release_117"])
    assert result.mapped == {"missense"}
    assert result.unknown == ("a_term_of_release_117",)


def test_csq_has_two_tiers_and_one_modifier_that_the_manual_does_not_list() -> None:
    # Observed in csq's output before any VEP response existed (ADR 0026, amendment 1).
    assert {"intron", "non_coding"} == mapping.GENE_LEVEL_TERMS
    assert mapping.GENE_LEVEL_TERMS <= mapping.CSQ_TERMS
    assert {"NMD_transcript"} == mapping.CSQ_MODIFIERS
    assert not mapping.CSQ_MODIFIERS & mapping.CSQ_TERMS


def test_csq_prints_the_nmd_biotype_in_short_form() -> None:
    assert mapping.csq_biotype("nonsense_mediated_decay") == "NMD"
    assert mapping.csq_biotype("protein_coding") == "protein_coding"
