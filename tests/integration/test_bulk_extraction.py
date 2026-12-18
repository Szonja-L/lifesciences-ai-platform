"""Bulk extraction end to end: FakeClaudeAPI batch endpoints, real SDK code, real PostgreSQL.

Synthetic papers only, written straight into the tables. No network, no key. The report
tests put a distinctive string into every paper's record and check which ones can reach
the text: none from a test paper (evaluation/papers/GUIDE.md, rule 2).
"""

import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import Connection, func, select
from sqlalchemy.orm import Session, sessionmaker

from lifesciences_platform.common.config import Settings
from lifesciences_platform.common.llm import BatchItem, LLMClient, load_prompt
from lifesciences_platform.common.llm.fake_api import (
    FakeBatch,
    FakeBatchOutcome,
    FakeClaudeAPI,
    FakeReply,
)
from lifesciences_platform.common.llm.models import LLMCall
from lifesciences_platform.documents.extraction.bulk import (
    DEVELOPMENT,
    TEST,
    BulkError,
    Paper,
    chunks,
    collect_open,
    committed_usd,
    load_papers,
    plan_model,
    read_split,
    run_model,
    split_sha256,
)
from lifesciences_platform.documents.extraction.bulk_cli import main as bulk_main
from lifesciences_platform.documents.extraction.bulk_report import (
    development_records,
    format_development_records,
    gather,
    render,
)
from lifesciences_platform.documents.extraction.extract import PROMPT_NAME, PROMPT_VERSION
from lifesciences_platform.documents.extraction.models import PaperRecordRow
from lifesciences_platform.documents.models import Document, DocumentPage
from lifesciences_platform.documents.schema import PaperRecord

pytestmark = pytest.mark.db

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
PROMPT = load_prompt(PROMPT_NAME, PROMPT_VERSION)
OPUS = "claude-opus-5-5"
HAIKU = "claude-haiku-5-5"
REPO_ROOT = Path(__file__).resolve().parents[2]

# pmcid -> set. Sorted order is the order papers are batched in.
SPLIT = {
    "PMC0000001": DEVELOPMENT,
    "PMC0000002": TEST,
    "PMC0000003": TEST,
    "PMC0000004": DEVELOPMENT,
    "PMC0000005": TEST,
}


def sentinel(pmcid: str) -> str:
    return f"SENTINEL-{SPLIT.get(pmcid, 'x').upper()}-{pmcid}"


def page_one(pmcid: str) -> str:
    return f"Title {sentinel(pmcid)} for {pmcid}"


def answer(pmcid: str) -> str:
    unknown = {"status": "unknown", "items": []}
    quote = f"Title {sentinel(pmcid)}"
    record = {
        "title": {
            "status": "found",
            "items": [{"value": f"Title {sentinel(pmcid)}", "page": 1, "evidence": quote}],
        },
        **{
            name: unknown
            for name in (
                "authors",
                "year",
                "organisms",
                "techniques",
                "data_accessions",
                "key_findings",
            )
        },
    }
    return json.dumps(record)


def good(pmcid: str) -> FakeBatchOutcome:
    return FakeBatchOutcome(reply=FakeReply(text=answer(pmcid), input_tokens=30_000))


@pytest.fixture
def sessions(db_connection: Connection) -> sessionmaker[Session]:
    return sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


@pytest.fixture
def session(sessions: sessionmaker[Session]) -> Iterator[Session]:
    with sessions() as db_session:
        yield db_session


@pytest.fixture
def api() -> FakeClaudeAPI:
    return FakeClaudeAPI()


@pytest.fixture
def papers(sessions: sessionmaker[Session], session: Session) -> list[Paper]:
    for pmcid in SPLIT:
        pages = [page_one(pmcid), f"Second page of {pmcid}"]
        session.add(
            Document(
                source="corpus",
                pmcid=pmcid,
                filename=f"{pmcid}.pdf",
                sha256=hashlib.sha256(pmcid.encode()).hexdigest(),
                size_bytes=1000,
                page_count=2,
                status="ingested",
                extractor="test",
                pages=[
                    DocumentPage(page_number=n, text=t, char_count=len(t))
                    for n, t in enumerate(pages, start=1)
                ],
            )
        )
    session.commit()
    loaded, problems = load_papers(sessions, SPLIT)
    assert problems == []
    return loaded


