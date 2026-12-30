import json
import os
import asyncio
from typing import Dict, List, Tuple
from agent.safety import UNTRUSTED_NOTICE, wrap_untrusted
from config import settings


class LLMClient:
    def __init__(self):
        self.provider = settings.llm_provider

    async def _complete(self, messages: List[Dict], system: str = "") -> Tuple[str, int, float]:
        if self.provider == "anthropic":
            return await self._anthropic(messages, system)
        elif self.provider == "ollama":
            return await self._ollama(messages, system)
        else:
            return await self._openai(messages, system)

    async def _openai(self, messages: List[Dict], system: str) -> Tuple[str, int, float]:
        from openai import AsyncOpenAI

        if not settings.openai_api_key or settings.openai_api_key == "sk-...":
            raise RuntimeError("OPENAI_API_KEY is not configured in backend/.env")

        # The OpenAI SDK retries transient connection errors, rate limits,
        # timeouts, and server errors (including HTTP 503) automatically.
        client = AsyncOpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url or None,
            timeout=90.0,
            max_retries=5,
        )

        all_messages = []
        if system:
            all_messages.append({"role": "system", "content": system})
        all_messages.extend(messages)

        try:
            # Allow time for the SDK's retries while still bounding the request.
            resp = await asyncio.wait_for(
                client.chat.completions.create(
                    model=settings.openai_model,
                    messages=all_messages,
                    temperature=0.2,
                    max_tokens=4096,
                ),
                timeout=300.0,
            )
        except asyncio.TimeoutError as exc:
            raise RuntimeError(
                f"LLM request timed out after 300 seconds "
                f"(provider={self.provider}, model={settings.openai_model})."
            ) from exc
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            status_text = f", HTTP {status}" if status is not None else ""
            raise RuntimeError(
                f"LLM request failed{status_text} "
                f"(provider={self.provider}, model={settings.openai_model}): "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        finally:
            await client.close()

        content = resp.choices[0].message.content or ""
        tokens = resp.usage.total_tokens if resp.usage else 0
        cost = _openai_cost(settings.openai_model, resp.usage)
        return content, tokens, cost

    async def _anthropic(self, messages: List[Dict], system: str) -> Tuple[str, int, float]:
        import anthropic
        if not settings.anthropic_api_key or settings.anthropic_api_key.endswith("..."):
            raise RuntimeError("ANTHROPIC_API_KEY is not configured in backend/.env")
        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, timeout=300.0)
        resp = await asyncio.wait_for(
            client.messages.create(
                model=settings.anthropic_model,
                max_tokens=16000,
                system=system or "You are a senior software engineer.",
                messages=messages,
            ),
            timeout=300.0,
        )
        content = "".join(b.text for b in resp.content if b.type == "text")
        tokens = resp.usage.input_tokens + resp.usage.output_tokens
        cost = _anthropic_cost(settings.anthropic_model, resp.usage)
        return content, tokens, cost

    async def _ollama(self, messages: List[Dict], system: str) -> Tuple[str, int, float]:
        import httpx
        payload = {
            "model": settings.ollama_model,
            "messages": ([{"role": "system", "content": system}] if system else []) + messages,
            "stream": False,
        }
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(f"{settings.ollama_base_url}/api/chat", json=payload)
            data = resp.json()
        content = data.get("message", {}).get("content", "")
        tokens = data.get("eval_count", 0)
        return content, tokens, 0.0

    async def analyze_issue(self, issue: dict) -> dict:
        system = "You are a software engineering analyst. Respond with valid JSON only. " + UNTRUSTED_NOTICE
        prompt = f"""Analyze this GitHub issue and return JSON with:
- acceptance_criteria: list of 2-4 clear testable criteria
- summary: one sentence summary
- complexity: low|medium|high

{wrap_untrusted('issue', issue['title'] + chr(10) + issue['body'])}"""

        text, tokens, cost = await self._complete(
            [{"role": "user", "content": prompt}], system
        )
        try:
            data = _extract_json(text)
        except Exception:
            data = {"acceptance_criteria": [issue["title"]], "summary": issue["title"]}
        data["tokens"] = tokens
        data["cost"] = cost
        return data

    async def generate_plan(self, context: dict) -> dict:
        system = "You are a senior engineer. Respond with valid JSON only. " + UNTRUSTED_NOTICE
        files_str = "\n".join(context.get("relevant_files", [])[:5])
        criteria_str = "\n".join(f"- {c}" for c in context.get("acceptance_criteria", []))
        steer_str = "\n".join(f"- {n}" for n in context.get("steer_notes", []))
        prompt = f"""Create a fix plan for this issue as JSON with:
- steps: list of 2-5 action strings
- files_to_change: list of file paths
- risk: low|medium|high
- approach: one sentence description

Issue:
{wrap_untrusted('issue', context['issue']['title'] + chr(10) + context['issue'].get('body', ''))}
Acceptance criteria:
{criteria_str}

Relevant files:
{files_str}"""
        if steer_str:
            prompt += f"\n\nUser guidance:\n{steer_str}"

        text, tokens, cost = await self._complete(
            [{"role": "user", "content": prompt}], system
        )
        try:
            plan = _extract_json(text)
        except Exception:
            plan = {
                "steps": ["Analyze the issue", "Apply fix", "Run tests"],
                "files_to_change": context.get("relevant_files", [])[:2],
                "risk": "low",
                "approach": "Direct fix approach",
            }
        return {"plan": plan, "tokens": tokens, "cost": cost}

    async def generate_code(self, context: dict) -> dict:
        system = "You are an expert software engineer. Respond with valid JSON only. " + UNTRUSTED_NOTICE
        files_info = []
        for rel in context.get("test_files", []):
            with open(os.path.join(context.get("repo_path", ""), rel), errors="replace") as fh:
                files_info.append((f"{rel} (existing tests)", fh.read()))
        for f in context.get("relevant_files", [])[:5]:
            path = os.path.join(context.get("repo_path", ""), f.get("path", f.get("file", "")))
            try:
                with open(path, errors="replace") as fh:
                    files_info.append((f.get("file", path), fh.read()))
            except Exception:
                pass

        failures_str = "\n".join(context.get("previous_failures", [])[:5])
        plan_str = json.dumps(context.get("plan", {}), indent=2)[:1000]
        files_info.sort(key=lambda item: item[0].endswith("(existing tests)"))
        files_str = _whole_files(files_info, 90000)
        steer_str = "\n".join(f"- {n}" for n in context.get("steer_notes", []))

        failures_block = ("Previous test failures:\n" + failures_str) if failures_str else ""
        steer_block = ("User guidance:\n" + steer_str) if steer_str else ""
        prompt = (
            "Generate code patches as JSON with:\n"
            "- patches: list of objects each with:\n"
            "  - file: relative file path (never absolute, never outside the repo)\n"
            "  - description: what this patch does\n"
            "  - additions: int\n  - deletions: int\n"
            "  - search: exact string to find in file\n  - replace: replacement string\n"
            "  - new_content: (only when creating a new file) full content\n"
            "Do not delete or weaken existing tests. Prefer the smallest change that works.\n"
            "If the plan asks for tests, include a patch that adds them to a test file.\n\n"
            f"Plan: {plan_str}\n{failures_block}\n{steer_block}\n\n"
            "Current file contents:\n" + wrap_untrusted("files", files_str, limit=100000)
        )

        text, tokens, cost = await self._complete(
            [{"role": "user", "content": prompt}], system
        )
        try:
            data = _extract_json(text)
        except Exception:
            data = {"patches": [], "error": "the model reply was not valid JSON (it may have been cut off)"}
        data["tokens"] = tokens
        data["cost"] = cost
        return data

    async def debug(self, context: dict) -> dict:
        system = "You are an expert debugger. Respond with valid JSON only. " + UNTRUSTED_NOTICE
        failures = "\n".join(context.get("test_results", {}).get("failures", [])[:10])
        test_output = context.get("test_results", {}).get("output", "")[-8000:]
        steer_str = "\n".join(f"- {n}" for n in context.get("steer_notes", []))
        sources = []
        for item in context.get("relevant_files", []):
            with open(item["path"], errors="replace") as fh:
                sources.append((item["file"], fh.read()))
        sources_str = _whole_files(sources, 90000)
        prompt = f"""Debug these test failures and return JSON with:
- cause: root cause explanation
- fix: description of the fix
- patches: list of patch objects with file, search, replace

Your earlier patches are already applied. Tests that passed before them and fail now
were most likely broken by those patches, so check your own change first.

Test failures:
{wrap_untrusted('failures', failures, 2000)}

Test output:
{wrap_untrusted('output', test_output, 8000)}

Current file contents (copy search text exactly from here):
{wrap_untrusted('files', sources_str, 100000)}"""
        if steer_str:
            prompt += f"\n\nUser guidance:\n{steer_str}"

        text, tokens, cost = await self._complete(
            [{"role": "user", "content": prompt}], system
        )
        try:
            data = _extract_json(text)
        except Exception:
            data = {"cause": "Unknown", "fix": "", "patches": []}
        data["tokens"] = tokens
        data["cost"] = cost
        return data

    async def review(self, context: dict) -> dict:
        system = "You are a senior code reviewer. Respond with valid JSON only. " + UNTRUSTED_NOTICE
        diff = context.get("diff", "")
        criteria = "\n".join(f"- {c}" for c in context.get("criteria", []))
        prompt = f"""Review this diff and return JSON with:
- summary: one sentence review summary
- confidence: float 0-1
- issues: list of issue strings (empty if none)
- security_findings: list of security issues (empty if none)

Report every acceptance criterion the diff does not meet as an issue.

Acceptance criteria:
{wrap_untrusted('criteria', criteria)}

Diff:
{wrap_untrusted('diff', diff, 12000)}"""

        text, tokens, cost = await self._complete(
            [{"role": "user", "content": prompt}], system
        )
        try:
            data = _extract_json(text)
        except Exception:
            data = {"summary": "Automated review unavailable (unparseable model output).", "confidence": 0.0, "issues": ["Automated review did not complete"], "security_findings": []}
        data["tokens"] = tokens
        data["cost"] = cost
        return data


