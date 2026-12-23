"""Settings, read from environment variables and backend/.env."""
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent
ROOT = BACKEND_DIR.parent
PLACEHOLDERS = {"your-api-key-here", "your-model-name-here"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    kb_dir: Path = ROOT / "kb"
    frontend_dir: Path = ROOT / "frontend"

    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_response_format: Literal["json_schema", "json_object", "none"] = "json_schema"
    llm_temperature: float | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0)  # up to 2 attempts per question

    mcp_transport: Literal["stdio", "http"] = "stdio"
    mcp_command: str = sys.executable
    mcp_args: str = ""  # JSON list of strings; empty = the project's mcp_server/server.py
    mcp_url: str = ""
    mcp_timeout_seconds: float = Field(default=20, gt=0)

    cors_origins: str = ""
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @property
    def mcp_arg_list(self) -> list[str]:
        if not self.mcp_args:
            return [str(ROOT / "mcp_server" / "server.py")]
        args = json.loads(self.mcp_args)
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise ValueError("MCP_ARGS must be a JSON list of strings")
        return args

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def llm_configured(self) -> bool:
        """A model is required; a key is required unless the provider runs locally."""
        key = self.llm_api_key.get_secret_value()
        local = urlparse(self.llm_base_url).hostname in {"localhost", "127.0.0.1", "::1"}
        has_key = bool(key) and key not in PLACEHOLDERS
        return bool(self.llm_model) and self.llm_model not in PLACEHOLDERS and (has_key or local)


@lru_cache
def get_settings() -> Settings:
    return Settings()
