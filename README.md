# Tax code search

Drafting faults in tax law: places where a tax law, as published, is wrong or unusable. A reference to a repealed or missing
provision, two language versions that say different things, a table that contradicts its own rule, a local ordinance that
conflicts with the act it must follow. Every issue quotes the law's own words and names its official source.

This repository holds the list of tax laws searched, the detectors, and every finding with its checks. It is updated hourly.

## Contents

| Folder | What it holds |
|---|---|
| `laws/` | The list of tax laws. `INVENTORY.json`: every `lexifina/<country>-law` repository and the tax-relevant acts found in each. `acts.tsv`: one row per identified tax law, with its source and whether its text has been fetched and parsed. `jurisdictions.tsv`, `coverage.json`: totals per jurisdiction. `fetched/<repo>.json`: the repository commit and the acts fetched from it, which pins the exact text read. `build/`: the scripts that built the inventory. |
| `detectors/` | The detectors (`detectors/*.py`), one pattern file per language (`patterns/`), the shared library (`draftlib.py`), clustering (`cluster.py`), evidence packs (`pack.py`), the quote checker (`ledger_verify.py`), the fetch script (`fetch_corpus_full.py`) and the run scripts. |
| `findings/` | `issues.jsonl`: the final list, one issue per line, with status, quote, official source and check history. `candidates/`: raw detector output. `patterns.jsonl`, `queue.tsv`: candidates grouped into patterns. `verdicts/`: the first ruling on each pattern or direct finding. `second_checks/`: the independent re-check of each finding. `quote_checks.jsonl`: whether each quote was found word for word in the official text. `effects/`: money-effect assessments. |

## Status of an issue

- **raw**: found, not yet re-checked.
- **second-checked**: an independent second review agrees it is a fault.
- **confirmed**: second-checked, and every quoted passage was found word for word in the official text.
- **withdrawn**: a check disagreed; kept for the record, not counted.

## How to reproduce

1. **List the tax laws.** `laws/build/fetch_manifests.sh` downloads each law repository's manifest; `laws/build/inventory.py`
   writes `INVENTORY.json`. Tax relevance is a multilingual keyword match (`laws/build/taxkw.py`).
2. **Fetch the texts.** `detectors/fetch_corpus_full.py --per-repo 1000000 --cap-mb 4000` clones each public repository at depth 1
   and checks out every listed tax act. To read exactly the text of an earlier run, check out the commit recorded in
   `laws/fetched/<repo>.json`.
3. **Run the detectors.** `detectors/run_full.sh` runs the cross-reference and definitions detectors over every fetched act,
   groups the candidates into patterns (`cluster.py`) and rebuilds the coverage table. `run_all.sh` runs every detector.
   This step uses no reviewer and gives the same output for the same texts.
4. **Rule on each pattern.** `pack.py <rank>` writes a short evidence pack for a pattern. A reviewer rules on it: fault, intended,
   artefact of parsing, or an error in a tax model. Rulings are in `findings/verdicts/`.
5. **Direct reading.** Reviewers also read official sources directly, mainly local ordinances against the act they must follow.
   Their findings are in `findings/verdicts/deepread.jsonl`; each is re-checked independently (`findings/second_checks/`).
6. **Check the quotes.** `ledger_verify.py` looks for each quoted passage, word for word, in the official text.

Steps 1 to 3 and 6 are scripts and repeat exactly. Steps 4 and 5 are judgement: repeating them gives similar, not identical,
findings, so the recorded rulings and checks in `findings/` are the record.

## Limits

- A detector needs a pattern file for the language of the law; laws in other languages are fetched but not parsed.
- The tax test is a keyword match: it includes local fee and social-security acts and can miss tax law filed under other headings.
- Counts by country follow where reviewers have looked hardest, not how faulty a country's law is.
- The law texts themselves are not stored here; they are in the public `lexifina/<country>-law` repositories.
