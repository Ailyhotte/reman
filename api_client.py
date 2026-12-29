import asyncio

import httpx

from config import (
    QBIT_PASSWORD,
    QBIT_URL,
    QBIT_USERNAME,
    RADARR_HEADERS,
    RADARR_URL,
    RETRYABLE_STATUS_CODES,
    ROOT_FOLDER_MOVIES,
    ROOT_FOLDER_SERIES,
    SONARR_HEADERS,
    SONARR_URL,
    TMDB_API_KEY,
)

_qbit_client: httpx.AsyncClient | None = None
_qbit_auth_lock = asyncio.Lock()


class ApiError(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


async def fetch_tmdb_results(query: str) -> list:
    url = "https://api.themoviedb.org/3/search/multi"
    params = {
        "api_key": TMDB_API_KEY,
        "query": query,
        "language": "fr-FR",
        "include_adult": "false",
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, params=params, timeout=5.0)
            if response.status_code == 200:
                data = response.json()
                raw_results = data.get("results", [])

                # Filter out 'person' media types, we only want movies and TV series
                filtered_results = [
                    item
                    for item in raw_results
                    if item.get("media_type") in ["movie", "tv"]
                ]
                return filtered_results
            else:
                print(f"TMDB Error (results): {response.status_code}")
                return []
        except httpx.RequestError as exc:
            print(f"TMDB Network Error: {exc}")
            return []


async def get_radarr_movie_lookup(tmdb_id: int) -> list:
    async with httpx.AsyncClient() as client:
        try:
            lookup_url = f"{RADARR_URL}/api/v3/movie/lookup"
            response = await client.get(
                lookup_url,
                headers=RADARR_HEADERS,
                params={"term": f"tmdb:{tmdb_id}"},
                timeout=5.0,
            )

            if response.status_code != 200:
                return [-1]

            print("Movie found in radarr lookup")
            return response.json()
        except httpx.RequestError:
            return [-1]


async def post_radarr_movie(
    tmdbId: int,
    *,
    quality_profile_id: int = 1,
    monitored: bool = False,
    timeout: float = 5.0,
) -> dict:
    payload = {
        "tmdbId": tmdbId,
        "rootFolderPath": ROOT_FOLDER_MOVIES,
        "qualityProfileId": quality_profile_id,
        "monitored": monitored,
    }

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{RADARR_URL}/api/v3/movie",
                headers=RADARR_HEADERS,
                json=payload,
            )
            response.raise_for_status()
            return response.json()
    except httpx.TimeoutException as exc:
        raise ApiError("Timeout lors de l'ajout du film dans Radarr.") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        detail = exc.response.text.strip()
        raise ApiError(
            f"Radarr a refusé l'ajout (HTTP {code}) : {detail}",
            status_code=code,
        ) from exc
    except httpx.RequestError as exc:
        raise ApiError("Impossible de contacter Radarr.") from exc


async def get_radarr_releases(movie_id: int, timeout: float = 60.0) -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                f"{RADARR_URL}/api/v3/release",
                headers=RADARR_HEADERS,
                params={"movieId": movie_id},
            )
            response.raise_for_status()
            return response.json()
    except httpx.TimeoutException as exc:
        raise ApiError("Timeout pendant l'interactive search Radarr.") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ApiError(
            f"Erreur Radarr interactive search (HTTP {code}) : {exc.response.text.strip()}",
            status_code=code,
        ) from exc
    except httpx.RequestError as exc:
        raise ApiError("Impossible de contacter Radarr.") from exc


async def post_radarr_release(
    guid: str, indexer_id: int, timeout: float = 10.0
) -> dict:
    payload = {"guid": guid, "indexerId": indexer_id}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{RADARR_URL}/api/v3/release",
                headers=RADARR_HEADERS,
                json=payload,
            )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ApiError(
            f"Erreur au grab Radarr (HTTP {code}) : {exc.response.text.strip()}",
            status_code=code,
        ) from exc


