#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../backend/sandbox"
docker build -t "${SANDBOX_IMAGE:-jda-sandbox:latest}" .
echo "Sandbox image ready."
