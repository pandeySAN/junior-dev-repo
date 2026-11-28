#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q
cp -n .env.example .env 2>/dev/null || true
echo ""
echo "Running classifier training..."
python3 -m ml.training.train_classifier
echo ""
echo "Setup complete. Edit backend/.env then run:"
echo "  cd backend && source .venv/bin/activate && uvicorn main:app --reload"