def make_client(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, **overrides: object
) -> LLMClient:
    values: dict[str, object] = {
        "anthropic_api_key": SecretStr("sk-ant-test-not-a-real-key"),
        "llm_monthly_budget_eur": 10.0,
        "llm_eur_per_usd": 0.9,
        "llm_default_model": OPUS,
        "llm_comparison_model": HAIKU,
    }
    values.update(overrides)
    return LLMClient(
        Settings(**values),  # type: ignore[arg-type]
        sessions,
        http_client=api.http_client(),
        clock=lambda: NOW,
    )


def script_all_good(api: FakeClaudeAPI, papers: list[Paper], size: int) -> None:
    for chunk in chunks(papers, size):
        api.script_batch(FakeBatch(outcomes=[good(p.pmcid) for p in chunk], polls_before_end=0))


def run(client: LLMClient, sessions: sessionmaker[Session], papers: list[Paper], **kw: object):  # type: ignore[no-untyped-def]
    return run_model(
        client,
        sessions,
        papers,
        prompt=PROMPT,
        model=OPUS,
        poll_seconds=0,
        sleep=lambda _: None,
        say=lambda _: None,
        **kw,  # type: ignore[arg-type]
    )


def stored(session: Session) -> list[PaperRecordRow]:
    session.expire_all()
    return list(session.scalars(select(PaperRecordRow).order_by(PaperRecordRow.id)))


# ------------------------------------------------------------------ the split


def test_the_committed_split_is_30_test_and_15_development() -> None:
    split = read_split(REPO_ROOT / "evaluation/papers/split.csv")

    assert len(split) == 45
    assert sum(v == TEST for v in split.values()) == 30
    assert sum(v == DEVELOPMENT for v in split.values()) == 15
    for forced in ("PMC9833042", "PMC9883528", "PMC10804481"):
        assert split[forced] == DEVELOPMENT


def test_split_hash_reads_crlf_as_lf(tmp_path: Path) -> None:
    lf = tmp_path / "lf.csv"
    crlf = tmp_path / "crlf.csv"
    lf.write_bytes(b"pmcid,topic,set,forced\nPMC1,x,test,no\n")
    crlf.write_bytes(b"pmcid,topic,set,forced\r\nPMC1,x,test,no\r\n")

    assert split_sha256(lf) == split_sha256(crlf)


