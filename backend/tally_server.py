import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path
import uvicorn
from app.main import app


def _setup_logging():
    data_dir = os.environ.get("TALLY_DATA_DIR", "").strip()
    log_dir = (Path(data_dir) / "logs") if data_dir else (Path(__file__).resolve().parent / "logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "backend.log"
    handler = RotatingFileHandler(str(log_file), maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    return str(log_file)


if __name__ == "__main__":
    _setup_logging()
    port = int(os.environ.get("PORT", "18000"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
