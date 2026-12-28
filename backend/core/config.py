from __future__ import annotations

import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    tapewatch_host: str = "0.0.0.0"
    tapewatch_port: int = 8765
    tapewatch_db_path: str = "data/tapewatch.db"
    tapewatch_duckdb_path: str = "data/tapewatch_ticks.duckdb"

    enable_binance_ws: bool = False
    enable_mock_simulator: bool = True
    enable_multi_market_poll: bool = False

    llm_api_base: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_cooldown_seconds: int = 180

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    feishu_webhook_url: str = ""
    dingtalk_webhook_url: str = ""
    bark_url: str = ""

    def ensure_data_dirs(self) -> None:
        Path(self.tapewatch_db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.tapewatch_duckdb_path).parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
