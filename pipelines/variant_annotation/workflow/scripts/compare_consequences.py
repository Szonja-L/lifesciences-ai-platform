"""Compare the pipeline's `bcftools csq` consequences with a cached VEP snapshot (task 3.7).

    python pipelines/variant_annotation/workflow/scripts/compare_consequences.py \
        --annotated <results>/annotated/annotated.vcf.gz \
        --snapshot evaluation/variant_pipeline/v1/vep_snapshot \
        --out evaluation/variant_pipeline/v1

What is compared, how terms are mapped and what counts as agreement is fixed in
docs/decisions/0026-reference-comparison.md and `consequence_mapping.py`, written before
any VEP response was fetched. This script only counts. It writes:

- `summary.json`: every number, each with its denominator, and the inputs' hashes;
- `tables.md`: the same numbers as tables, with examples;
- `pairs.csv.gz`: one row per feature (below) that either tool reports;
- `disagreements.csv`: the rows of `pairs.csv.gz` where the tools differ.

A feature is what csq attaches a consequence to: a transcript (`ENST...`) for every term but
`intron` and `non_coding`, which csq prints with a gene and a biotype and no transcript, so
for those the feature is the gene and biotype. VEP's transcript entries are turned into the
same features. No time stamps and no paths, so equal inputs give equal bytes. Agreement
between two tools on one Ensembl release is not evidence that either is right. Research and
education only.
"""

import argparse
import csv
import gzip
import io
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from annotate_variants import consequences
from consequence_mapping import (
    CSQ_MODIFIERS,
    CSQ_NO_TRANSCRIPT,
    CSQ_TERMS,
    GENE_LEVEL_TERMS,
    csq_biotype,
    translate,
)
from pipeline_io import PipelineError, content_sha256, sha256_of, vcf_lines
from vep_snapshot import SnapshotError, Variant, read_entry, verify_snapshot

SCHEMA_VERSION = 2
NOTE = (
    "Research and educational use only. Agreement between two tools on one Ensembl release "
    "is not evidence that either is right. Consequences are predictions from gene models, "
    "not clinical interpretations."
)
EXAMPLES_PER_CATEGORY = 3
TOP_PATTERNS = 15
TOP_BREAKDOWN = 6
KINDS = ("transcript", "gene_biotype")

Feature = tuple[str, str]  # ("transcript", "ENST...") or ("gene_biotype", "GENE|biotype")


# ------------------------------------------------------------------ what each tool says


@dataclass
class CsqCall:
    """What csq said about one variant."""

    features: dict[Feature, set[str]] = field(default_factory=dict)  # csq terms printed
    entries: Counter[Feature] = field(default_factory=Counter)
    merged: set[Feature] = field(default_factory=set)  # several entries or terms collapsed
    gene: dict[Feature, str] = field(default_factory=dict)
    biotype: dict[Feature, str] = field(default_factory=dict)
    modifiers: list[str] = field(default_factory=list)  # NMD_transcript
    no_transcript: list[str] = field(default_factory=list)  # csq's own `intergenic`
    unknown: list[str] = field(default_factory=list)  # in none of csq's lists
    any_entry: bool = False


@dataclass
class VepTranscript:
    mapped: set[str] = field(default_factory=set)  # csq terms
    gaps: list[str] = field(default_factory=list)
    modifiers: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    entries: int = 0
    gene: str = ""
    biotype: str = ""
    raw: set[str] = field(default_factory=set)  # VEP's own terms, before mapping


@dataclass
class VepCall:
    """What VEP said about one variant."""

    transcripts: dict[str, VepTranscript] = field(default_factory=dict)
    other_gaps: list[str] = field(default_factory=list)  # intergenic, regulatory, motif
    other_modifiers: list[str] = field(default_factory=list)
    other_unknown: list[str] = field(default_factory=list)
    any_entry: bool = False


@dataclass
class VepFeatures:
    """VEP's transcript entries re-expressed as csq's features."""

    terms: dict[Feature, set[str]] = field(default_factory=dict)
    gene: dict[Feature, str] = field(default_factory=dict)
    biotype: dict[Feature, str] = field(default_factory=dict)
    gap_text: dict[Feature, str] = field(default_factory=dict)
    raw: dict[Feature, set[str]] = field(default_factory=dict)  # VEP terms behind `terms`
    entries: Counter[Feature] = field(default_factory=Counter)


