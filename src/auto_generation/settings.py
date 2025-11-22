from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # OpenAI settings
    openai_api_key: str
    openai_model_strategy: str = "gpt-4.1"
    openai_model_script: str = "gpt-4.1-mini"

    # YouTube settings
    youtube_channel_id: str | None = None
    youtube_credentials_file: str = "youtube_token.json"

    # Database settings
    db_path: str = "video_logs.db"

    # Video generation settings
    video_output_dir: Path = Path("generated_videos")
