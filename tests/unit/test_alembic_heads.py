"""The migration history must stay one straight line (no database needed)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_alembic_has_exactly_one_head() -> None:
    """Two tasks that both take the next number would leave two heads; fail early and say so."""
    scripts = ScriptDirectory.from_config(Config(str(REPO_ROOT / "alembic.ini")))

    heads = scripts.get_heads()

    assert len(heads) == 1, (
        f"Alembic has {len(heads)} heads: {sorted(heads)}. Give the newer migration the next "
        "number after main's head and set its down_revision to that head."
    )


def test_every_migration_is_reachable_from_the_head() -> None:
    scripts = ScriptDirectory.from_config(Config(str(REPO_ROOT / "alembic.ini")))

    reachable = {revision.revision for revision in scripts.walk_revisions()}
    on_disk = {
        path.name.split("_")[0] for path in (REPO_ROOT / "migrations/versions").glob("0*.py")
    }

    assert reachable == on_disk
