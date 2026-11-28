# Sandbox image for running untrusted repository tests.
# Build with: bash scripts/build_sandbox.sh
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends git nodejs npm ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir pytest pytest-timeout
# No secrets, no docker socket, no network by default (set at `docker run`).
WORKDIR /workspace
