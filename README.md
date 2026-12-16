# hpl (Human-Patterned Language)

![hpl running in a terminal](docs/demo.svg)

A static linter and fixer for AI writing patterns. It flags the habits that make text read as machine-written (stock vocabulary, contrast reflexes, announced importance, sentences of uniform length) and the habits that lose a reader who was not in the room. Picture AI-generated meeting notes sent to someone who missed the meeting: they refer to "the March fix" as if everyone knows what it was, use acronyms nobody defined and name projects by internal code names. It runs offline with no LLM: regular expressions, spaCy part-of-speech tags, dependency parses and named entities, plus n-gram profiles measured from model output.

The rules come from the Human-Patterned Language (HPL) editing prompt in [nicojan/humanize-text-prompt](https://github.com/nicojan/humanize-text-prompt/blob/main/PROMPT.md). What can be checked mechanically is checked here. What needs judgment goes into a trimmed prompt that `hpl prompt` writes for an LLM.

## Install

```bash
git clone https://github.com/lorenzovarese/hpl.git
cd hpl
./INSTALL.sh            # creates .venv, installs hpl and the spaCy English model, runs the tests
source .venv/bin/activate
```

By hand:

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python -m spacy download en_core_web_sm
```

Python 3.10 or later.

## Quick start

```bash
hpl lint examples/ai_draft.md
```

```
ai_draft.md:3:93  warn   D8   meta label: self-describing meta frame  «This guide walks»
ai_draft.md:3:129 warn   B1   flagged verb: 'leverage'  «leverage»  [fix: 'use']
ai_draft.md:5:35  error  D11  pivotal-role padding  «plays a pivotal role in»
ai_draft.md:5:96  error  C1   copula flip: 'is not X. is Y.' (2 copula flips in this text)  «It's not about raw hardware.»
ai_draft.md:5:150 error  D3   importance flag  «This matters»
...
23 findings: 9 error, 13 warn, 1 info; 9 safe fixes
closest model profiles: gemini-2-5-pro (117.4), claude-opus-4-6 (86.6), gpt41 (86.4); using gemini-2-5-pro
```

```bash
hpl fix examples/ai_draft.md --diff          # show the deterministic fixes
hpl prompt examples/ai_draft.md --fix-first  # LLM prompt for what is left
hpl lint examples/report/report.md --genre report
```

The second example is a short engineering note with its own `examples/report/.hpl.yaml`. This note triggers every reader rule:

- a date used as a name
- code names in prose
- an undefined acronym
- a project symbol written the wrong way round
- bold lead-ins
- a caption with no direction words

[`examples/README.md`](examples/README.md) shows the full output for both files, with each finding marked in the text, a table of findings and the safe fixes as a diff.

## Commands

| Command | What it does |
|---|---|
| `hpl lint FILE` | Report findings with line, column, rule, excerpt and a fix or suggestion. Exits with status 1 on an error-level finding, so it works in CI and pre-commit hooks. `--json` for machine output, `--min-severity warn` to hide advice. |
| `hpl fix FILE` | Apply the fixes with confidence 0.8 or more. `--all` applies the rest, `--diff` shows them, `-o` or `-i` writes them. Exits with status 1 when error-level findings are left after the fixes. |
| `hpl prompt FILE` | Build an LLM prompt that covers only the rules that fired, then asks for one paragraph pass over habits the linter cannot see reliably (a lone "Enter X." line, a stock heading, a rhetorical question, a trailing ", -ing" clause, a punchy last line). `--fix-first` applies the safe fixes before. `--strict` leaves out the paragraph pass. |
| `hpl detect FILE` | Rank the model profiles by tell density. |
| `hpl rules` | List every rule with its advice. |

The `lint`, `fix` and `prompt` commands take these options:

- `--genre general|fiction|product|academic|resume|report`
- `--profile auto|none|<slug>`
- `--no-calibrate`

Input can be plain text or Markdown, Quarto included. hpl never lints or changes these parts of the input:

- code
- quotes
- tables
- YAML front matter
- `:::` fences
- TeX math

Inline HTML tags and comments are skipped and never changed, and the text between tags is linted.

## Rules

About 81 rules in eight families. `hpl rules` prints them all.

| Family | Examples |
|---|---|
| B vocabulary | delve, leverage, robust, tapestry, "It is important to note that", empty intensifiers, uniform hedging |
| C contrast | copula flips ("It's not X. It's Y."), inline contrast pairs, "not just X but Y", the "rather than" reflex |
| D frames | "This matters because", "When it comes to", "Let's break this down", "This guide walks you through", signposted conclusions, stock headings ("Closing Thoughts"), a lone "Enter X." paragraph, "You might wonder why", a short punchy pair closing the text |
| E syntax | trailing significance participles (", underscoring...") and trailing clauses with a vague object (", powering everything from X to Y"), "serves as", "is able to", em-dashes, staged colons, stock transitions |
| F tone | vague authority ("Research shows"), metaphorical "carry", brochure puffery, chatbot residue, grand claims ("one of the most significant shifts in human history") |
| G document | repeated section closers and openers, narrow sentence-length spread |
| P model tells | n-grams a specific model uses far more than humans, from the profiles below |
| R reader | date labels, code names, terms used before they are defined, project notation, bold lead-ins, dense captions, templated paragraphs |

Fixes never touch names, numbers, dates, quotes, code or math. One instance of a reflex is reported as info and a second as an error, because a single "It's not X. It's Y." can be a real correction.

### Reader rules and `.hpl.yaml`

The R rules check that someone who was not there can follow the text.

| Rule | Flags |
|---|---|
| R1 | A date used as a name ("the 03-14 build", "since 2026-05-02"). Footnotes, reference lists, source notes and timestamps may carry dates. |
| R2 | snake_case, camelCase and identifiers with digits used as words, non-English words shown as code elsewhere, and code names from the project glossary. |
| R3 | The first use of an acronym, glossary term or symbol with no definition at or before it. |
| R4 | Project notation inside `$...$`: forbidden forms and reserved symbols. Math is never changed automatically. |
| R5 | A bold phrase opening a paragraph or list item. |
| R6 | A figure caption full of formulas and undefined terms, or one that describes a process with no direction words. |
| R7 | Most paragraphs share one shape. |

`--genre report` raises R1 to R6 by one severity level. When any rule from R1 to R4 fires, `hpl prompt` also asks the LLM to define every term before its first use. Report and academic texts with a reader finding get one more request, as does any text where R6 fires. Each design gets a letter and a small input -> trained part -> output diagram, and the results reuse those letters. R5 and R7 add nothing to the prompt beyond their own advice.

Project settings live in `.hpl.yaml`. hpl looks for it in the folder of the linted file and then in each parent folder. The search stops at the repository root (the folder that holds `.git`) and never reads the home folder or any folder above it. Each entry under `allow` is a regular expression that must match the whole word. R2 never flags a word one of them matches, unless the word is also listed under `code_names`. hpl stops with exit status 2 when the file has a wrong shape or an invalid regular expression, and the message names the file and the key.

```yaml
glossary:
  code_names:                  # R2, a replacement is offered as a low-confidence fix
    fastpath: the cached renderer
    nbins: null                # flag only
  terms: [p95, cold start, warm pool]   # R3
  symbols: [k]                 # R3, symbols inside math
  known_acronyms: [CDN]        # R3, never flagged
  allow: ['[A-GPR]\d{1,2}', spaCy]   # R2, words that look like code but read fine
notation:                      # R4
  - forbid: 'T\(n,\s*k\)'
    use: 'T(k,n)'
reserved:                      # R4
  - symbol: '\lambda'
    means: the arrival rate
    conflicts: ['\\lambda\s*=\s*\(']
```

## How it works

| Layer | Used for |
|---|---|
| Regex (`data/patterns.yaml`) | Fixed phrases and frames |
| Lemma and part of speech (`data/lexicon.yaml`) | Vocabulary swaps that keep inflection ("delved" becomes "dug"), with exceptions for terms of art ("robust estimator") |
| Dependency parse (`syntax.py`, word lists in `data/wordlists.yaml`) | Contrast constructions, copula dodges, trailing participles, em-dash repair |
| Named entities | Protect names, numbers and dates, and tell a factual correction from the contrast reflex |
| Document counts (`discourse.py`) | Budgets, runs, repeated closers, hedge density, sentence-length spread |
| Reader checks (`reader.py`, `config.py`) | R rules and project settings |
| Profiles (`data/profiles/*.json`) | Per-model n-gram tells, matched in one pass with a spaCy PhraseMatcher |
| Calibration (`data/calibration.json`) | Severity weights per model |

The rules' vocabulary is data and their logic is Python. The regex rows, the lexicon and the word lists the parse rules look words up in are YAML files under `src/hpl/data`. Each file says at the top what its fields mean. `ruledata.py` checks them with pydantic when they load. hpl stops with the file name and line number when it finds an unknown rule, a regex that does not compile, a misspelt field or a duplicate word.

`HPL_SPACY_MODEL=en_core_web_trf` switches to the transformer parser. It runs about three times slower and changed few results in testing.

## Model profiles and calibration

Twenty-one profiles ship with the package. Ten come from Graphite's paired articles: about 10,000 topics, each written by a human before November 2022 and rewritten by GPT-4.1, GPT-5, GPT-5.6 Sol, GPT-6 Astra, Claude Opus 4, 4.6, 5 and 5.5, and Gemini 2.5 Pro and 3.1 Pro. Eleven come from DACTYL (GPT-4o, Claude 3.5, Gemini 1.5, Llama 3.x, Mistral, DeepSeek-V3).

Every rule was run over 300 Graphite topics. A rule that a model uses much more often than humans do counts as evidence for that model. With a profile selected, `hpl lint` raises those rules from info to warn and lowers the rules that model uses less than humans do. Ratios for Claude Opus 5.5 against the human articles:

| Rule | Opus 5.5 vs human |
|---|---|
| D8 self-describing meta frame ("this guide walks you through") | 25x |
| D3 importance flag ("this matters because") | 16x |
| C10 "rather than" contrasts | 7x |
| F6 metaphorical "carry" | 5.5x |
| C6 inline contrast pair, C1 copula flip | about 4x |
| G3 narrow sentence-length spread | 4x |
| B1/B2 classic vocabulary (delve, robust) | below 1x |
| E10 em-dashes | below 1x |

Vocabulary and em-dash rules mostly catch older models. Current models give themselves away through discourse frames and contrasts.

In `auto` mode `hpl lint` uses the closest Graphite profile. When the second closest scores within 20% of it, the tells of both are reported, and the summary line names both. Without this, fixing the tells of one model could just hand the text to the next one and surface tells that were there from the start.

## Accuracy and limits

- Attribution is a hint. On 1,000 held-out Graphite topics the profiles name the exact model 64% of the time and the family 80% (chance is 10%). On held-out DACTYL text they reach 24% and 35%. Short texts are much harder.
- Rule precision is 86% on 260 hand-labelled findings from human and Opus 5.5 articles. The rules were tuned on those labels, so treat it as an upper bound. The weakest rules are B3, C1, F2 and F9 (literal senses such as "desert landscapes").
- On technical notes some rules stay noisy: em-dashes in heading separators, contrasts that correct a fact, three-item lists in bibliographies.
- R2 and R3 fire about twice per 1,000 words on scraped web text (usernames, brand acronyms).
- The Graphite human articles have no blank lines, so hpl reads each one as a single paragraph. The paragraph rules D2 and D19 were checked by turning every line break into a paragraph break in all corpora. On that check, short lone lines in general turned out more common in human text than in model text, so D19 reports only the "Enter X." and "Meet X." form. The rules added for issue 7 (D18 to D20, F14) are not in the hand-labelled precision sample yet.
- The Graphite human baseline predates 2023. Both datasets are English only.
- A clean report covers only the mechanical part of the HPL prompt. Uneven development, concrete agents and caveats or open questions kept from the source need a human or an LLM.

## Credits and licences

The code is under the Apache License 2.0 (see `LICENSE` and `NOTICE`).

The rules are based on the HPL editing prompt by the humanize-text-prompt contributors, MIT. https://github.com/nicojan/humanize-text-prompt/blob/main/PROMPT.md

The derived measurements in `src/hpl/data/` come from:

- Graphite, "AI Tells" (2026), CC BY 4.0. https://graphite.io/five-percent/research/ai-tells
- DACTYL (Thorat et al., 2025), MIT. https://huggingface.co/datasets/ShantanuT01/DACTYL

No article text ships with the package. To rebuild from the raw data, download both datasets into `data/raw/` and run:

```bash
pip install -e ".[build]"
python -I scripts/build_profiles.py data/raw            # profiles (Graphite: 4 topics in 5, the rest held out)
python -I scripts/calibrate.py data/raw 300             # rule rates per 1,000 words, human vs each model
python -I scripts/eval_graphite_holdout.py data/raw 1000
python -I scripts/eval_detect.py data/raw 200
python -I scripts/precision.py data/raw                 # labels in data/labels/precision.jsonl (URL and offsets only)
```

## Development

```bash
pip install -e ".[dev]"
pre-commit install          # runs the checks below on every commit
python -I -m pytest -q tests
ruff check . && ruff format --check .
```

The pre-commit hooks fix trailing whitespace, end-of-file newlines and line endings, check `.yaml`, `.toml` and `.json` files, block merge-conflict markers and files over 1 MB, then run `ruff check --fix` and `ruff format`. `pre-commit run --all-files` runs them on the whole repository.

GitHub Actions (`.github/workflows/ci.yml`) runs on every push to `main` and on every pull request into `main`. One job runs `ruff check` and `ruff format --check`. The other runs pytest on Python 3.10 to 3.14.

`python -I scripts/make_demo.py` rebuilds the terminal demo at the top of this page and `python -I scripts/make_examples.py` rebuilds `examples/README.md`, both from the current output.
