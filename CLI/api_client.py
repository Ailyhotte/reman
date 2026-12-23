import httpx

TMDB_API_KEY = "c9d6bde1ee2774413d1779d0b9fc9ed1"
RADARR_URL = "https://radarr.legrobato.site"
RADARR_API_KEY = "3cc425e6e967491ea51e99d7fddfaf55"
ROOT_FOLDER_MOVIES = "/data/media/movies"

RADARR_HEADERS = {"X-Api-Key": RADARR_API_KEY, "Content-Type": "application/json"}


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

                # Filter out 'person' media types, we only want movies and TV shows
                filtered_results = [
                    item
                    for item in raw_results
                    if item.get("media_type") in ["movie", "tv"]
                ]
                return filtered_results
            else:
                print(f"TMDB Error: {response.status_code}")
                return []
        except httpx.RequestError as exc:
            print(f"TMDB Network Error: {exc}")
            return []


async def radarr_lookup(tmdb_id: int) -> list:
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


async def add_radarr(
    tmdbID: int,
    *,
    quality_profile_id: int = 1,
    monitored: bool = False,
    timeout: float = 5.0,
) -> dict:
    payload = {
        "tmdbId": tmdbID,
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


async def interactive_search_radarr(movie_id: int, timeout: float = 60.0) -> list[dict]:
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


async def grab_radarr_release(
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
