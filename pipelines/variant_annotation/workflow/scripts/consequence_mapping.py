"""Terms of Ensembl VEP mapped to terms of `bcftools csq` (docs/decisions/0026).

Written, and committed, before any VEP response was fetched, so that no result can
have shaped it. It is never changed to improve agreement: a mistake found later is
recorded as an erratum in the ADR and the evaluation page.

Sources, both read on 2026-12-15:

- VEP: the table of 41 terms at
  https://www.ensembl.org/info/genome/variation/prediction/predicted_data.html (that page
  is the release 116 archive).
- csq: "Supported consequence types" in the bcftools 1.25 manual. It lists 21 names and
  gives no definitions, so a pair of terms is matched on its name and on the Ensembl
  description of the VEP term. That is a judgement, written down here, not a fact the
  csq manual states.

Every VEP term falls in exactly one of four groups:

- `MAPPED`: a consequence on a transcript that csq can also name. Two or more VEP terms
  may map to one csq term, which is why terms are compared as sets.
- `MODIFIERS`: a property of the transcript that VEP reports next to a consequence, such
  as "target of nonsense-mediated decay". Not a consequence, so not compared; counted.
- `GAP_TERMS`: classes csq cannot produce (upstream, downstream, regulatory, intergenic)
  or has no name for. A coverage gap, never a disagreement.
- Anything else is `unknown` and is counted and reported, never dropped silently.
"""

from collections.abc import Iterable
from dataclasses import dataclass

CSQ_TERMS = frozenset(
    {
        "3_prime_utr",
        "5_prime_utr",
        "coding_sequence",
        "feature_elongation",
        "frameshift",
        "inframe_altering",
        "inframe_deletion",
        "inframe_insertion",
        "intergenic",
        "intron",
        "missense",
        "non_coding",
        "splice_acceptor",
        "splice_donor",
        "splice_region",
        "start_lost",
        "start_retained",
        "stop_gained",
        "stop_lost",
        "stop_retained",
        "synonymous",
    }
)

# csq names that describe no transcript. Listed in the manual, but the pipeline's output
# gives a record outside every transcript no BCSQ entry (ADR 0022). If csq ever writes
# one, it is counted and does not take part in a transcript comparison.
CSQ_NO_TRANSCRIPT = frozenset({"intergenic"})

# Observed in csq's own output on the full region, before any VEP response was fetched
# (ADR 0026, amendment 1), and not in the manual's list of 21: csq appends this to the terms
# of an entry on a transcript with biotype NMD. It is csq's counterpart of VEP's
# NMD_transcript_variant: a property of the transcript, not a consequence.
CSQ_MODIFIERS = frozenset({"NMD_transcript"})

# csq prints these two with a gene and a biotype and *no transcript id*
# (`intron|MTMR3||protein_coding`); every term that has a transcript id is another one.
# They are therefore compared per (variant, gene, biotype), the others per (variant, transcript).
GENE_LEVEL_TERMS = frozenset({"intron", "non_coding"})

# csq prints the Ensembl biotype `nonsense_mediated_decay` as `NMD`; the other biotypes that
# appeared in its output (protein_coding, lncRNA, retained_intron, processed_pseudogene,
# snRNA, miRNA) are Ensembl's own names.
BIOTYPE_ALIASES = {"nonsense_mediated_decay": "NMD"}


def csq_biotype(ensembl_biotype: str) -> str:
    """An Ensembl biotype as csq prints it."""
    return BIOTYPE_ALIASES.get(ensembl_biotype, ensembl_biotype)


MAPPED: dict[str, str] = {
    "splice_acceptor_variant": "splice_acceptor",
    "splice_donor_variant": "splice_donor",
    "stop_gained": "stop_gained",
    "frameshift_variant": "frameshift",
    "stop_lost": "stop_lost",
    "start_lost": "start_lost",
    "feature_elongation": "feature_elongation",
    "inframe_insertion": "inframe_insertion",
    "inframe_deletion": "inframe_deletion",
    "missense_variant": "missense",
    # SO: protein_altering_variant; csq's closest name for a protein change that is none of
    # the above is inframe_altering.
    "protein_altering_variant": "inframe_altering",
    "splice_region_variant": "splice_region",
    # Newer VEP terms for parts of the splice region. csq has one name for the whole of it,
    # and its region may be narrower (the polypyrimidine tract reaches 17 bases into the
    # intron), so differences here are expected and are reported as disagreements.
    "splice_donor_5th_base_variant": "splice_region",
    "splice_donor_region_variant": "splice_region",
    "splice_polypyrimidine_tract_variant": "splice_region",
    "start_retained_variant": "start_retained",
    "stop_retained_variant": "stop_retained",
    "synonymous_variant": "synonymous",
    # VEP gives the second term for a transcript with an incomplete CDS; csq's
    # coding_sequence is its name for a change in a coding sequence it cannot translate.
    "coding_sequence_variant": "coding_sequence",
    "incomplete_terminal_codon_variant": "coding_sequence",
    # A mature miRNA is an exon of a non-coding transcript.
    "mature_miRNA_variant": "non_coding",
    "non_coding_transcript_exon_variant": "non_coding",
    "5_prime_UTR_variant": "5_prime_utr",
    "3_prime_UTR_variant": "3_prime_utr",
    "intron_variant": "intron",
}

MODIFIERS = frozenset(
    {
        "NMD_transcript_variant",
        "non_coding_transcript_variant",
        "coding_transcript_variant",
        "sequence_variant",
    }
)

GAP_TERMS = frozenset(
    {
        "upstream_gene_variant",
        "downstream_gene_variant",
        "intergenic_variant",
        "regulatory_region_variant",
        "regulatory_region_ablation",
        "regulatory_region_amplification",
        "TF_binding_site_variant",
        "TFBS_ablation",
        "TFBS_amplification",
        # Need a deleted or duplicated feature: csq has no name for these.
        "transcript_ablation",
        "transcript_amplification",
        "feature_truncation",
    }
)


@dataclass(frozen=True)
class Translation:
    """What a list of VEP terms means in csq's vocabulary."""

    mapped: frozenset[str]  # csq terms
    modifiers: tuple[str, ...]
    gaps: tuple[str, ...]
    unknown: tuple[str, ...]


def translate(vep_terms: Iterable[str]) -> Translation:
    """Sort VEP terms into the four groups; the mapped ones are returned as csq terms."""
    mapped: set[str] = set()
    modifiers: list[str] = []
    gaps: list[str] = []
    unknown: list[str] = []
    for term in vep_terms:
        if term in MAPPED:
            mapped.add(MAPPED[term])
        elif term in MODIFIERS:
            modifiers.append(term)
        elif term in GAP_TERMS:
            gaps.append(term)
        else:
            unknown.append(term)
    return Translation(frozenset(mapped), tuple(modifiers), tuple(gaps), tuple(unknown))
