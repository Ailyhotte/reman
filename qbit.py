from __future__ import annotations

import logging
from dataclasses import dataclass

from api_client import ApiError, get_qbit_torrents_info

logger = logging.getLogger(__name__)

# qBittorrent renvoie 8640000 (100 jours) quand l'ETA est inconnu/infini
_QBIT_INFINITE_ETA = 8_640_000


@dataclass(frozen=True)
class DownloadItem:
    hash: str
    name: str
    progress_percent: float  # 0.0 -> 100.0
    progress_ratio: float  # 0.0 -> 1.0 (pratique pour ui.linear_progress)
    eta_seconds: int | None
    eta_label: str
    state: str


def format_eta(seconds: int | None) -> str:
    if seconds is None or seconds < 0 or seconds >= _QBIT_INFINITE_ETA:
        return "Inconnu"
    if seconds == 0:
        return "Terminé"

    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)

    if hours >= 24:
        days, hours = divmod(hours, 24)
        return f"{days}j {hours:02d}h"
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    if minutes > 0:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def _normalize_torrent(raw: dict) -> DownloadItem:
    raw_progress = float(raw.get("progress", 0.0) or 0.0)
    ratio = max(0.0, min(1.0, raw_progress))
    percent = round(ratio * 100, 1)

    raw_eta = raw.get("eta")
    eta_seconds: int | None = None
    if isinstance(raw_eta, (int, float)) and 0 <= raw_eta < _QBIT_INFINITE_ETA:
        eta_seconds = int(raw_eta)

    return DownloadItem(
        hash=str(raw.get("hash", "")),
        name=str(raw.get("name", "Sans nom")),
        progress_percent=percent,
        progress_ratio=ratio,
        eta_seconds=eta_seconds,
        eta_label=format_eta(eta_seconds),
        state=str(raw.get("state", "unknown")),
    )


async def get_active_downloads(category: str | None = None) -> list[DownloadItem]:
    try:
        raw_torrents = await get_qbit_torrents_info(
            filter_state="downloading",
            category=category,
        )
    except ApiError:
        logger.exception("Unable to retrieve downloading torrents")
        raise

    items = [_normalize_torrent(t) for t in raw_torrents]
    # Tri des plus avancés aux moins avancés (ou change par key=lambda x: x.name.lower())
    items.sort(key=lambda item: item.progress_ratio, reverse=True)
    return items