def _whole_files(files: list, limit: int) -> str:
    """Join (name, content) pairs without ever cutting a file in half."""
    parts, omitted, used = [], [], 0
    for name, content in files:
        block = f"### {name}\n{content}"
        if used + len(block) + 2 > limit:
            omitted.append(name)
            continue
        parts.append(block)
        used += len(block) + 2
    if omitted:
        parts.append("Not shown because of size. These files are intact; do not patch them: " + ", ".join(omitted))
    return "\n\n".join(parts)


def _extract_json(text: str) -> dict:
    text = text.strip()
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0].strip()
    elif "```" in text:
        text = text.split("```")[1].split("```")[0].strip()
    start = text.find("{")
    end = text.rfind("}") + 1
    if start >= 0 and end > start:
        text = text[start:end]
    return json.loads(text)


def _openai_cost(model: str, usage) -> float:
    if not usage:
        return 0.0
    prices = {
        "gpt-4o": (2.5, 10.0),
        "gpt-4o-mini": (0.15, 0.6),
        "gpt-4-turbo": (10.0, 30.0),
    }
    per_in, per_out = prices.get(model, (2.5, 10.0))
    if settings.price_input_per_mtok or settings.price_output_per_mtok:
        per_in, per_out = settings.price_input_per_mtok, settings.price_output_per_mtok
    return (usage.prompt_tokens * per_in + usage.completion_tokens * per_out) / 1_000_000


def _anthropic_cost(model: str, usage) -> float:
    if not usage:
        return 0.0
    prices = {
        "claude-3-5-sonnet-20241022": (3.0, 15.0),
        "claude-3-haiku-20240307": (0.25, 1.25),
        # Estimate only: set PRICE_INPUT_PER_MTOK / PRICE_OUTPUT_PER_MTOK for exact figures.
        "claude-sonnet-5-5": (3.0, 15.0),
    }
    per_in, per_out = prices.get(model, (3.0, 15.0))
    if settings.price_input_per_mtok or settings.price_output_per_mtok:
        per_in, per_out = settings.price_input_per_mtok, settings.price_output_per_mtok
    return (usage.input_tokens * per_in + usage.output_tokens * per_out) / 1_000_000