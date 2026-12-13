# Tax code search

Drafting faults in tax law: places where a tax law, as published, is wrong or unusable. A reference to a repealed or missing
provision, two language versions that say different things, a table that contradicts its own rule, a local ordinance that
conflicts with the act it must follow. Every issue quotes the law's own words and names its official source.

This repository holds the list of tax laws searched, the detectors, and every finding with its checks. It is updated once a day.

The formal model of the US Internal Revenue Code, with machine-checked certificates for the confirmed drafting faults, is in [global-law/lean-proofs/tax/archive/us-code/TaxCode](https://github.com/lexifina/global-law/tree/main/lean-proofs/tax/archive/us-code/TaxCode).

Licence: [CC0 1.0 Universal](LICENSE). The contents are dedicated to the public domain.

## Related repositories

Three repositories share one set of formal tax models and one source of law.

| Repository | What it holds |
|---|---|
| [lean-tax-models](https://github.com/lexifina/lean-tax-models) | Lean 4 models of 202 tax systems and their shared kernel |
| [tax-calculator-search](https://github.com/lexifina/tax-calculator-search) | official tax calculators run against those models, and the calculator mistakes found |
| **tax-code-search** (this repository) | drafting faults in the text of tax laws |

The laws searched come from [Global law](https://github.com/lexifina/global-law).

## Contents

| Folder | What it holds |
|---|---|
| `laws/` | The list of tax laws. `INVENTORY.json`: every `lexifina/<country>-law` repository and the tax-relevant acts found in each. `acts.tsv`: one row per identified tax law, with its source and whether its text has been fetched and parsed. `jurisdictions.tsv`, `coverage.json`: totals per jurisdiction. `fetched/<repo>.json`: the repository commit and the acts fetched from it, which pins the exact text read. `build/`: the scripts that built the inventory. |
| `detectors/` | The detectors (`xref.py`, `defs.py` and the others listed below), one pattern file per language (`patterns/`), the shared library (`draftlib.py`), clustering (`cluster.py`), evidence packs (`pack.py`), the quote checker (`ledger_verify.py`), the fetch script (`fetch_corpus_full.py`) and the run scripts. |
| `findings/` | `issues.jsonl`: the final list, one issue per line. `candidates/<detector>.jsonl`: raw detector output, one file per detector. `patterns.jsonl`, `queue.tsv`: candidates grouped into patterns. `verdicts/<detector>.jsonl`: the first ruling on each pattern or direct finding. `second_checks/<reviewer>.jsonl`: the independent re-check of each finding. `quote_checks.jsonl`: the latest check of whether each quote was found word for word in the official text. `effects/`: money-effect assessments. |

Counts as of 2026-12-05 (UTC), written by the export:

| What | Count |
|---|---|
| Issues (`findings/issues.jsonl`) | 18,644 |
| &nbsp;&nbsp;confirmed | 8,650 |
| &nbsp;&nbsp;second-checked | 7,527 |
| &nbsp;&nbsp;raw | 250 |
| &nbsp;&nbsp;withdrawn | 2,217 |
| Jurisdictions with at least one issue | 449 |
| Law repositories inventoried (`laws/INVENTORY.json`) | 777 |
| &nbsp;&nbsp;with at least one tax-relevant act | 434 |
| Tax laws listed (`laws/acts.tsv`) | 65,418 |
| Jurisdictions listed (`laws/jurisdictions.tsv`) | 202 |
| Repositories whose texts were fetched (`laws/fetched/`) | 434 |
| Detector candidates (`findings/candidates/`) | 25,215 |
| Patterns (`findings/patterns.jsonl`) | 5,726 |
| First rulings (`findings/verdicts/`) | 25,267 |
| Second-check records (`findings/second_checks/`) | 18,409 |
| Quote checks, latest per issue (`findings/quote_checks.jsonl`) | 16,871 |
| Money-effect assessments (`findings/effects/assessments.jsonl`) | 1,424 |

Candidates per detector: `amend` 14, `bands` 19, `collide` 96, `defs` 1,102, `lang` 14, `marginal` 769, `numbers` 22, `referred` 2, `repealcite` 612, `search_cliffs` 323, `xref` 22,242.

Open faults by family, kind and basis (the awesome-formal-law STANDARDS shape, from the site build of 2026-12-04): [findings/summary.json](findings/summary.json).

## Status of an issue

- **raw**: found, not yet re-checked.
- **second-checked**: an independent second review agrees it is a fault. The quoted passages have been looked for in the
  official text and not yet all been matched word for word (the page could not be fetched, or the wording differs).
- **confirmed**: second-checked, and every quoted passage was found word for word in the official text.
- **withdrawn**: a check disagreed; kept for the record, not counted.

A status is set by the registry from the checks on record. The quote check runs on its own schedule, so a `raw` or
`withdrawn` issue can carry a quote check that passed: the words are in the law, but the reading of them was not
second-checked, or was rejected.

## The issue record

`findings/issues.jsonl` holds one JSON object per line, sorted by `id`. Every record has every field; a missing value is `null`.

| Field | Meaning |
|---|---|
| `id` | Stable identifier (see the key below). |
| `status` | `raw`, `second-checked`, `confirmed` or `withdrawn`. |
| `jurisdiction` | Code of the jurisdiction as used by the law repositories: a two-letter country code, with a subdivision where the law is subnational (`US-OH`, `AR-B`, `CH-BS`). The United Kingdom is `UK`. |
| `locality` | City, county or other local body, as text, when the law is local. |
| `law`, `provision` | The act and the provision at fault. |
| `title`, `consequence` | One-line statement of the fault, and what follows from it. |
| `issue_type` | Class of fault where one was recorded (`repealed-reference`, `dead-reference`, `language-mismatch`, ...). |
| `detector`, `pattern` | The detector that found it (`deepread` is direct reading of the source) and the pattern id, which links to `findings/patterns.jsonl` and `findings/verdicts/`. |
| `in_force` | The period for which the provision is in force, as stated by the reviewer. |
| `money_usd_year` | Yearly money effect in US dollars where a single figure was given, else `null`. `money_note` holds the reviewer's text when it was not a single figure. |
| `evidence` | List of `{quote, url, date}`: the law's own words, the official source, and the date of the text. |
| `quote_check` | `{passed, checked_utc, quotes_checked, quotes_found, unreachable}`: the latest word-for-word check of the quotes against the official text. `passed` is true when every quote checked was found. |
| `first_review` | `{reviewer, reason}`: the first ruling and its reasons. |
| `second_checks` | List of `{reviewer, verdict, verdict_now, reason, quote, official_url, checked_utc}`. `verdict` is `agree`, `different` (a fault, but narrower or other than first stated) or `disagree`. |
| `second_check_unreliable` | True when a second check on record was later found unreliable and is not relied on. |
| `history` | List of `{when, what}`: each change of status and the check behind it. |
| `first_seen`, `last_changed` | Dates. |
| `withdrawn_reason` | Why a withdrawn issue was withdrawn, where a reason was written. |
| `aliases` | Earlier ids of the same issue. |

Reviewers are named by neutral ids (`R001`, `R002`, ...); the same id is the same reviewer in every file.
Copies of official pages saved for a check are not in this repository; a text that names one says "a saved copy", and
the official address is in the `url` fields. "Model" in the data means the reference tax calculator: a separate program that computes
tax from the law, used by some detectors to find figures that do not follow from the text.

### Key to id prefixes

| Prefix | Meaning |
|---|---|
| `DR-<jurisdiction>-<n>` | Found by this search: a detector pattern ruled a fault, or a direct reading of the official source. |
| `TX<n>-<country>-<topic>-<n>` | Found in a review of one country's tax statutes, batch `<n>`. `CONTROL` and `REVIEW` ids are control and re-review items of those batches. |
| `HS-`, `C-`, `SE-` | Carried over from earlier review rounds, checked again here. |
| `co-`, `ca-`, `ar-`, `cl-` (lower case) | Carried over from earlier single-country reviews (Colombia, Canada, Argentina, Chile). |

## Detectors

Run from a clone with only the public law repositories as input:

| Script | Finds |
|---|---|
| `xref.py` | A reference to a provision that is absent from the act, or repealed. |
| `defs.py` | A term defined and never used, or used in quotes and never defined. |
| `repealcite.py` | A live provision that cites a provision the act itself shows as repealed (`--sources corpus`). |
| `collide.py` | Two amendments that change the same provision on the same day. Needs a clone with history at `laws/git/<repo>.git`. |
| `noise2.py` | Filter applied to `xref` and `defs` output: known parsing artefacts. |
| `cluster.py` | Groups candidates into patterns and ranks them (`patterns.jsonl`, `queue.tsv`). |

Need inputs that are not in this repository:

| Script | Missing input |
|---|---|
| `bands.py`, `numbers.py` | The source of the reference tax calculator (rate tables and figures compared with the statute text). |
| `marginal.py`, `marginal_wide.py`, `wide_pack.py`, `search_cliffs.py` | The reference tax calculator itself, and an exchange-rate file. |
| `lang.py` | Held copies of official texts in two languages. |
| `amend.py` | Texts of amending acts fetched from official gazettes. |
| `coverage/run_li.py`, `coverage/li_unsplit.py`, `coverage/li_convert.py`, `coverage/build_coverage.py` | An index of held official texts outside the law repositories. |
| `ledger_verify.py` | The same index and a page-fetch helper. Its results are in `findings/quote_checks.jsonl`. |
| `pack.py`, `verify.py` | Run for text patterns once the detectors have run; the sections that quote the reference tax calculator need its source. |

## How to reproduce

The scripts need Python 3, git, curl and a POSIX shell. They resolve every path from the repository root: set `TCS_ROOT`
to use another root, `TCS_TMP` for scratch space (default `.work/tmp`), `TCS_FLOOR_GB` for the free-disk floor (default 5).
The scripts here are copies of the working scripts with four changes: paths resolve inside the clone, the detectors sit
in one folder, a missing unpublished input list is read as empty in the inventory scripts, and `cluster.py` starts
without an earlier `queue.tsv`. Working files are written inside the clone (`laws/raw/`, `detectors/corpus/`, `detectors/candidates/` and so on) and are
ignored by git; the published results in `findings/` are not overwritten.

1. **List the tax laws.** `laws/build/fetch_manifests.sh` downloads each law repository's manifest (the repositories are
   named in `laws/repos_branch.tsv`). `laws/build/ccmap.py` writes `repo_codes.json`, `laws/build/inventory.py` reads the
   manifests, `laws/build/shallow.sh` and `laws/build/nonstd.py` read the repositories that have no standard manifest, and
   `laws/build/invout.py` writes `INVENTORY.json`. Tax relevance is a multilingual keyword match (`laws/build/taxkw.py`).
2. **Fetch the texts.** `detectors/fetch_corpus_full.py --per-repo 1000000 --cap-mb 4000` clones each public repository at depth 1
   and checks out every listed tax act (`--repos a,b` for a few). To read exactly the text of an earlier run, check out the
   commit recorded in `laws/fetched/<repo>.json`.
3. **Run the detectors.** `detectors/run_full.sh` fetches, runs `xref.py` and `defs.py` over every fetched act, groups the
   candidates into patterns (`cluster.py`); its last line, the coverage table, needs inputs not in this repository.
   `run_all.sh` runs every detector, including those that need such inputs. This step is deterministic: the same texts
   give the same output.
4. **Rule on each pattern.** `pack.py <rank>` writes a short evidence pack for a pattern. A reviewer rules on it: fault, intended,
   artefact of parsing, or an error in the reference tax calculator. Rulings are in `findings/verdicts/`.
5. **Direct reading.** Reviewers also read official sources directly, mainly local ordinances against the act they must follow.
   Their findings are in `findings/verdicts/deepread.jsonl`; each is re-checked independently (`findings/second_checks/`).
6. **Check the quotes.** `ledger_verify.py` looks for each quoted passage, word for word, in the official text.

Steps 1 to 3 are scripts and repeat exactly. Steps 4 and 5 are judgement: repeating them gives similar, not identical,
findings, so the recorded rulings and checks in `findings/` are the record. Step 6 is a script whose inputs are only
partly published.

## Limits

- A detector needs a pattern file for the language of the law; laws in other languages are fetched but not parsed.
- The tax test is a keyword match: it includes local fee and social-security acts and can miss tax law filed under other headings.
- Counts by country follow where reviewers have looked hardest, not how faulty a country's law is.
- The law texts themselves are not stored here; they are in the public `lexifina/<country>-law` repositories.
- Some texts in the findings were cut at a fixed length when they were recorded and end mid-sentence.
