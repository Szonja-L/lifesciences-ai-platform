"""Cut the small reference that CI annotates the fixture with, from the downloaded one.

- GFF3: every gene that overlaps the window, with all of its transcripts, exons, CDS and
  UTR rows, plus the header and the chromosome row.
- FASTA: the whole chromosome at its real length, so coordinates do not change, with
  every base more than `--margin` outside those genes replaced by N. Runs of N compress
  to almost nothing, so the file stays small enough to commit.

The output is deterministic (gzip without a time stamp), so rerunning it on the same
download gives identical bytes. Research and education only.

    python pipelines/variant_annotation/workflow/scripts/make_reference_fixture.py \
      --fasta data/raw/reference/ensembl-116/Homo_sapiens.GRCh38.dna.chromosome.22.fa.gz \
      --gff data/raw/reference/ensembl-116/Homo_sapiens.GRCh38.116.chromosome.22.gff3.gz \
      --window chr22:30300000-30399999 --out-dir tests/fixtures/variants/reference
"""

import argparse
import gzip
import re
import sys
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

LINE_WIDTH = 60
_WINDOW = re.compile(r"^(?:chr)?([0-9XY]+):(\d+)-(\d+)$")


class FixtureError(Exception):
    """The inputs cannot produce a usable fixture."""


@dataclass(frozen=True)
class Window:
    chromosome: str  # Ensembl naming, without "chr"
    start: int
    end: int


@dataclass(frozen=True)
class GffSubset:
    lines: list[str]
    genes: list[str]
    start: int
    end: int


def parse_window(text: str) -> Window:
    match = _WINDOW.fullmatch(text)
    if match is None:
        raise FixtureError(f"window {text!r} is not like chr22:30300000-30399999")
    window = Window(match.group(1), int(match.group(2)), int(match.group(3)))
    if window.end < window.start:
        raise FixtureError("window end is before its start")
    return window


def _attributes(column: str) -> dict[str, str]:
    return dict(item.partition("=")[::2] for item in column.strip().split(";") if item)


def subset_gff(lines: Sequence[str], window: Window) -> GffSubset:
    """Genes overlapping the window, with every row that descends from them."""
    header: list[str] = []
    rows: list[tuple[str, list[str], str | None, list[str]]] = []
    for line in lines:
        if line.startswith("#"):
            if not rows and not line.startswith("###"):
                header.append(line)
            continue
        if not line.strip():
            continue
        fields = line.rstrip("\n").split("\t")
        if len(fields) != 9:
            raise FixtureError(f"GFF3 row does not have 9 columns: {line[:80]!r}")
        attributes = _attributes(fields[8])
        parents = [p for p in attributes.get("Parent", "").split(",") if p]
        rows.append((line, fields, attributes.get("ID"), parents))

    kept_ids: set[str] = set()
    genes: list[str] = []
    for _, fields, identifier, parents in rows:
        if identifier is None or parents or fields[2] == "chromosome":
            continue
        if (
            fields[0] == window.chromosome
            and int(fields[3]) <= window.end
            and int(fields[4]) >= window.start
        ):
            kept_ids.add(identifier)
            genes.append(_attributes(fields[8]).get("Name", identifier))
    if not kept_ids:
        raise FixtureError("no gene in the GFF3 overlaps the window")

    # Children follow their parents in Ensembl files, but do not rely on it.
    kept: list[bool] = [False] * len(rows)
    changed = True
    while changed:
        changed = False
        for number, (_, _, identifier, parents) in enumerate(rows):
            if kept[number]:
                continue
            if (identifier in kept_ids and not parents) or any(p in kept_ids for p in parents):
                kept[number] = True
                changed = True
                if identifier is not None:
                    kept_ids.add(identifier)

    chosen = [row for row, keep in zip(rows, kept, strict=True) if keep]
    start = min(int(fields[3]) for _, fields, _, _ in chosen)
    end = max(int(fields[4]) for _, fields, _, _ in chosen)
    chromosome_rows = [line for line, fields, _, _ in rows if fields[2] == "chromosome"]
    return GffSubset(
        lines=[*header, *chromosome_rows, *(line for line, _, _, _ in chosen)],
        genes=genes,
        start=start,
        end=end,
    )


