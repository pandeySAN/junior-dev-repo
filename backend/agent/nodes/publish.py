from typing import Optional

import httpx

from agent.safety import build_commit_message, parse_repo_url
from agent.state import AgentState
from config import settings
from sandbox.executor import Git


class PublishNode:
    def __init__(self, state: AgentState, emit):
        self.state = state
        self.emit = emit

    async def run(self) -> bool:
        s = self.state
        s.current_node = "publish"
        term = []
        git = Git(s.repo_path, settings.github_token)

        msg = build_commit_message(s.issue["title"], s.issue_number)
        await git.run("add", "-A")
        code, out, err = await git.run("commit", "-m", msg)
        term.append(["d", f"$ git commit -m '{msg.splitlines()[0][:50]}'"])
        if code != 0:
            return await self._stop("Nothing to commit.", term, err or out)

        if not settings.github_token:
            term.append(["y", "no GITHUB_TOKEN: committed locally only, nothing was pushed"])
            await self.emit({
                "node": "publish", "kind": "ok",
                "text": f"Changes committed on branch {s.branch_name} in {s.repo_path}. Set GITHUB_TOKEN to push and open a PR.",
                "term_lines": term, "pr_url": "", **s.metrics(),
            })
            return True

        term.append(["d", f"$ git push origin {s.branch_name}"])
        code, _, err = await git.run("push", "--set-upstream", "origin", s.branch_name, auth=True, timeout=120)
        if code != 0:
            return await self._stop("Push failed, so no PR was opened.", term, err)
        term.append(["g", f"pushed branch {s.branch_name}"])

        pr_url, problem = await self._open_pr()
        if not pr_url:
            return await self._stop(f"Branch pushed, but the PR could not be opened: {problem}", term, "")
        s.pr_url = pr_url
        term.append(["g", f"PR opened{' (draft)' if s.draft_pr else ''}: {pr_url}"])
        await self.emit({
            "node": "publish", "kind": "ok",
            "text": "Opened a draft PR for human review." if s.draft_pr else "Opened PR with plan and test evidence.",
            "term_lines": term, "pr_url": pr_url, **s.metrics(),
        })
        return True

    async def _stop(self, text: str, term: list, detail: str) -> bool:
        s = self.state
        s.failed = True
        s.needs_human = True
        s.failure_reason = text
        term.append(["r", text])
        if detail:
            term.extend([["r", l] for l in detail.strip().splitlines()[-3:]])
        await self.emit({"node": "publish", "kind": "bad", "text": text, "term_lines": term, **s.metrics()})
        return False

    async def _open_pr(self):
        s = self.state
        owner, repo = parse_repo_url(s.repo_url)
        headers = {"Authorization": f"Bearer {settings.github_token}", "Accept": "application/vnd.github+json"}
        steps = "\n".join(f"- {x}" for x in s.plan.get("steps", []))
        tests = s.test_results
        notes = "\n".join(f"- {n}" for n in s.review_notes) or "- none"
        body = (
            f"Fixes #{s.issue_number}\n\n**Plan**\n{steps}\n\n"
            f"**Test evidence**\n- {tests.get('passed', 0)} passed, "
            f"{tests.get('failed', 0)} still failing (pre-existing), {len(s.baseline_failed)} failing before\n"
            f"- Iterations used: {s.iteration}\n\n**Reviewer notes**\n{notes}\n\n"
            f"*Opened by Junior Dev Agent. A human must review before merging.*"
        )
        payload = {
            "title": s.issue["title"][:200], "body": body, "head": s.branch_name,
            "base": s.default_branch, "draft": s.draft_pr,
        }
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(
                    f"https://api.github.com/repos/{owner}/{repo}/pulls", json=payload, headers=headers
                )
        except httpx.HTTPError as exc:
            return "", exc.__class__.__name__
        if resp.status_code in (200, 201):
            return resp.json().get("html_url", ""), ""
        return "", f"HTTP {resp.status_code}"
