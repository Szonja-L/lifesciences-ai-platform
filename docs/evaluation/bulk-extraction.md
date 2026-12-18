# Bulk extraction: Opus 5.5 and Haiku 5.5 over the 45 corpus papers (task 2.6)

Generated 2026-12-17 by `scripts/extract_bulk.py report`. All costs are at batch prices (50 % of standard; prices read 2026-12-17). No accuracy is computed here: that is task 2.7.

**Test papers:** this report shows counts, stop reasons, costs and verified / unverified totals only, so that labelling stays independent of model output (`evaluation/papers/GUIDE.md`, rule 2).

- Prompt: `paper_record@v1`, SHA-256 `ff2865d8f94a817d9403e7b38524d8132ef75d2a8fcf228a49433e680af1e9ff`
- Evidence check: `v1-whitespace`
- `evaluation/papers/split.csv` SHA-256 (CRLF read as LF): `5d442b04bca5872de92de1ec4c033f053a0a97f3202ce0229d3abaea05e0935b`
- Papers: 45 (15 development, 30 test)

## Records and failures

| Model | Papers | Records stored | Failed | Not run | Items verified | Items unverified |
|---|---|---|---|---|---|---|
| `claude-opus-5-5` | 45 | 45 | 0 | 0 | 1,379 | 43 |
| `claude-haiku-5-5` | 45 | 45 | 0 | 0 | 959 | 257 |

## Cost, tokens and time per model

| Model | Papers costed | Total USD | Mean USD / paper | Min | Max | Input tokens | Output tokens | Batch time (per batch, not per paper) |
|---|---|---|---|---|---|---|---|---|
| `claude-opus-5-5` | 45 | 4.0176 | 0.08928 | 0.06568 | 0.15157 | 1,528,964 | 95,966 | 542 s over 4 batch(es) |
| `claude-haiku-5-5` | 45 | 0.1007 | 0.00224 | 0.00161 | 0.00368 | 1,528,964 | 96,997 | 94 s over 1 batch(es) |

## Batches

| Batch | Model | Requests | Status | Anthropic counts | Created to ended |
|---|---|---|---|---|---|
| 1 | `claude-haiku-5-5` | 45 | ended | succeeded 45 | 94 s |
| 2 | `claude-opus-5-5` | 12 | ended | succeeded 12 | 150 s |
| 3 | `claude-opus-5-5` | 12 | ended | succeeded 12 | 148 s |
| 4 | `claude-opus-5-5` | 12 | ended | succeeded 12 | 154 s |
| 5 | `claude-opus-5-5` | 9 | ended | succeeded 9 | 91 s |

## Per paper (counts only)