def mask_fasta(text: str, keep_start: int, keep_end: int) -> str:
    """One-sequence FASTA with every base outside [keep_start, keep_end] (1-based) as N."""
    header, _, body = text.partition("\n")
    if not header.startswith(">") or ">" in body:
        raise FixtureError("the FASTA must hold exactly one sequence")
    sequence = body.replace("\n", "").replace("\r", "")
    if keep_start > len(sequence):
        raise FixtureError(f"genes start at {keep_start}, beyond the sequence")
    begin = max(keep_start, 1) - 1
    keep_end = min(keep_end, len(sequence))
    masked = "N" * begin + sequence[begin:keep_end] + "N" * (len(sequence) - keep_end)
    rows = (masked[i : i + LINE_WIDTH] for i in range(0, len(masked), LINE_WIDTH))
    return header + "\n" + "\n".join(rows) + "\n"


def _read_text(path: Path) -> str:
    try:
        if path.name.endswith(".gz"):
            with gzip.open(path, "rt", encoding="ascii") as handle:
                return handle.read()
        return path.read_text(encoding="ascii")
    except (OSError, EOFError, UnicodeDecodeError, zlib.error) as error:
        raise FixtureError(f"cannot read {path}: {error}") from error


def fixture_names(fasta: Path, gff: Path) -> tuple[str, str]:
    """`<name>.fixture.fa.gz` and `<name>.fixture.gff3` (plain text, readable in diffs)."""
    fasta_stem = fasta.name.removesuffix(".gz").removesuffix(".fa")
    gff_stem = gff.name.removesuffix(".gz").removesuffix(".gff3")
    return f"{fasta_stem}.fixture.fa.gz", f"{gff_stem}.fixture.gff3"


def make_fixture(
    fasta: Path, gff: Path, window: Window, margin: int, out_dir: Path
) -> tuple[Path, Path, GffSubset]:
    subset = subset_gff(_read_text(gff).splitlines(keepends=True), window)
    masked = mask_fasta(_read_text(fasta), subset.start - margin, subset.end + margin)
    fasta_name, gff_name = fixture_names(fasta, gff)
    out_dir.mkdir(parents=True, exist_ok=True)
    fasta_out, gff_out = out_dir / fasta_name, out_dir / gff_name
    fasta_out.write_bytes(gzip.compress(masked.encode("ascii"), compresslevel=9, mtime=0))
    with gff_out.open("w", encoding="ascii", newline="\n") as handle:
        handle.writelines(line if line.endswith("\n") else f"{line}\n" for line in subset.lines)
    return fasta_out, gff_out, subset


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Cut the CI reference fixture.")
    parser.add_argument("--fasta", type=Path, required=True, help="Ensembl chromosome .fa.gz")
    parser.add_argument("--gff", type=Path, required=True, help="Ensembl chromosome .gff3.gz")
    parser.add_argument("--window", required=True, help="e.g. chr22:30300000-30399999")
    parser.add_argument("--margin", type=int, default=1000, help="bases kept beyond the genes")
    parser.add_argument("--out-dir", type=Path, required=True)
    arguments = parser.parse_args(argv)
    try:
        if arguments.margin < 0:
            raise FixtureError("--margin must not be negative")
        fasta_out, gff_out, subset = make_fixture(
            arguments.fasta,
            arguments.gff,
            parse_window(arguments.window),
            arguments.margin,
            arguments.out_dir,
        )
    except (FixtureError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(
        f"genes: {', '.join(subset.genes)}\n"
        f"kept {subset.start - arguments.margin}-{subset.end + arguments.margin}; "
        f"{len(subset.lines)} GFF3 lines\n"
        f"wrote {fasta_out} ({fasta_out.stat().st_size} bytes) and {gff_out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