async def post_radarr_command(payload: dict, timeout: float = 10.0) -> dict:
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{RADARR_URL}/api/v3/command",
            headers=RADARR_HEADERS,
            json=payload,
        )
        response.raise_for_status()
        return response.json()


async def sonarr_lookup(
    tmdb_id: int,
    *,
    max_retries: int = 3,
    base_delay: float = 0.5,
    timeout: float = 10.0,
) -> list[dict]:
    lookup_url = f"{SONARR_URL}/api/v3/series/lookup"
    params = {"term": f"tmdb:{tmdb_id}"}

    async with httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(max_retries + 1):
            try:
                response = await client.get(
                    lookup_url,
                    headers=SONARR_HEADERS,
                    params=params,
                )
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, list):
                    raise ApiError("Unexpected Sonarr lookup payload format.")
                return data

            except httpx.TimeoutException as exc:
                if attempt == max_retries:
                    raise ApiError(
                        f"Timeout during Sonarr lookup for tmdb:{tmdb_id} after {max_retries + 1} attempts."
                    ) from exc

            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                detail = exc.response.text.strip()
                if code not in RETRYABLE_STATUS_CODES or attempt == max_retries:
                    raise ApiError(
                        f"Sonarr lookup failed (HTTP {code}) : {detail}",
                        status_code=code,
                    ) from exc

            except httpx.RequestError as exc:
                if attempt == max_retries:
                    raise ApiError(
                        f"Unable to reach Sonarr for lookup tmdb:{tmdb_id}."
                    ) from exc

            delay = base_delay * (2**attempt)
            await asyncio.sleep(delay)

    raise ApiError(f"Sonarr lookup failed for tmdb:{tmdb_id}.")


async def post_sonarr_series(
    tmdbId: int,
    TvdbId: int,
    title: str,
    *,
    quality_profile_id: int = 7,
    monitored: bool = False,
    timeout: float = 5.0,
) -> dict:
    payload = {
        "tmdbId": tmdbId,
        "TvdbId": TvdbId,
        "Title": title,
        "rootFolderPath": ROOT_FOLDER_SERIES,
        "qualityProfileId": quality_profile_id,
        "monitored": monitored,
    }

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{SONARR_URL}/api/v3/series",
                headers=SONARR_HEADERS,
                json=payload,
            )
            response.raise_for_status()
            return response.json()
    except httpx.TimeoutException as exc:
        raise ApiError("Timeout while adding the serie to Sonarr.") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        detail = exc.response.text.strip()
        raise ApiError(
            f"Sonarr refused (HTTP {code}) : {detail}",
            status_code=code,
        ) from exc
    except httpx.RequestError as exc:
        raise ApiError("Unable to contact Sonarr.") from exc


async def get_sonarr_series_by_id(serie_id: int, timeout: float = 10.0) -> dict:
    url = f"{SONARR_URL}/api/v3/series/{serie_id}"
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.get(url, headers=SONARR_HEADERS)
        response.raise_for_status()
        return response.json()


async def get_sonarr_releases(
    serie_id: int, season_number: int, timeout: float = 60.0
) -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                f"{SONARR_URL}/api/v3/release",
                headers=SONARR_HEADERS,
                params={"seriesId": serie_id, "seasonNumber": season_number},
            )
            response.raise_for_status()
            return response.json()
    except httpx.TimeoutException as exc:
        raise ApiError("Timeout while Sonarr's interactive search ") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ApiError(
            f"Sonarr interactive search error (HTTP {code}) : {exc.response.text.strip()}",
            status_code=code,
        ) from exc
    except httpx.RequestError as exc:
        raise ApiError("Unable to contact Sonarr.") from exc


async def post_sonarr_release(
    guid: str,
    indexer_id: int,
    *,
    series_id: int | None = None,
    episode_ids: list[int] | None = None,
    timeout: float = 10.0,
) -> dict:
    payload: dict = {"guid": guid, "indexerId": indexer_id}
    if series_id is not None:
        payload["seriesId"] = series_id
    if episode_ids:
        payload["episodeIds"] = episode_ids

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{SONARR_URL}/api/v3/release",
                headers=SONARR_HEADERS,
                json=payload,
            )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ApiError(
            f"Sonarr grab error (HTTP {code}) : {exc.response.text.strip()}",
            status_code=code,
        ) from exc


