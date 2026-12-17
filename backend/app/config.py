import os
from pathlib import Path
from pydantic_settings import BaseSettings


def _default_db_url() -> str:
    data_dir = os.environ.get("TALLY_DATA_DIR", "").strip()
    if data_dir:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(Path(data_dir) / 'tally_erp.db').as_posix()}"
    return "sqlite:///./tally_erp.db"


class Settings(BaseSettings):
    DATABASE_URL: str = _default_db_url()
    TALLY_URL: str = "http://127.0.0.1:9000"
    TALLY_COMPANY: str = ""
    TALLY_PURCHASE_LEDGER: str = "Purchase Ledger"
    TALLY_PO_VOUCHER_TYPE: str = "Purchase Order (PART)"
    GEMINI_API_KEY: str = ""
    CORS_ORIGINS: str = "*"
    MAX_UPLOAD_SIZE_MB: int = 25

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