| Paper | Set | Model | Status | stop_reason | Input tok | Output tok | Cost USD | Verified | Unverified | Unknown fields |
|---|---|---|---|---|---|---|---|---|---|---|
| PMC10602607 | development | `claude-haiku-5-5` | stored | end_turn | 36,623 | 2,264 | 0.00240 | 29 | 8 | 0 |
| PMC10798372 | development | `claude-haiku-5-5` | stored | end_turn | 31,370 | 2,534 | 0.00220 | 36 | 4 | 1 |
| PMC10804481 | development | `claude-haiku-5-5` | stored | end_turn | 50,944 | 4,522 | 0.00368 | 27 | 5 | 0 |
| PMC11060595 | development | `claude-haiku-5-5` | stored | end_turn | 26,775 | 1,806 | 0.00179 | 17 | 2 | 0 |
| PMC11197248 | development | `claude-haiku-5-5` | stored | end_turn | 27,278 | 2,251 | 0.00193 | 17 | 12 | 0 |
| PMC11303546 | development | `claude-haiku-5-5` | stored | end_turn | 30,810 | 2,697 | 0.00222 | 40 | 10 | 0 |
| PMC11967112 | development | `claude-haiku-5-5` | stored | end_turn | 29,821 | 1,669 | 0.00191 | 22 | 4 | 1 |
| PMC12005169 | development | `claude-haiku-5-5` | stored | end_turn | 39,274 | 2,113 | 0.00249 | 23 | 9 | 0 |
| PMC12297487 | development | `claude-haiku-5-5` | stored | end_turn | 32,771 | 2,210 | 0.00219 | 26 | 6 | 0 |
| PMC7726157 | development | `claude-haiku-5-5` | stored | end_turn | 24,820 | 2,948 | 0.00198 | 13 | 7 | 1 |
| PMC8324835 | development | `claude-haiku-5-5` | stored | end_turn | 26,480 | 1,631 | 0.00173 | 15 | 3 | 0 |
| PMC8644234 | development | `claude-haiku-5-5` | stored | end_turn | 59,041 | 2,089 | 0.00347 | 17 | 15 | 0 |
| PMC9833042 | development | `claude-haiku-5-5` | stored | end_turn | 31,463 | 1,474 | 0.00194 | 12 | 4 | 1 |
| PMC9883528 | development | `claude-haiku-5-5` | stored | end_turn | 29,952 | 1,984 | 0.00199 | 21 | 10 | 0 |
| PMC9940876 | development | `claude-haiku-5-5` | stored | end_turn | 33,667 | 2,164 | 0.00222 | 22 | 8 | 0 |
| PMC10030860 | test | `claude-haiku-5-5` | stored | end_turn | 41,115 | 2,763 | 0.00275 | 43 | 9 | withheld |
| PMC10192301 | test | `claude-haiku-5-5` | stored | end_turn | 25,666 | 1,982 | 0.00178 | 21 | 5 | withheld |
| PMC10283294 | test | `claude-haiku-5-5` | stored | end_turn | 28,908 | 6,356 | 0.00303 | 29 | 1 | withheld |
| PMC10318540 | test | `claude-haiku-5-5` | stored | end_turn | 33,701 | 1,210 | 0.00199 | 10 | 4 | withheld |
| PMC10401618 | test | `claude-haiku-5-5` | stored | end_turn | 40,445 | 1,422 | 0.00238 | 6 | 12 | withheld |
| PMC10517189 | test | `claude-haiku-5-5` | stored | end_turn | 41,323 | 1,860 | 0.00253 | 19 | 5 | withheld |
| PMC10532004 | test | `claude-haiku-5-5` | stored | end_turn | 22,970 | 2,042 | 0.00166 | 28 | 1 | withheld |
| PMC10624928 | test | `claude-haiku-5-5` | stored | end_turn | 42,501 | 1,660 | 0.00254 | 20 | 6 | withheld |
| PMC10663110 | test | `claude-haiku-5-5` | stored | end_turn | 33,854 | 1,819 | 0.00215 | 11 | 9 | withheld |
| PMC10664615 | test | `claude-haiku-5-5` | stored | end_turn | 29,787 | 1,799 | 0.00194 | 20 | 7 | withheld |
| PMC11026429 | test | `claude-haiku-5-5` | stored | end_turn | 32,952 | 2,566 | 0.00229 | 19 | 15 | withheld |
| PMC11324428 | test | `claude-haiku-5-5` | stored | end_turn | 25,825 | 1,268 | 0.00161 | 13 | 2 | withheld |
| PMC11606317 | test | `claude-haiku-5-5` | stored | end_turn | 27,964 | 3,626 | 0.00230 | 18 | 2 | withheld |
| PMC11663609 | test | `claude-haiku-5-5` | stored | end_turn | 61,433 | 2,078 | 0.00359 | 27 | 4 | withheld |
| PMC11797065 | test | `claude-haiku-5-5` | stored | end_turn | 27,674 | 1,793 | 0.00183 | 23 | 3 | withheld |
| PMC12122422 | test | `claude-haiku-5-5` | stored | end_turn | 45,720 | 3,293 | 0.00311 | 27 | 25 | withheld |
| PMC12347161 | test | `claude-haiku-5-5` | stored | end_turn | 26,843 | 1,313 | 0.00167 | 12 | 3 | withheld |
| PMC12370657 | test | `claude-haiku-5-5` | stored | end_turn | 32,467 | 1,991 | 0.00212 | 26 | 1 | withheld |
| PMC12415061 | test | `claude-haiku-5-5` | stored | end_turn | 28,704 | 1,602 | 0.00184 | 16 | 1 | withheld |
| PMC12612271 | test | `claude-haiku-5-5` | stored | end_turn | 25,982 | 1,383 | 0.00164 | 23 | 1 | withheld |
| PMC12664188 | test | `claude-haiku-5-5` | stored | end_turn | 27,162 | 2,413 | 0.00196 | 28 | 8 | withheld |
| PMC12732786 | test | `claude-haiku-5-5` | stored | end_turn | 30,270 | 1,946 | 0.00200 | 28 | 0 | withheld |
| PMC12746750 | test | `claude-haiku-5-5` | stored | end_turn | 41,186 | 1,960 | 0.00255 | 27 | 0 | withheld |
| PMC8231710 | test | `claude-haiku-5-5` | stored | end_turn | 35,595 | 2,410 | 0.00238 | 23 | 5 | withheld |
| PMC8382614 | test | `claude-haiku-5-5` | stored | end_turn | 46,416 | 1,734 | 0.00275 | 16 | 5 | withheld |
| PMC8722152 | test | `claude-haiku-5-5` | stored | end_turn | 29,848 | 1,845 | 0.00195 | 18 | 4 | withheld |
| PMC8780929 | test | `claude-haiku-5-5` | stored | end_turn | 25,676 | 1,356 | 0.00162 | 17 | 0 | withheld |
| PMC8828814 | test | `claude-haiku-5-5` | stored | end_turn | 31,685 | 1,817 | 0.00204 | 19 | 4 | withheld |
| PMC8905225 | test | `claude-haiku-5-5` | stored | end_turn | 28,471 | 1,667 | 0.00184 | 16 | 4 | withheld |
| PMC8921224 | test | `claude-haiku-5-5` | stored | end_turn | 45,732 | 1,667 | 0.00270 | 19 | 4 | withheld |
| PMC10602607 | development | `claude-opus-5-5` | stored | end_turn | 36,623 | 2,855 | 0.10180 | 48 | 0 | 0 |
| PMC10798372 | development | `claude-opus-5-5` | stored | end_turn | 31,370 | 2,330 | 0.08604 | 42 | 0 | 1 |
| PMC10804481 | development | `claude-opus-5-5` | stored | end_turn | 50,944 | 2,311 | 0.12500 | 38 | 0 | 0 |
| PMC11060595 | development | `claude-opus-5-5` | stored | end_turn | 26,775 | 1,559 | 0.06914 | 20 | 1 | 0 |
| PMC11197248 | development | `claude-opus-5-5` | stored | end_turn | 27,278 | 2,413 | 0.07869 | 24 | 7 | 0 |
| PMC11303546 | development | `claude-opus-5-5` | stored | end_turn | 30,810 | 2,874 | 0.09036 | 49 | 5 | 0 |
| PMC11967112 | development | `claude-opus-5-5` | stored | end_turn | 29,821 | 2,007 | 0.07971 | 29 | 0 | 1 |
| PMC12005169 | development | `claude-opus-5-5` | stored | end_turn | 39,274 | 2,519 | 0.10374 | 37 | 0 | 0 |
| PMC12297487 | development | `claude-opus-5-5` | stored | end_turn | 32,771 | 2,492 | 0.09046 | 37 | 2 | 0 |
| PMC7726157 | development | `claude-opus-5-5` | stored | end_turn | 24,820 | 1,979 | 0.06943 | 25 | 0 | 1 |
| PMC8324835 | development | `claude-opus-5-5` | stored | end_turn | 26,480 | 1,842 | 0.07138 | 22 | 0 | 0 |
| PMC8644234 | development | `claude-opus-5-5` | stored | end_turn | 59,041 | 2,017 | 0.13825 | 25 | 8 | 0 |
| PMC9833042 | development | `claude-opus-5-5` | stored | end_turn | 31,463 | 1,540 | 0.07833 | 18 | 0 | 1 |
| PMC9883528 | development | `claude-opus-5-5` | stored | end_turn | 29,952 | 2,994 | 0.08984 | 45 | 2 | 0 |
| PMC9940876 | development | `claude-opus-5-5` | stored | end_turn | 33,667 | 2,252 | 0.08985 | 34 | 0 | 0 |
| PMC10030860 | test | `claude-opus-5-5` | stored | end_turn | 41,115 | 3,515 | 0.11738 | 68 | 1 | withheld |
| PMC10192301 | test | `claude-opus-5-5` | stored | end_turn | 25,666 | 1,962 | 0.07095 | 28 | 0 | withheld |
| PMC10283294 | test | `claude-opus-5-5` | stored | end_turn | 28,908 | 2,485 | 0.08267 | 34 | 2 | withheld |
| PMC10318540 | test | `claude-opus-5-5` | stored | end_turn | 33,701 | 1,683 | 0.08423 | 19 | 0 | withheld |
| PMC10401618 | test | `claude-opus-5-5` | stored | end_turn | 40,445 | 1,644 | 0.09733 | 12 | 9 | withheld |
| PMC10517189 | test | `claude-opus-5-5` | stored | end_turn | 41,323 | 2,014 | 0.10279 | 25 | 0 | withheld |
| PMC10532004 | test | `claude-opus-5-5` | stored | end_turn | 22,970 | 2,215 | 0.06809 | 30 | 0 | withheld |
| PMC10624928 | test | `claude-opus-5-5` | stored | end_turn | 42,501 | 2,056 | 0.10556 | 29 | 0 | withheld |
| PMC10663110 | test | `claude-opus-5-5` | stored | end_turn | 33,854 | 1,947 | 0.08718 | 29 | 1 | withheld |
| PMC10664615 | test | `claude-opus-5-5` | stored | end_turn | 29,787 | 2,084 | 0.08041 | 30 | 0 | withheld |
| PMC11026429 | test | `claude-opus-5-5` | stored | end_turn | 32,952 | 2,715 | 0.09305 | 42 | 0 | withheld |
| PMC11324428 | test | `claude-opus-5-5` | stored | end_turn | 25,825 | 1,403 | 0.06568 | 18 | 0 | withheld |
| PMC11606317 | test | `claude-opus-5-5` | stored | end_turn | 27,964 | 1,759 | 0.07352 | 23 | 0 | withheld |
| PMC11663609 | test | `claude-opus-5-5` | stored | end_turn | 61,433 | 2,870 | 0.15157 | 43 | 0 | withheld |
| PMC11797065 | test | `claude-opus-5-5` | stored | end_turn | 27,674 | 2,171 | 0.07706 | 33 | 0 | withheld |
| PMC12122422 | test | `claude-opus-5-5` | stored | end_turn | 45,720 | 2,718 | 0.11862 | 54 | 0 | withheld |
| PMC12347161 | test | `claude-opus-5-5` | stored | end_turn | 26,843 | 1,470 | 0.06839 | 18 | 0 | withheld |
| PMC12370657 | test | `claude-opus-5-5` | stored | end_turn | 32,467 | 2,127 | 0.08620 | 32 | 0 | withheld |
| PMC12415061 | test | `claude-opus-5-5` | stored | end_turn | 28,704 | 1,580 | 0.07321 | 18 | 0 | withheld |
| PMC12612271 | test | `claude-opus-5-5` | stored | end_turn | 25,982 | 1,657 | 0.06853 | 26 | 0 | withheld |
| PMC12664188 | test | `claude-opus-5-5` | stored | end_turn | 27,162 | 2,961 | 0.08393 | 43 | 0 | withheld |
| PMC12732786 | test | `claude-opus-5-5` | stored | end_turn | 30,270 | 2,250 | 0.08304 | 33 | 0 | withheld |
| PMC12746750 | test | `claude-opus-5-5` | stored | end_turn | 41,186 | 2,090 | 0.10327 | 33 | 0 | withheld |
| PMC8231710 | test | `claude-opus-5-5` | stored | end_turn | 35,595 | 1,955 | 0.09074 | 31 | 0 | withheld |
| PMC8382614 | test | `claude-opus-5-5` | stored | end_turn | 46,416 | 1,725 | 0.11008 | 17 | 5 | withheld |
| PMC8722152 | test | `claude-opus-5-5` | stored | end_turn | 29,848 | 1,852 | 0.07822 | 24 | 0 | withheld |
| PMC8780929 | test | `claude-opus-5-5` | stored | end_turn | 25,676 | 1,489 | 0.06624 | 18 | 0 | withheld |
| PMC8828814 | test | `claude-opus-5-5` | stored | end_turn | 31,685 | 2,053 | 0.08390 | 24 | 0 | withheld |
| PMC8905225 | test | `claude-opus-5-5` | stored | end_turn | 28,471 | 1,720 | 0.07414 | 22 | 0 | withheld |
| PMC8921224 | test | `claude-opus-5-5` | stored | end_turn | 45,732 | 1,812 | 0.10958 | 30 | 0 | withheld |