async def get_sonarr_episode_ids(
    series_id: int,
    season_number: int,
    timeout: float = 10.0,
) -> list[int]:
    params = {"seriesId": series_id, "seasonNumber": season_number}
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.get(
            f"{SONARR_URL}/api/v3/episode", headers=SONARR_HEADERS, params=params
        )
        response.raise_for_status()
        episodes = response.json()
    return [ep["id"] for ep in episodes if "id" in ep]


async def post_sonarr_command(payload: dict, timeout: float = 10.0) -> dict:
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{SONARR_URL}/api/v3/command",
            headers=SONARR_HEADERS,
            json=payload,
        )
        response.raise_for_status()
        return response.json()


async def put_sonarr_series(
    serie_id: int,
    payload: dict,
    timeout: float = 10.0,
) -> dict:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.put(
                f"{SONARR_URL}/api/v3/series/{serie_id}",
                headers=SONARR_HEADERS,
                json=payload,
            )
            response.raise_for_status()
            return response.json()
    except httpx.TimeoutException as exc:
        raise ApiError("Timeout while updating the serie in Sonarr.") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        detail = exc.response.text.strip()
        raise ApiError(
            f"Sonarr update error (HTTP {code}) : {detail}",
            status_code=code,
        ) from exc
    except httpx.RequestError as exc:
        raise ApiError("Unable to contact Sonarr.") from exc


def _get_qbit_client(timeout: float = 10.0) -> httpx.AsyncClient:
    global _qbit_client
    if _qbit_client is None or _qbit_client.is_closed:
        _qbit_client = httpx.AsyncClient(
            base_url=QBIT_URL,
            timeout=timeout,
            follow_redirects=False,
        )
    return _qbit_client


async def post_qbit_login(
    username: str = QBIT_USERNAME,
    password: str = QBIT_PASSWORD,
    timeout: float = 10.0,
) -> str:
    if not username or not password:
        raise ApiError(
            "Missing qBittorrent credentials (QBIT_USERNAME / QBIT_PASSWORD)."
        )

    client = _get_qbit_client(timeout=timeout)
    try:
        response = await client.post(
            "/api/v2/auth/login",
            data={"username": username, "password": password},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        raise ApiError("Timeout while logging in to qBittorrent.") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ApiError(
            f"qBittorrent login refused (HTTP {code}) : {exc.response.text.strip()}",
            status_code=code,
        ) from exc
    except httpx.RequestError as exc:
        raise ApiError("Unable to contact qBittorrent for login.") from exc

    body = response.text.strip()
    if body != "Ok.":
        raise ApiError(
            f"qBittorrent authentication failed: {body or 'invalid credentials'}",
            status_code=401,
        )
    return body


async def get_qbit_torrents_info(
    *,
    filter_state: str = "downloading",
    category: str | None = None,
    timeout: float = 10.0,
) -> list[dict]:
    params: dict[str, str] = {"filter": filter_state}
    if category:
        params["category"] = category

    client = _get_qbit_client(timeout=timeout)

    async def _request() -> httpx.Response:
        return await client.get("/api/v2/torrents/info", params=params)

    try:
        response = await _request()

        # Session absente ou expirée : un seul re-login verrouillé puis retry
        if response.status_code in (401, 403):
            async with _qbit_auth_lock:
                await post_qbit_login(timeout=timeout)
            response = await _request()

        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, list) else []
    except ApiError:
        raise
    except httpx.TimeoutException as exc:
        raise ApiError("Timeout while fetching qBittorrent torrents.") from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ApiError(
            f"qBittorrent error (HTTP {code}) : {exc.response.text.strip()}",
            status_code=code,
        ) from exc
    except httpx.RequestError as exc:
        raise ApiError("Unable to contact qBittorrent.") from exc
