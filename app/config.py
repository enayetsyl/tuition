import os
from dataclasses import dataclass

@dataclass
class Settings:
    postgres_host: str = os.getenv("POSTGRES_HOST", "localhost")
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5432"))
    postgres_db: str = os.getenv("POSTGRES_DB", "quizdb")
    postgres_user: str = os.getenv("POSTGRES_USER", "quizuser")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "quizpass")

    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    data_dir: str = os.getenv("DATA_DIR", "/data")
    pdf_dir: str = os.getenv("PDF_DIR", "/data/pdfs")
    page_dir: str = os.getenv("PAGE_DIR", "/data/pages")

    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-1.5-pro-latest")

settings = Settings()

os.makedirs(settings.pdf_dir, exist_ok=True)
os.makedirs(settings.page_dir, exist_ok=True)