def test_read_split_refuses_an_unknown_set_and_a_repeated_paper(tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("pmcid,topic,set,forced\nPMC1,x,validation,no\n", encoding="utf-8")
    twice = tmp_path / "twice.csv"
    twice.write_text("pmcid,topic,set,forced\nPMC1,x,test,no\nPMC1,x,test,no\n", encoding="utf-8")

    with pytest.raises(BulkError, match="not development or test"):
        read_split(bad)
    with pytest.raises(BulkError, match="twice"):
        read_split(twice)


# ------------------------------------------------------------------ plan and run


def test_plan_counts_new_calls_and_cache_hits_without_calling_or_reserving(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)

    plan = plan_model(client, sessions, papers, prompt=PROMPT, model=OPUS, batch_size=2)

    assert (plan.papers, plan.already_stored, plan.cache_hits, plan.new_requests) == (5, 0, 0, 5)
    assert [b.papers for b in plan.batches] == [2, 2, 1]
    assert plan.worst_case_usd > plan.largest_batch_usd > 0
    assert plan.expected_usd > 0
    assert api.requests == []
    assert session.scalar(select(func.count()).select_from(LLMCall)) == 0


def test_run_submits_batches_in_turn_and_stores_records_through_the_evidence_check(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)
    script_all_good(api, papers, 2)

    summary = run(client, sessions, papers, batch_size=2)

    assert (summary.stored, summary.failures, summary.stopped_because) == (5, [], None)
    assert len(summary.batches) == 3
    rows = stored(session)
    assert len(rows) == 5
    assert all(row.model == OPUS and row.prompt_version == "v1" for row in rows)
    assert all((row.verified_items, row.unverified_items) == (1, 0) for row in rows)
    assert all(row.llm_call_id == row.source_llm_call_id for row in rows)  # fresh calls
    # Three sequential batches of 2, 2 and 1 requests, none sent before the one before ended.
    assert [len(r["requests"]) for r in api.requests if "requests" in r] == [2, 2, 1]


def test_a_second_run_does_nothing_for_papers_that_already_have_a_record(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)
    script_all_good(api, papers, 5)
    run(client, sessions, papers, batch_size=5)
    requests_before = len(api.requests)

    again = run(client, sessions, papers, batch_size=5)

    assert again.stored == 0 and again.batches == []
    assert len(api.requests) == requests_before
    assert len(stored(session)) == 5


def test_one_failed_request_keeps_the_other_records(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)
    outcomes = [good(p.pmcid) for p in papers]
    outcomes[1] = FakeBatchOutcome("errored", FakeReply(error_type="overloaded_error"))
    outcomes[3] = FakeBatchOutcome("expired")
    api.script_batch(FakeBatch(outcomes=outcomes, polls_before_end=0, result_order=[4, 3, 2, 1, 0]))

    summary = run(client, sessions, papers, batch_size=5)

    assert summary.stored == 3
    assert sorted((pmcid, status) for pmcid, status, _ in summary.failures) == [
        ("PMC0000002", "failed"),
        ("PMC0000004", "expired"),
    ]
    assert {row.document_id for row in stored(session)} == {
        p.document_id for p in papers if p.pmcid in ("PMC0000001", "PMC0000003", "PMC0000005")
    }


def test_a_truncated_answer_is_listed_with_its_stop_reason(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper]
) -> None:
    client = make_client(sessions, api)
    outcomes = [good(p.pmcid) for p in papers]
    outcomes[2] = FakeBatchOutcome(reply=FakeReply(text="{", stop_reason="max_tokens"))
    api.script_batch(FakeBatch(outcomes=outcomes, polls_before_end=0))

    summary = run(client, sessions, papers, batch_size=5)

    assert summary.failures == [("PMC0000003", "truncated", "max_tokens")]
    assert summary.stored == 4


def test_cache_hits_are_stored_without_a_request(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)
    first = papers[0]
    api.script(FakeReply(text=answer(first.pmcid)))
    client.parse(
        prompt=PROMPT, document_text=first.text, output_model=PaperRecord, model=OPUS
    )  # an earlier, ordinary call: its answer is in the cache
    api.script_batch(FakeBatch(outcomes=[good(p.pmcid) for p in papers[1:]], polls_before_end=0))

    summary = run(client, sessions, papers, batch_size=5)

    assert (summary.stored, summary.cache_hits) == (5, 1)
    sent = [r for r in api.requests if "requests" in r]
    assert len(sent[0]["requests"]) == 4  # the cached paper was left out
    cached_row = next(r for r in stored(session) if r.document_id == first.document_id)
    assert cached_row.llm_call_id != cached_row.source_llm_call_id  # a cache_hit row


def test_the_spend_gate_stops_before_submitting_and_says_why(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)

    summary = run(client, sessions, papers, batch_size=2, spend_limit_usd=Decimal("0.01"))

    assert summary.stopped_because is not None and "spend gate" in summary.stopped_because
    assert api.requests == [] and stored(session) == []
    assert session.scalar(select(func.count()).select_from(LLMCall)) == 0


def test_the_gate_counts_what_earlier_batches_really_cost(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper]
) -> None:
    client = make_client(sessions, api)
    script_all_good(api, papers, 2)
    one = plan_model(client, sessions, papers, prompt=PROMPT, model=OPUS, batch_size=2)
    # Room for the first batch's worst case, but not for another on top of its real cost.
    limit = one.batches[0].worst_case_usd + Decimal("0.001")

    summary = run(client, sessions, papers, batch_size=2, spend_limit_usd=limit)

    assert len(summary.batches) == 1
    assert summary.stopped_because is not None and "batch 2" in summary.stopped_because
    assert committed_usd(sessions) < limit  # real cost replaced the reservation


