from api_client import (
    ApiError,
    get_radarr_movie_lookup,
    get_radarr_releases,
    post_radarr_command,
    post_radarr_movie,
    post_radarr_release,
)


def format_size_gib(size_bytes: int) -> str:
    return f"{size_bytes / (1024 ** 3):.1f} GB"


async def search_releases_radarr(movie_id: int) -> list | None:
    try:
        print("Looking for releases...")
        releases = await get_radarr_releases(movie_id=movie_id)
        if not releases:
            print("No releases found")
            return
        return releases
    except ApiError as exc:
        print(f"Échec : {exc}")
        return


async def lookup_radarr_movie(media) -> int | None:
    # -1 = error, -5  = already downloaded, else movie_id
    lookup = await get_radarr_movie_lookup(media["id"])
    lookup = lookup[0]
    if not "id" in lookup:
        tmdbId = lookup.get("tmdbId")
        print("movie not added yet, adding...")
        try:
            movie = await post_radarr_movie(tmdbId)
            movie_id = movie.get("id")
            if not movie_id:
                print("Failed to retrieve movie id")
                return -1
        except ApiError as exc:
            print(f"Échec : {exc}")
            return -1
        print(f"Successfully added : {movie.get('title')}")
        return movie_id

    else:
        movie_id = lookup.get("id")
        print("Movie already added")
        if lookup.get("movieFile"):
            print("Film already downloaded and available")
            return -5
    return movie_id


async def grab_release_radarr(release: dict) -> None:
    guid = release.get("guid")
    if not guid:
        print("Failure to retrieve release guid")
        return
    indexer_id = release.get("indexerId")
    if not indexer_id:
        print("Failure to retrieve release indexer_id")
        return
    try:
        grab = await post_radarr_release(guid=guid, indexer_id=indexer_id)
        print(grab)
        print("Release successfully grabbed")
    except ApiError as exc:
        print(f"Échec : {exc}")
        return


async def auto_download_movie_radarr(movie_id: int) -> dict:
    try:
        result = await post_radarr_command(
            {"name": "MoviesSearch", "movieIds": [movie_id]}
        )
    except ApiError:
        print("Échec recherche auto Radarr pour movie_id=%s", movie_id)
        raise

    print("Recherche auto Radarr lancée pour movie_id=%s", movie_id)
    return result
