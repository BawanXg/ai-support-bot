"""Settings, read once from environment variables.

Nothing secret is ever written in the source. Copy `.env.example` to `.env`
for local development; on a server, set the same variables in the service.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    return int(value) if value else default


def _list(name: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]


@dataclass
class Settings:
    # Claude
    claude_model: str = "claude-opus-5-5"
    claude_effort: str = "low"  # low | medium | high; "low" suits short support chat
    claude_max_tokens: int = 16000

    # Business shown in the system prompt
    business_name: str = "Harbor Lane Travel"
    knowledge_dir: Path = PROJECT_ROOT / "knowledge"
    top_k_chunks: int = 4

    # Conversation memory
    memory_max_turns: int = 6
    memory_ttl_seconds: int = 30 * 60

    # Meta (WhatsApp Cloud API + Messenger)
    meta_app_secret: str = ""
    meta_verify_token: str = ""
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    messenger_page_token: str = ""
    graph_api_version: str = "v23.0"

    # Web chat: sites allowed to embed the widget from another origin
    allowed_origins: list[str] = field(default_factory=list)


def load_settings() -> Settings:
    """Build Settings from the current environment."""
    defaults = Settings()
    return Settings(
        claude_model=os.getenv("CLAUDE_MODEL", defaults.claude_model),
        claude_effort=os.getenv("CLAUDE_EFFORT", defaults.claude_effort),
        claude_max_tokens=_int("CLAUDE_MAX_TOKENS", defaults.claude_max_tokens),
        business_name=os.getenv("BUSINESS_NAME", defaults.business_name),
        knowledge_dir=Path(os.getenv("KNOWLEDGE_DIR", str(defaults.knowledge_dir))),
        top_k_chunks=_int("TOP_K_CHUNKS", defaults.top_k_chunks),
        memory_max_turns=_int("MEMORY_MAX_TURNS", defaults.memory_max_turns),
        memory_ttl_seconds=_int("MEMORY_TTL_SECONDS", defaults.memory_ttl_seconds),
        meta_app_secret=os.getenv("META_APP_SECRET", ""),
        meta_verify_token=os.getenv("META_VERIFY_TOKEN", ""),
        whatsapp_token=os.getenv("WHATSAPP_TOKEN", ""),
        whatsapp_phone_number_id=os.getenv("WHATSAPP_PHONE_NUMBER_ID", ""),
        messenger_page_token=os.getenv("MESSENGER_PAGE_TOKEN", ""),
        graph_api_version=os.getenv("GRAPH_API_VERSION", defaults.graph_api_version),
        allowed_origins=_list("ALLOWED_ORIGINS"),
    )
