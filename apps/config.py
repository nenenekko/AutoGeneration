from pydantic import BaseSettings
from pathlib import Path

class Settings(BaseSettings):
    # OpenAI / Sora
    OPENAI_API_KEY: str
    SORA_MODEL: str = "sora-2"
    SORA_SECONDS: int = 10
    SORA_SIZE: str = "1080x1920"
    SORA_POLLING_INTERVAL: int = 5

    # LLM models
    OPENAI_MODEL_STRATEGY: str = "gpt-4.1"
    OPENAI_MODEL_SCRIPT: str = "gpt-4.1-mini"

    # YouTube
    YOUTUBE_CHANNEL_ID: str = ""
    YOUTUBE_CREDENTIALS_FILE: str = "credentials/youtube_token.json"

    # Paths
    DB_PATH: str = "data/db/video_logs.db"
    VIDEO_OUTPUT_DIR: str = "data/videos"

    class Config:
        env_file = ".env"

settings = Settings()

Path("data/videos").mkdir(parents=True, exist_ok=True)
Path("data/db").mkdir(parents=True, exist_ok=True)
