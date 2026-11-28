#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../backend"
source .venv/bin/activate 2>/dev/null || true
python3 -m ml.training.train_classifier
