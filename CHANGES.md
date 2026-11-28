# Review and changes (v2)

## Problems found in v1

| Severity | Problem | Fix |
|---|---|---|
| Critical | Repo URL and issue title were interpolated into shell strings (`git clone ... {url}`, `git commit -m "{title}"`), so a crafted issue title or URL could run commands on the server | All git calls use argument lists; repo URLs must match `https://github.com/owner/repo` |
| Critical | "Sandbox" was a host subprocess with the server's full environment, while the UI claimed "docker, no network" | Real Docker sandbox (no network, caps dropped, read-only root, CPU/mem/PID limits); refuses to run if Docker is missing; local mode needs explicit opt-in; env scrubbed |
| Critical | LLM-supplied file paths were joined unchecked (`../../` could overwrite files outside the repo) | `safe_join` blocks traversal and symlink escapes; protected-path list; no edits that remove assertions or add skips to existing tests |
| High | No authentication, CORS `*`, anyone could start runs and spend your API credit | Optional `API_KEY` for REST and WebSocket, restricted CORS, input validation, concurrency cap |
| High | After the last iteration the agent still reviewed and opened a PR even if tests were failing | Run now ends as `needs_human` with no PR |
| High | GitHub token embedded in the clone URL (stored in `.git/config`, echoed in logs) | Token sent as an HTTP header only |
| High | Failed issue fetch silently continued with a fake placeholder issue | Run fails with a clear reason (not found, closed, is a PR, rate limited) |
| High | `ml/llm.py` used a backslash inside an f-string expression: a SyntaxError on Python below 3.12 (your venv was 3.9) | Rewritten |
| Medium | Terminal log claimed things that never ran (`ctags`, "callers", "semgrep: 0 findings" even if semgrep was missing) | Log only reflects real actions; missing tools are reported as skipped |
| Medium | Review diff missed newly created files; review verdict was ignored; unparseable review defaulted to confidence 0.85 | Stages all files first; concerns or low confidence open a draft PR; unparseable review gives 0.0 |
| Medium | Collection errors and timeouts could be counted as "passing" | Strict pass rules (see `evaluate_results`) |
| Medium | Budgets shown in the UI were never enforced; unapproved runs waited forever; temp clones never deleted; per-run state leaked | Hard token, cost, time, diff-size limits; approval timeout; cleanup |
| Medium | Debug patches were not counted in the scope check; base branch hard-coded to `main`; push failure still tried a PR | Fixed |
| Low | Retired default model; `gitpython` unused; trainer ignored configured paths; `.env`, `.venv` (261 MB, macOS binaries) and `agent.db` were in the zip | Updated, removed, `.gitignore` added |

## New

- Test runner detection (pytest, npm, go, cargo) and dependency install in the sandbox
- Secret scan on every diff, prompt-injection wrapping, draft PRs for risky changes
- WebSocket auto-reconnect with resync, API key prompt, new `needs_human` and `interrupted` statuses
- 39 automated tests (`cd backend && python -m pytest`)

## Not done / needs your input

- The Docker path is unit-tested (command construction, fallbacks) but I had no Docker daemon here, so run `scripts/build_sandbox.sh` and one real issue yourself.
- No end-to-end run against a real LLM (no API key available to me).
- Suggested next: reproduction-first mode, durable job queue, true call-graph navigation, a clarification step for low-confidence issues.