def _bare(transcript: str) -> str:
    """A transcript id without its version (`ENST...3` and `ENST...` are the same)."""
    return transcript.split(".")[0]


def read_csq(annotated: Path) -> dict[Variant, CsqCall]:
    calls: dict[Variant, CsqCall] = {}
    for line in vcf_lines(annotated):
        if line.startswith("#"):
            continue
        fields = line.rstrip("\r\n").split("\t")
        if len(fields) < 8:
            raise PipelineError(f"{annotated}: a record has fewer than 8 columns")
        variant = Variant(int(fields[1]), fields[3], fields[4], fields[0].removeprefix("chr"))
        if variant in calls:
            raise PipelineError(f"{annotated}: {variant.vep_line()} appears twice")
        call = CsqCall()
        for entry in consequences(fields[7]):
            call.any_entry = True
            terms = [term for term in entry[0].split("&") if term]
            body: set[str] = set()
            for term in terms:
                if term in CSQ_MODIFIERS:
                    call.modifiers.append(term)
                elif term in CSQ_NO_TRANSCRIPT:
                    call.no_transcript.append(term)
                elif term in CSQ_TERMS:
                    body.add(term)
                else:
                    call.unknown.append(term)
            if not body:
                continue
            gene = entry[1] if len(entry) > 1 else ""
            biotype = entry[3] if len(entry) > 3 else ""
            transcript = _bare(entry[2]) if len(entry) > 2 else ""
            feature: Feature = (
                ("transcript", transcript) if transcript else ("gene_biotype", f"{gene}|{biotype}")
            )
            call.features.setdefault(feature, set()).update(body)
            call.entries[feature] += 1
            if call.entries[feature] > 1 or len(body) > 1:
                call.merged.add(feature)
            call.gene[feature], call.biotype[feature] = gene, biotype
        calls[variant] = call
    return calls


def parse_input(text: str) -> Variant:
    """The variant behind a line we sent (`22 POS . REF ALT . . .`), as VEP echoes it."""
    fields = text.split()
    if len(fields) < 5:
        raise SnapshotError(f"VEP echoed an input that is not one we sent: {text!r}")
    return Variant(int(fields[1]), fields[3], fields[4], fields[0].removeprefix("chr"))


def read_vep(snapshot: Path) -> tuple[dict[Variant, VepCall], list[Variant]]:
    """The answered variants, and the variants VEP rejected."""
    verify_snapshot(snapshot)
    calls: dict[Variant, VepCall] = {}
    rejected: list[Variant] = []
    for path in sorted((snapshot / "requests").glob("*.json.gz")):
        entry = read_entry(path)
        lines = entry["request"]["variants"]
        if entry["status"] == 400 and len(lines) == 1:
            rejected.append(parse_input(lines[0]))
        if entry["status"] != 200:
            continue
        for result in entry["response"]:
            variant = parse_input(result["input"])
            if variant in calls:
                raise SnapshotError(f"{variant.vep_line()} is answered twice in the snapshot")
            calls[variant] = _vep_call(result)
    return calls, sorted(rejected)


def _vep_call(result: Mapping[str, Any]) -> VepCall:
    call = VepCall()
    for item in result.get("transcript_consequences", []):
        call.any_entry = True
        transcript = call.transcripts.setdefault(_bare(item["transcript_id"]), VepTranscript())
        translation = translate(item["consequence_terms"])
        transcript.mapped |= translation.mapped
        transcript.gaps += translation.gaps
        transcript.modifiers += translation.modifiers
        transcript.unknown += translation.unknown
        transcript.entries += 1
        transcript.raw.update(item["consequence_terms"])
        transcript.gene = item.get("gene_symbol") or item.get("gene_id", "")
        transcript.biotype = item.get("biotype", "")
    for key in ("intergenic_consequences", "regulatory_feature_consequences"):
        for item in result.get(key, []):
            call.any_entry = True
            translation = translate(item["consequence_terms"])
            call.other_gaps += translation.gaps
            call.other_modifiers += translation.modifiers
            call.other_unknown += translation.unknown
            # A mapped term outside any transcript would be a surprise; keep it visible.
            call.other_unknown += [f"mapped-without-transcript:{t}" for t in translation.mapped]
    for item in result.get("motif_feature_consequences", []):
        call.any_entry = True
        translation = translate(item["consequence_terms"])
        call.other_gaps += translation.gaps
        call.other_unknown += translation.unknown
    return call


