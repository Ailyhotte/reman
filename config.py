import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Variable d'environnement manquante ou vide : {name}")
    return value


# TMDB
TMDB_API_KEY = _require_env("TMDB_API_KEY")

# Radarr
RADARR_URL = _require_env("RADARR_URL").rstrip("/")
RADARR_API_KEY = _require_env("RADARR_API_KEY")
ROOT_FOLDER_MOVIES = _require_env("ROOT_FOLDER_MOVIES")
RADARR_HEADERS = {
    "X-Api-Key": RADARR_API_KEY,
    "Content-Type": "application/json",
}

# Sonarr
SONARR_URL = _require_env("SONARR_URL").rstrip("/")
SONARR_API_KEY = _require_env("SONARR_API_KEY")
ROOT_FOLDER_SERIES = _require_env("ROOT_FOLDER_SERIES")
SONARR_HEADERS = {
    "X-Api-Key": SONARR_API_KEY,
    "Content-Type": "application/json",
}

# qBittorrent
QBIT_URL = os.environ["QBIT_URL"].rstrip("/")
QBIT_USERNAME = os.environ["QBIT_USERNAME"]
QBIT_PASSWORD = os.environ["QBIT_PASSWORD"]

# Réseau / retries
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
