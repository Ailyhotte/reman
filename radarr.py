from api_client import (
    ApiError,
    add_radarr,
    grab_radarr_release,
    interactive_search_radarr,
    radarr_lookup,
)


def format_size_gib(size_bytes: int) -> str:
    return f"{size_bytes / (1024 ** 3):.1f} GB"


######################################
# vérification existence dans radarr #
######################################


async def search_releases_radarr(movie_id: int) -> list | None:
    try:
        print("Looking for releases...")
        releases = await interactive_search_radarr(movie_id=movie_id)
        if not releases:
            print("No releases found")
            return
        return releases
    except ApiError as exc:
        print(f"Échec : {exc}")
        return


async def check_availability_radarr(media) -> int | None:

    lookup = await radarr_lookup(media["id"])
    lookup = lookup[0]
    if not "id" in lookup:
        tmdbId = lookup.get("tmdbId")
        print("movie not added yet, adding...")
        try:
            movie = await add_radarr(tmdbId)
            movie_id = movie.get("id")
            if not movie_id:
                print("Failed to retrieve movie id")
                return
        except ApiError as exc:
            print(f"Échec : {exc}")
            return
        print(f"Successfully added : {movie.get('title')}")

    else:
        movie_id = lookup.get("id")
        print("Movie already added")
        if lookup.get("movieFile"):
            print("Film already downloaded and available")
            return
    return movie_id


######################
# interactive search #
######################


async def search_and_grab_radarr(movie_id):
    search = input("Trigger interactive search (y/n) : ")
    if search == "y":
        try:
            print("Looking for releases...")
            releases = await interactive_search_radarr(movie_id=movie_id)
            if not releases:
                print("No releases found")
                return
            for r in releases:
                print(
                    r.get("title"),
                    r.get("quality", {}).get("quality", {}).get("name", "Inconnue"),
                    format_size_gib(r.get("size", 0)),
                    r.get("seeders"),
                )
                print("###################")
        except ApiError as exc:
            print(f"Échec : {exc}")
            return
        grab = input("Grab a release (y/n) ? : ")
        if grab == "y":
            release_id = -1
            release_id = int(input("Choose the one you want (0 to n-1) : "))
            while not (0 <= release_id <= (len(releases) - 1)):
                release_id = int(input("Choose a valid one : "))
            release = releases[release_id]
            guid = release.get("guid")
            if not guid:
                print("Failure to retrieve release guid")
                return
            indexer_id = release.get("indexerId")
            if not indexer_id:
                print("Failure to retrieve release indexer_id")
                return
            try:
                grab = await grab_radarr_release(guid=guid, indexer_id=indexer_id)
                print(grab)
                print("Release successfully grabbed")
            except ApiError as exc:
                print(f"Échec : {exc}")
                return
