from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    # --- LLM -----------------------------------------------------------
    llm_provider: str = "openai"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o"
    openai_base_url: str = ""
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "codellama"
    # Optional price overrides (USD per million tokens) so cost meters stay
    # correct when you change models. Falls back to built-in estimates.
    price_input_per_mtok: float = 0.0
    price_output_per_mtok: float = 0.0

    # --- GitHub / storage ------------------------------------------------
    github_token: str = ""
    database_url: str = "sqlite+aiosqlite:///./agent.db"

    # --- Run budgets (hard stops) ---------------------------------------
    max_iterations: int = 6
    max_tokens_per_run: int = 60000
    max_cost_per_run: float = 2.0
    max_run_seconds: int = 1800
    max_diff_lines: int = 400
    max_concurrent_runs: int = 2
    gate_timeout_seconds: int = 3600
    min_review_confidence: float = 0.6

    # --- Sandbox -------------------------------------------------------
    # "docker": run repo commands in an isolated container (default, safe).
    # "local":  run on the host. Only allowed if ALLOW_LOCAL_SANDBOX=true,
    #           because the repository under test is untrusted code.
    sandbox_mode: str = "docker"
    allow_local_sandbox: bool = False
    sandbox_image: str = "jda-sandbox:latest"
    sandbox_memory: str = "2g"
    sandbox_cpus: str = "2"
    sandbox_pids_limit: int = 256
    sandbox_timeout: int = 120

    # --- Access control ------------------------------------------------
    # If set, every /api and /ws request must present this key.
    api_key: str = ""
    allowed_origins: str = "http://localhost:8000,http://127.0.0.1:8000"
    # Comma-separated glob patterns the agent may never modify.
    protected_paths: str = ".github/*,.git/*,.env*,*.pem,*.key,**/secrets/*"

    # --- ML ------------------------------------------------------------
    classifier_model_path: str = str(BASE_DIR / "ml" / "models" / "issue_classifier.pkl")
    classifier_vectorizer_path: str = str(BASE_DIR / "ml" / "models" / "tfidf_vectorizer.pkl")

    @property
    def origins(self) -> List[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def protected_globs(self) -> List[str]:
        return [p.strip() for p in self.protected_paths.split(",") if p.strip()]


settings = Settings()
