"""All runtime settings live here, read from environment variables (or a .env file).

One place for config means budgets and provider choice are never hardcoded in the agent code.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # ".env" for running from backend/, "../.env" for the repo-root file. Real env vars win.
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # --- Database ---
    # Host port 5433 (not 5432) so we don't collide with a Postgres already installed locally.
    database_url: str = "postgresql+psycopg://frictionlabs:frictionlabs@localhost:5433/frictionlabs"

    # --- LLM ---
    llm_provider: Literal["groq", "gemini", "ollama"] = "groq"
    # Falling back to the local model keeps an interactive run alive, but it silently mixes two
    # models in one run. The eval harness turns it off so every number is for ONE named model.
    llm_fallback_enabled: bool = True
    # Per-minute token limits come back as "retry in 20s": worth waiting for. Daily limits come
    # back as hours: never worth waiting for. The eval raises these two numbers.
    llm_max_retry_after_seconds: float = 30.0
    llm_rate_limit_retries: int = 1
    # SecretStr so the key can't leak into logs or repr() by accident.
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    # Gemini's free tier trains on what it is sent and people may read it: demo sites only.
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b-instruct"
    # Ollama's own default (4096) silently drops part of a large page. One fixed size, because
    # changing it between calls makes Ollama reload the model.
    ollama_num_ctx: int = 8192
    llm_timeout_seconds: float = 30.0
    ollama_timeout_seconds: float = 120.0
    # Used only for runs with vision on: a multimodal model that accepts screenshots.
    vision_model: str = "qwen/qwen3.8-27b"
    ollama_vision_model: str = "qwen2.5vl:3b"  # the same, when Ollama is the provider

    @property
    def active_model(self) -> str:
        return getattr(self, f"{self.llm_provider}_model")

    @property
    def active_vision_model(self) -> str:
        # Gemini's model reads pictures itself; Groq and Ollama need a second one.
        return {"groq": self.vision_model, "gemini": self.gemini_model,
                "ollama": self.ollama_vision_model}[self.llm_provider]

    # --- Hard budgets (enforced by the agent loop from Phase 3 on) ---
    max_steps_per_persona: int = 25
    max_tokens_per_run: int = 200_000
    max_run_seconds: int = 600

    # --- Safety ---
    action_delay_seconds: float = 1.0  # minimum pause between browser actions (rate limit)
    screenshot_dir: str = "./data/screenshots"
    # Browsers must never be pointed at the machine's own network in a public deployment (SSRF).
    # Local dev and the benchmark sites need localhost, so the default is permissive; set
    # ALLOW_PRIVATE_TARGETS=false when hosting.
    allow_private_targets: bool = True
    recheck_findings: bool = True  # load each finding's page again, read-only, to prove it
    page_checks: bool = True  # run axe-core on each page reached (read-only, no model)
    probe_pages: bool = False  # after the personas, try each page they reached (no model)
    replay_findings: bool = False  # replay the steps and drop what does not happen again
    replay_safe_hosts: list[str] = []  # besides localhost, hosts whose owner allows replay
    # Host names the API answers to. Refusing the rest stops a web page from reaching it by
    # pointing its own domain at this computer (DNS rebinding).
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    # What the dashboard's "try a demo site" buttons point at (differs inside docker).
    benchmark_base_url: str = "http://localhost:8080"
    worker_poll_seconds: float = 2.0
    # A worker signals this often while it runs a job. A "running" job silent for stale_job_seconds
    # has a dead worker; it is requeued once, then failed.
    heartbeat_seconds: float = 15.0
    stale_job_seconds: int = 120


@lru_cache
def get_settings() -> Settings:
    # Cached: settings are read once per process.
    return Settings()
