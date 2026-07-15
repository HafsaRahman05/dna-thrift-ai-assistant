"""
Application configuration.

All runtime configuration is loaded from environment variables (see .env.example).
We use pydantic-settings so that every value is type-checked at startup -- if a
required variable is missing or malformed, the app fails fast with a clear error
instead of crashing later deep inside some handler.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App ---
    app_env: Literal["development", "production", "test"] = Field(default="development")
    log_level: str = Field(default="INFO")

    # --- WhatsApp Cloud API ---
    whatsapp_verify_token: str = Field(default="dev-verify-token")
    whatsapp_access_token: str = Field(default="")
    whatsapp_phone_number_id: str = Field(default="")
    whatsapp_api_version: str = Field(default="v20.0")
    whatsapp_graph_base_url: str = Field(default="https://graph.facebook.com")

    # --- Vision / Multimodal ---
    # "openai" uses a GPT-4V-class model over the OpenAI API.
    # "heuristic" uses a local, dependency-free heuristic analyzer (no network / no API key).
    # This lets the project run end-to-end in a demo/test environment with zero paid services,
    # while still being "real" when an API key is supplied. See README for the justification.
    vision_provider: Literal["openai", "heuristic"] = Field(default="heuristic")
    openai_api_key: str = Field(default="")
    openai_vision_model: str = Field(default="gpt-4o-mini")

    # --- OCR ---
    # "tesseract" uses pytesseract + the system Tesseract-OCR binary.
    # "heuristic" is a dependency-free stub used when Tesseract is not installed
    # (falls back to asking the customer to confirm the size, per spec section 3.1).
    ocr_provider: Literal["tesseract", "heuristic"] = Field(default="tesseract")
    tesseract_cmd: str = Field(default="")  # optional explicit path on Windows

    # --- Optional LLM-assisted NLU (flow control stays in the state machine, per spec 3.3) ---
    use_llm_for_text_parsing: bool = Field(default=False)

    # --- Database ---
    database_url: str = Field(default="sqlite:///./data/db/dna_thrift.db")

    # --- Conversation / loop prevention ---
    max_clarification_attempts: int = Field(default=2)
    session_ttl_minutes: int = Field(default=60)


@lru_cache
def get_settings() -> Settings:
    return Settings()
