from typing import Optional, Tuple

import httpx

from agent.safety import parse_repo_url
from agent.state import AgentState
from config import settings
from ml.issue_classifier import IssueClassifier
from ml.llm import LLMClient


class AnalyzeNode:
    def __init__(self, state: AgentState, emit):
        self.state = state
        self.emit = emit
        self.classifier = IssueClassifier()
        self.llm = LLMClient()

    async def _fail(self, text: str) -> bool:
        s = self.state
        s.failed = True
        s.failure_reason = text
        await self.emit({
            "node": "analyze", "kind": "bad", "text": text,
            "term_lines": [["r", text]], **s.metrics(),
        })
        return False

    async def run(self) -> bool:
        s = self.state
        s.current_node = "analyze"
        term = []

        try:
            owner, repo = parse_repo_url(s.repo_url)
        except ValueError as exc:
            return await self._fail(str(exc))

        term.append(["d", f"$ fetch issue #{s.issue_number} from {owner}/{repo}"])
        issue, error = await self._fetch_issue(owner, repo)
        if error:
            return await self._fail(error)

        s.issue = issue
        term.append(["g", f"fetched: {issue['title'][:60]}"])

        term.append(["d", "$ classify_issue --model tfidf_logreg"])
        issue_type, confidence = self.classifier.predict(issue["title"] + " " + issue["body"])
        s.issue_type = issue_type
        s.confidence = confidence
        term.append(["g", f"type={issue_type}  confidence={confidence:.2f}"])

        term.append(["d", "$ llm analyze --extract-acceptance-criteria"])
        analysis = await self.llm.analyze_issue(issue)
        s.acceptance_criteria = analysis.get("acceptance_criteria", [])
        s.total_tokens += analysis.get("tokens", 0)
        s.total_cost += analysis.get("cost", 0.0)

        criteria_str = "; ".join(s.acceptance_criteria[:3]) or "none extracted"
        text = f"Classified as {issue_type}. Acceptance: {criteria_str}. Confidence {confidence:.2f}."
        term.append(["g", f"criteria: {criteria_str[:80]}"])
        if confidence < 0.4:
            term.append(["y", "low classifier confidence: review the plan carefully before approving"])

        await self.emit({
            "node": "analyze", "kind": "ai", "text": text, "term_lines": term,
            "issue_title": issue["title"], **s.metrics(),
        })
        return True

    async def _fetch_issue(self, owner: str, repo: str) -> Tuple[Optional[dict], str]:
        headers = {"Accept": "application/vnd.github+json"}
        if settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"
        url = f"https://api.github.com/repos/{owner}/{repo}/issues/{self.state.issue_number}"
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            return None, f"Could not reach GitHub: {exc.__class__.__name__}"
        if resp.status_code == 404:
            return None, f"Issue #{self.state.issue_number} not found in {owner}/{repo} (or the token cannot see it)."
        if resp.status_code in (401, 403):
            return None, "GitHub refused the request (bad token or rate limit). Check GITHUB_TOKEN."
        if resp.status_code != 200:
            return None, f"GitHub returned HTTP {resp.status_code}."
        data = resp.json()
        if data.get("pull_request"):
            return None, f"#{self.state.issue_number} is a pull request, not an issue."
        if data.get("state") == "closed":
            return None, f"Issue #{self.state.issue_number} is already closed."
        return {
            "title": data.get("title", ""),
            "body": data.get("body", "") or "",
            "labels": [l["name"] for l in data.get("labels", [])],
            "url": data.get("html_url", ""),
        }, ""