def test_a_budget_refusal_books_and_sends_nothing(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    from lifesciences_platform.common.llm import BudgetExceededError

    client = make_client(sessions, api, llm_monthly_budget_eur=0.05)

    with pytest.raises(BudgetExceededError):
        run(client, sessions, papers, batch_size=5)

    assert api.requests == []
    assert session.scalar(select(func.count()).select_from(LLMCall)) == 0


def test_a_run_refuses_to_start_while_a_batch_is_waiting_to_be_collected(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper]
) -> None:
    client = make_client(sessions, api)
    api.script_batch(FakeBatch(outcomes=[good(papers[0].pmcid)], polls_before_end=3))
    client.submit_batch(
        prompt=PROMPT, items=[BatchItem(papers[0].pmcid, papers[0].text)], output_model=PaperRecord
    )

    with pytest.raises(BulkError, match="collect them first"):
        run(client, sessions, papers, batch_size=5)


def test_collect_open_finishes_a_batch_whose_session_ended(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    earlier = make_client(sessions, api)
    api.script_batch(
        FakeBatch(
            outcomes=[good(p.pmcid) for p in papers],
            polls_before_end=1,
            result_order=[3, 1, 4, 0, 2],
        )
    )
    earlier.submit_batch(
        prompt=PROMPT,
        items=[BatchItem(p.pmcid, p.text) for p in papers],
        output_model=PaperRecord,
    )
    del earlier

    later = make_client(sessions, api)
    first = collect_open(later, sessions, papers, prompt=PROMPT, model=OPUS, say=lambda _: None)
    assert first.stopped_because == "a batch is still running" and first.stored == 0

    second = collect_open(later, sessions, papers, prompt=PROMPT, model=OPUS, say=lambda _: None)

    assert (second.stored, second.failures) == (5, [])
    for row in stored(session):
        paper = next(p for p in papers if p.document_id == row.document_id)
        assert sentinel(paper.pmcid) in row.record["title"]["items"][0]["value"]  # right record
    assert later.open_batches() == []


# ------------------------------------------------------------------ what the report may show


def test_the_report_never_carries_test_paper_content(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)
    script_all_good(api, papers, 5)
    run(client, sessions, papers, batch_size=5)

    data = gather(
        session, papers, [OPUS], PROMPT, split_sha256(REPO_ROOT / "evaluation/papers/split.csv")
    )
    text = render(data, generated_on=date(2026, 12, 17))

    for pmcid, which in SPLIT.items():
        assert sentinel(pmcid) not in text  # not even a development paper's content
        assert pmcid in text
        line = next(ln for ln in text.splitlines() if ln.startswith(f"| {pmcid} "))
        if which == TEST:
            assert line.endswith("| withheld |")  # not even the unknown-field count
            assert "| 1 | 0 |" in line  # verified / unverified totals are shown
    assert "SENTINEL" not in text
    assert "evaluation/papers/GUIDE.md" in text


def test_development_contents_come_only_from_development_papers(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)
    script_all_good(api, papers, 5)
    run(client, sessions, papers, batch_size=5)

    shown = format_development_records(development_records(session, papers, OPUS))

    assert sentinel("PMC0000001") in shown and sentinel("PMC0000004") in shown
    for test_pmcid in ("PMC0000002", "PMC0000003", "PMC0000005"):
        assert sentinel(test_pmcid) not in shown and test_pmcid not in shown


def test_report_shows_cost_tokens_batch_time_and_failures(
    sessions: sessionmaker[Session], api: FakeClaudeAPI, papers: list[Paper], session: Session
) -> None:
    client = make_client(sessions, api)
    outcomes = [good(p.pmcid) for p in papers]
    outcomes[1] = FakeBatchOutcome("expired")
    api.script_batch(FakeBatch(outcomes=outcomes, polls_before_end=0))
    run(client, sessions, papers, batch_size=5)

    data = gather(session, papers, [OPUS, HAIKU], PROMPT, "0" * 64)
    text = render(data, generated_on=date(2026, 12, 17))

    # 30,000 input and 500 output tokens at Opus batch prices = 0.065 USD per paper.
    assert "0.06500" in text
    assert "1,230 s over 1 batch(es)" in text or "1230 s over 1 batch(es)" in text
    assert "Failures" in text and "expired" in text
    assert "| `claude-haiku-5-5` | 5 | 0 | 0 | 5 |" in text  # not run, not failed


# ------------------------------------------------------------------ command line guards


def test_run_without_live_refuses_before_touching_the_database(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert bulk_main(["run", "--arm", "default"]) == 2
    assert "--live" in capsys.readouterr().err
    assert bulk_main(["run", "--live"]) == 2  # no --arm
