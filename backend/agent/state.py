from dataclasses import dataclass, field
import time
from typing import Dict, List


@dataclass
class AgentState:
    run_id: str
    repo_url: str
    issue_number: int

    current_node: str = ""
    iteration: int = 0

    issue: Dict = field(default_factory=dict)
    issue_type: str = ""
    confidence: float = 0.0
    acceptance_criteria: List[str] = field(default_factory=list)

    repo_path: str = ""
    branch_name: str = ""
    relevant_files: List[Dict] = field(default_factory=list)
    symbols: List[Dict] = field(default_factory=list)

    plan: Dict = field(default_factory=dict)
    plan_approved: bool = False
    steer_notes: List[str] = field(default_factory=list)

    patches: List[Dict] = field(default_factory=list)
    hunks: List[Dict] = field(default_factory=list)
    test_results: Dict = field(default_factory=dict)
    named_tests: List[str] = field(default_factory=list)
    test_statuses: List[str] = field(default_factory=list)
    baseline_failed: List[str] = field(default_factory=list)

    review: Dict = field(default_factory=dict)
    pr_url: str = ""

    total_tokens: int = 0
    total_cost: float = 0.0

    failed: bool = False
    cancelled: bool = False
    needs_human: bool = False
    failure_reason: str = ""
    draft_pr: bool = False
    changed_lines: int = 0
    has_unverified_patch: bool = False
    originals: Dict = field(default_factory=dict)
    runner: str = ""
    default_branch: str = "main"
    review_notes: List[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.monotonic)

    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    def metrics(self) -> dict:
        return {
            "tokens": self.total_tokens,
            "cost": round(self.total_cost, 4),
            "iterations": self.iteration,
        }