def vep_features(call: VepCall) -> VepFeatures:
    """VEP's transcripts as csq's features: transcript terms per transcript, and the two
    gene-level terms per (gene, biotype as csq prints it)."""
    out = VepFeatures()
    for transcript_id, transcript in call.transcripts.items():
        transcript_terms = transcript.mapped - GENE_LEVEL_TERMS
        if transcript_terms:
            feature: Feature = ("transcript", transcript_id)
            out.terms[feature] = set(transcript_terms)
            out.gene[feature], out.biotype[feature] = transcript.gene, transcript.biotype
            out.gap_text[feature] = _signature(transcript.gaps + transcript.modifiers, empty="")
            out.entries[feature] = transcript.entries
            out.raw[feature] = _raw_behind(transcript.raw, transcript_terms)
        gene_terms = transcript.mapped & GENE_LEVEL_TERMS
        if gene_terms:
            biotype = csq_biotype(transcript.biotype)
            feature = ("gene_biotype", f"{transcript.gene}|{biotype}")
            out.terms.setdefault(feature, set()).update(gene_terms)
            out.gene[feature], out.biotype[feature] = transcript.gene, biotype
            out.gap_text.setdefault(feature, "")
            out.raw.setdefault(feature, set()).update(_raw_behind(transcript.raw, gene_terms))
            out.entries[feature] += transcript.entries
    return out


def _raw_behind(raw: set[str], mapped: set[str]) -> set[str]:
    """The VEP terms that map onto these csq terms."""
    return {term for term in raw if translate([term]).mapped & mapped}


# ------------------------------------------------------------------ counting


