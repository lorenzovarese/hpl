#!/usr/bin/env bash
# Install hpl into a local virtual environment and check that it works.
# Usage: ./INSTALL.sh [python]    (default python3, needs 3.10 or later)
set -euo pipefail

PY="${1:-python3}"
cd "$(dirname "$0")"

"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "hpl needs Python 3.10 or later")'

echo "Creating .venv with $PY"
"$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip

echo "Installing hpl"
.venv/bin/python -m pip install --quiet -e ".[test]"

echo "Downloading the spaCy English model"
.venv/bin/python -m spacy download en_core_web_sm

echo "Running the tests"
.venv/bin/python -I -m pytest -q tests

echo
echo "Done. Try:"
echo "  source .venv/bin/activate"
echo "  hpl lint examples/ai_draft.md"
echo "  hpl lint examples/report/report.md --genre report"
