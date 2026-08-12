"""Application configuration loaded from environment variables."""

import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    MODEL_NAME: str = os.getenv("MODEL_NAME", "llama-3.1-8b-instant")
    MAX_STEPS: int = int(os.getenv("MAX_STEPS", "10"))
    MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "3"))
    TOKEN_BUDGET: int = int(os.getenv("TOKEN_BUDGET", "8000"))
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./tasks.db")
    TIMEOUT_SECONDS: int = int(os.getenv("TIMEOUT_SECONDS", "60"))


settings = Settings()
