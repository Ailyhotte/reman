# search.py
import httpx


TMDB_API_KEY = "c9d6bde1ee2774413d1779d0b9fc9ed1"
RADARR_URL = "https://radarr.legrobato.site"
RADARR_API_KEY = "3cc425e6e967491ea51e99d7fddfaf55"
ROOT_FOLDER_MOVIES = "/data/media/movies"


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