def _fraction(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _share(numerator: int, denominator: int) -> dict[str, Any]:
    return {"n": numerator, "of": denominator, "fraction": _fraction(numerator, denominator)}


def pair_category(csq: set[str], vep: set[str]) -> str:
    if csq == vep:
        return "agree"
    if csq < vep:
        return "vep_superset"
    if vep < csq:
        return "csq_superset"
    return "different"


def _signature(terms: Sequence[str] | set[str], empty: str = "(none)") -> str:
    return "+".join(sorted(set(terms))) or empty


def _breakdown(rows: Sequence[Mapping[str, str]]) -> dict[str, dict[str, dict[str, int]]]:
    """For each kind of disagreement: where it happens (biotype, gene) and which VEP terms."""
    groups: dict[str, dict[str, Counter[str]]] = {}
    for row in rows:
        if row["category"] == "agree":
            continue
        group = groups.setdefault(
            f"{row['kind']}/{row['category']}",
            {"biotype": Counter(), "gene": Counter(), "vep_terms_raw": Counter()},
        )
        group["biotype"][row["csq_biotype"] or row["vep_biotype"] or "(none)"] += 1
        group["gene"][row["gene"] or "(none)"] += 1
        group["vep_terms_raw"][row["vep_terms_raw"] or "(none)"] += 1
    return {
        name: {
            field_name: dict(sorted(counter.items(), key=lambda i: (-i[1], i[0]))[:TOP_BREAKDOWN])
            for field_name, counter in fields.items()
        }
        for name, fields in sorted(groups.items())
    }


def _agreement(tally: Mapping[tuple[str, str], int], kinds: Sequence[str]) -> dict[str, Any]:
    def total(bucket: str) -> int:
        return sum(tally[(kind, bucket)] for kind in kinds)

    both = total("both")
    union = both + total("only_vep") + total("only_csq")
    return {
        "features_where_both_report_a_mapped_term": both,
        "agree": _share(total("agree"), both),
        "vep_superset": _share(total("vep_superset"), both),
        "csq_superset": _share(total("csq_superset"), both),
        "different": _share(total("different"), both),
        "features_reported_by_either": union,
        "reported_by_both": _share(both, union),
        "only_vep": _share(total("only_vep"), union),
        "only_csq": _share(total("only_csq"), union),
    }


def compare(
    keys: Sequence[Variant],
    csq: Mapping[Variant, CsqCall],
    vep: Mapping[Variant, VepCall],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Counts for these variants, and one row per feature either tool reports."""
    answered = [key for key in keys if key in vep]
    coverage = Counter[str]()
    gap_variants: dict[str, set[Variant]] = {}
    gap_entries = Counter[str]()
    modifier_entries = Counter[str]()
    unknown_terms = Counter[str]()
    tally = Counter[tuple[str, str]]()
    collapsed = Counter[str]()
    variant_level = Counter[str]()
    patterns: dict[tuple[str, str], Counter[tuple[str, str]]] = {}
    rows: list[dict[str, str]] = []

    for key in keys:
        c = csq.get(key, CsqCall())
        coverage["csq_any"] += c.any_entry
        coverage["csq_mapped"] += bool(c.features)
        coverage["csq_own_intergenic_term"] += bool(c.no_transcript)
        modifier_entries.update(f"csq:{t}" for t in c.modifiers)
        unknown_terms.update(f"csq:{t}" for t in c.unknown)
        v = vep.get(key)
        if v is None:
            continue
        vf = vep_features(v)
        coverage["vep_any"] += v.any_entry
        coverage["vep_mapped"] += bool(vf.terms)
        for term in set(v.other_gaps).union(*(set(t.gaps) for t in v.transcripts.values())):
            gap_variants.setdefault(term, set()).add(key)
        for transcript in v.transcripts.values():
            gap_entries.update(transcript.gaps)
            modifier_entries.update(f"vep:{t}" for t in transcript.modifiers)
            unknown_terms.update(f"vep:{t}" for t in transcript.unknown)
        gap_entries.update(v.other_gaps)
        modifier_entries.update(f"vep:{t}" for t in v.other_modifiers)
        unknown_terms.update(f"vep:{t}" for t in v.other_unknown)

        c_body, v_body = bool(c.features), bool(vf.terms)
        if c_body and v_body:
            coverage["both_mapped"] += 1
        elif c_body:
            coverage["only_csq_mapped"] += 1
        elif v_body:
            coverage["only_vep_mapped"] += 1
        else:
            coverage["neither_mapped"] += 1
            coverage["neither_mapped_vep_names_a_gap_or_modifier"] += v.any_entry
        if c_body or v_body:
            c_union = set().union(*c.features.values()) if c.features else set()
            v_union = set().union(*vf.terms.values()) if vf.terms else set()
            variant_level["denominator"] += 1
            variant_level["agree" if c_union == v_union else "disagree"] += 1

        for feature in sorted(set(c.features) | set(vf.terms)):
            kind, name = feature
            c_terms, v_terms = c.features.get(feature, set()), vf.terms.get(feature, set())
            if feature in c.merged:
                collapsed[f"csq_{kind}_features_with_several_entries_or_terms"] += 1
            if vf.entries[feature] > 1:
                collapsed[f"vep_{kind}_features_with_several_entries"] += 1
            if c_terms and v_terms:
                category = pair_category(c_terms, v_terms)
                tally[(kind, "both")] += 1
            elif v_terms:
                category = "only_vep"
            else:
                category = "only_csq"
            tally[(kind, category)] += 1
            if category != "agree":
                pattern = (_signature(c_terms), _signature(v_terms))
                patterns.setdefault((kind, category), Counter())[pattern] += 1
            rows.append(
                {
                    "variant": f"{key.chrom}:{key.pos}:{key.ref}:{key.alt}",
                    "kind": kind,
                    "feature": name,
                    "gene": vf.gene.get(feature) or c.gene.get(feature, ""),
                    "csq_biotype": c.biotype.get(feature, ""),
                    "vep_biotype": vf.biotype.get(feature, ""),
                    "csq_terms": _signature(c_terms, empty=""),
                    "vep_terms_mapped": _signature(v_terms, empty=""),
                    "vep_terms_raw": _signature(vf.raw.get(feature, set()), empty=""),
                    "vep_terms_gap_or_modifier": vf.gap_text.get(feature, ""),
                    "category": category,
                }
            )

    n, m = len(keys), len(answered)
    summary: dict[str, Any] = {
        "variants": n,
        "vep_answered": m,
        "vep_no_answer": n - m,
        "coverage": {
            "denominator": n,
            "denominator_of_the_four_way_split": m,
            "csq_any_consequence": _share(coverage["csq_any"], n),
            "csq_mapped_consequence": _share(coverage["csq_mapped"], n),
            "vep_any_consequence": _share(coverage["vep_any"], n),
            "vep_mapped_consequence": _share(coverage["vep_mapped"], n),
            "both_mapped": _share(coverage["both_mapped"], m),
            "only_csq_mapped": _share(coverage["only_csq_mapped"], m),
            "only_vep_mapped": _share(coverage["only_vep_mapped"], m),
            "neither_mapped": _share(coverage["neither_mapped"], m),
            "neither_mapped_but_vep_names_a_gap_or_modifier_term": _share(
                coverage["neither_mapped_vep_names_a_gap_or_modifier"], coverage["neither_mapped"]
            ),
            "variants_with_csq_own_intergenic_term": coverage["csq_own_intergenic_term"],
        },
        "gap_terms_not_producible_by_csq": {
            term: {"variants": len(gap_variants.get(term, ())), "entries": count}
            for term, count in sorted(gap_entries.items())
        },
        "transcript_property_terms_set_aside": dict(sorted(modifier_entries.items())),
        "unknown_terms": dict(sorted(unknown_terms.items())),
        "agreement": {
            "transcript": _agreement(tally, ["transcript"]),
            "gene_biotype": _agreement(tally, ["gene_biotype"]),
            "all_features": _agreement(tally, KINDS),
        },
        "variant_level": {
            "denominator_either_tool_gives_a_mapped_term": variant_level["denominator"],
            "agree": _share(variant_level["agree"], variant_level["denominator"]),
            "disagree": _share(variant_level["disagree"], variant_level["denominator"]),
        },
        "collapsed": dict(sorted(collapsed.items())),
        "patterns": {
            f"{kind}/{category}": {
                "total": sum(counter.values()),
                "most_common": [
                    {"csq": c_sig, "vep": v_sig, "features": count}
                    for (c_sig, v_sig), count in sorted(
                        counter.items(), key=lambda item: (-item[1], item[0])
                    )[:TOP_PATTERNS]
                ],
            }
            for (kind, category), counter in sorted(patterns.items())
        },
        "breakdown": _breakdown(rows),
    }
    return summary, rows


# ------------------------------------------------------------------ files


def _gzip_bytes(text: str) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as packed:
        packed.write(text.encode("utf-8"))
    return buffer.getvalue()


def _csv_text(rows: Sequence[Mapping[str, str]], columns: Sequence[str]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _atomic_write(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def read_subset_keys(vcf: Path) -> list[Variant]:
    """Records of a VCF without `SVTYPE`: the fixture's records the pipeline annotates."""
    keys: set[Variant] = set()
    for line in vcf_lines(vcf):
        if line.startswith("#"):
            continue
        fields = line.rstrip("\r\n").split("\t")
        if "SVTYPE=" in fields[7]:
            continue
        keys.add(Variant(int(fields[1]), fields[3], fields[4], fields[0].removeprefix("chr")))
    return sorted(keys)


def consistency(
    subset: Sequence[Variant], full: Mapping[Variant, CsqCall], other: Mapping[Variant, CsqCall]
) -> dict[str, int]:
    """Do two csq runs say the same about the same keys (full region against fixture)?"""
    both = [k for k in subset if k in full and k in other]
    return {
        "keys": len(subset),
        "present_in_both_runs": len(both),
        "identical_consequences": sum(1 for k in both if full[k].features == other[k].features),
    }


def run_comparison(
    annotated: Path,
    snapshot: Path,
    out_dir: Path,
    *,
    fixture_vcf: Path | None = None,
    fixture_annotated: Path | None = None,
) -> dict[str, Any]:
    csq = read_csq(annotated)
    vep, rejected = read_vep(snapshot)
    keys = sorted(csq)
    manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
    extra = set(vep) - set(csq)
    if extra:
        raise PipelineError(
            f"the snapshot answers {len(extra)} variants that the annotated VCF does not have"
        )
    summary_all, rows = compare(keys, csq, vep)
    summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "note": NOTE,
        "inputs": {
            "annotated_vcf_content_sha256": content_sha256(annotated),
            "snapshot_manifest_sha256": sha256_of(snapshot / "manifest.json"),
            "snapshot_variants_sha256": manifest["variants_sha256"],
            "term_mapping_sha256": sha256_of(Path(__file__).with_name("consequence_mapping.py")),
            "ensembl_release_before": manifest["ensembl_before"]["software_release"],
            "ensembl_release_after": manifest["ensembl_after"]["software_release"],
        },
        "vep_rejected_variants": [v.vep_line() for v in rejected],
        "all": summary_all,
    }
    if fixture_vcf is not None:
        fixture_keys = read_subset_keys(fixture_vcf)
        subset = [key for key in fixture_keys if key in csq]
        sub_summary, _ = compare(subset, csq, vep)
        summary["fixture_window"] = {
            "fixture_records_without_svtype": len(fixture_keys),
            "found_in_the_comparison_set": len(subset),
            **sub_summary,
        }
        if fixture_annotated is not None:
            summary["fixture_run_consistency"] = consistency(
                subset, csq, read_csq(fixture_annotated)
            )
    out_dir.mkdir(parents=True, exist_ok=True)
    columns = list(rows[0]) if rows else ["variant"]
    _atomic_write(out_dir / "pairs.csv.gz", _gzip_bytes(_csv_text(rows, columns)))
    different = [row for row in rows if row["category"] != "agree"]
    _atomic_write(out_dir / "disagreements.csv", _csv_text(different, columns).encode("utf-8"))
    _atomic_write(out_dir / "summary.json", (json.dumps(summary, indent=2) + "\n").encode("utf-8"))
    _atomic_write(out_dir / "tables.md", render_tables(summary, rows).encode("utf-8"))
    return summary


# ------------------------------------------------------------------ the tables


def _pct(share: Mapping[str, Any]) -> str:
    fraction = share["fraction"]
    return "n/a" if fraction is None else f"{100 * fraction:.1f}%"


def _line(label: str, share: Mapping[str, Any]) -> str:
    return f"| {label} | {share['n']:,} | {share['of']:,} | {_pct(share)} |"


def _block(title: str, summary: Mapping[str, Any]) -> list[str]:
    cov, agreement = summary["coverage"], summary["agreement"]
    out = [
        f"## {title}",
        "",
        f"{summary['variants']:,} variants; VEP answered {summary['vep_answered']:,} "
        f"and gave no answer for {summary['vep_no_answer']:,}.",
        "",
        "### Coverage (first four rows: all variants; the rest: variants VEP answered)",
        "",
        "| | Variants | Of | Share |",
        "|---|---|---|---|",
        _line("csq: any consequence", cov["csq_any_consequence"]),
        _line("csq: a consequence VEP's vocabulary maps onto", cov["csq_mapped_consequence"]),
        _line("VEP: any consequence", cov["vep_any_consequence"]),
        _line("VEP: a consequence csq can name", cov["vep_mapped_consequence"]),
        _line("Both give a mapped consequence", cov["both_mapped"]),
        _line("Only csq", cov["only_csq_mapped"]),
        _line("Only VEP", cov["only_vep_mapped"]),
        _line("Neither (concordant absence)", cov["neither_mapped"]),
        _line(
            "of those, VEP still names an upstream, downstream, intergenic or regulatory term",
            cov["neither_mapped_but_vep_names_a_gap_or_modifier_term"],
        ),
        "",
        "### Agreement per feature",
        "",
        "| Feature and rule | Count | Of | Share |",
        "|---|---|---|---|",
    ]
    for label, name in (
        ("transcript (every term but intron and non_coding)", "transcript"),
        ("gene and biotype (intron, non_coding)", "gene_biotype"),
        ("both kinds together", "all_features"),
    ):
        block = agreement[name]
        out += [
            _line(f"{label}: identical term sets", block["agree"]),
            _line("  VEP has extra terms (csq's set is inside VEP's)", block["vep_superset"]),
            _line("  csq has extra terms (VEP's set is inside csq's)", block["csq_superset"]),
            _line("  different terms on both sides", block["different"]),
            _line("  feature reported by both tools", block["reported_by_both"]),
            _line("    only by VEP", block["only_vep"]),
            _line("    only by csq", block["only_csq"]),
        ]
    level = summary["variant_level"]["agree"]
    out += [
        _line("Variant: union of terms over all features identical", level),
        "",
        "### Coverage gap: VEP terms csq cannot produce (not disagreements)",
        "",
        "| VEP term | Variants | Entries |",
        "|---|---|---|",
        *[
            f"| `{t}` | {v['variants']:,} | {v['entries']:,} |"
            for t, v in summary["gap_terms_not_producible_by_csq"].items()
        ],
        "",
    ]
    if summary["transcript_property_terms_set_aside"]:
        listed = ", ".join(
            f"`{t}` {n:,}" for t, n in summary["transcript_property_terms_set_aside"].items()
        )
        out += [f"Set aside as transcript properties: {listed}", ""]
    out += [f"Terms in neither tool's vocabulary: {summary['unknown_terms'] or 'none'}", ""]
    for name, block in summary["patterns"].items():
        shown = len(block["most_common"])
        out += [
            f"### Disagreements: {name} ({block['total']:,} features; {shown} most common)",
            "",
            "| csq says | VEP says (mapped) | Features |",
            "|---|---|---|",
            *[f"| `{e['csq']}` | `{e['vep']}` | {e['features']:,} |" for e in block["most_common"]],
            "",
        ]
    out += ["### Where the disagreements are (top entries; biotype as csq prints it)", ""]
    for name, fields in summary["breakdown"].items():
        out.append(f"- `{name}`")
        for field_name, counts in fields.items():
            listed = ", ".join(f"{key} {count:,}" for key, count in counts.items())
            out.append(f"  - {field_name}: {listed}")
    out.append("")
    return out


def render_tables(summary: Mapping[str, Any], rows: Sequence[Mapping[str, str]]) -> str:
    out = [
        "# Reference comparison: bcftools csq against VEP (generated; do not edit)",
        "",
        NOTE,
        "",
        f"Inputs: {json.dumps(summary['inputs'], sort_keys=True)}",
        "",
        *_block("Full set", summary["all"]),
    ]
    if "fixture_window" in summary:
        out += _block("Fixture window (a subset of the same comparison)", summary["fixture_window"])
    out += ["## Examples of disagreements", ""]
    shown: Counter[str] = Counter()
    for row in rows:
        group = f"{row['kind']}/{row['category']}"
        if row["category"] == "agree" or shown[group] >= EXAMPLES_PER_CATEGORY:
            continue
        shown[group] += 1
        also = row["vep_terms_gap_or_modifier"]
        extra = f" (VEP also: `{also}`)" if also else ""
        out.append(
            f"- `{group}`: {row['variant']} in {row['feature']} "
            f"({row['gene'] or 'no gene name'}): csq `{row['csq_terms'] or '-'}`, "
            f"VEP `{row['vep_terms_mapped'] or '-'}`{extra}"
        )
    out.append("")
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare csq consequences with a VEP snapshot.")
    parser.add_argument("--annotated", type=Path, required=True, help="annotated.vcf.gz, full set")
    parser.add_argument("--snapshot", type=Path, required=True, help="the VEP snapshot folder")
    parser.add_argument("--out", type=Path, required=True, help="where the results go")
    parser.add_argument("--fixture-vcf", type=Path, help="the CI fixture VCF, for the subset")
    parser.add_argument("--fixture-annotated", type=Path, help="annotated.vcf.gz of a fixture run")
    arguments = parser.parse_args(argv)
    try:
        summary = run_comparison(
            arguments.annotated,
            arguments.snapshot,
            arguments.out,
            fixture_vcf=arguments.fixture_vcf,
            fixture_annotated=arguments.fixture_annotated,
        )
    except (PipelineError, OSError, KeyError, ValueError) as error:
        print(f"error: {error!s}", file=sys.stderr)
        return 1
    agree = summary["all"]["agreement"]["all_features"]["agree"]
    print(
        f"{summary['all']['variants']} variants; {agree['n']} of {agree['of']} features "
        f"where both tools give a term agree ({_pct(agree)}); results in {arguments.out}/"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
