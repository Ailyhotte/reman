from api_client import (
    ApiError,
    post_sonarr_series,
    get_sonarr_episode_ids,
    get_sonarr_series_by_id,
    post_sonarr_release,
    get_sonarr_releases,
    sonarr_lookup,
)


def format_size_gib(size_bytes: int) -> str:
    return f"{size_bytes / (1024 ** 3):.1f} GB"


######################################
# vérification existence dans sonarr #
######################################


async def check_availability_sonarr(media) -> int | None:

    lookup = await sonarr_lookup(media["id"])
    lookup = lookup[0]
    if not "id" in lookup:
        tmdbId = lookup.get("tmdbId")
        tvdbId = lookup.get("tvdbId")
        title = lookup.get("title")
        if not tmdbId or not tvdbId or not title:
            print("Failed to retrieve at least one information from lookup")
            return

        print("Show not added yet, adding...")
        try:
            serie = await post_sonarr_series(tmdbId=tmdbId, TvdbId=tvdbId, title=title)
            serie_id = serie.get("id")
            if not serie_id:
                print("Failed to retrieve serie id")
                return
        except ApiError as exc:
            print(f"Failure : {exc}")
            return
        print(f"Successfully added : {serie.get('title')}")
        return

    else:
        serie_id = lookup.get("id")
        print("Show already added")
        return serie_id


#########################
# check détails saisons #
#########################


async def check_seasons_availability_sonarr(serie_id: int) -> list[int] | None:
    serie_details = await get_sonarr_series_by_id(serie_id=serie_id)
    season_count = serie_details.get("statistics", 0).get("seasonCount", 0)
    if season_count == 0:
        print("Failed to retrieve season count")
        return
    seasons = serie_details.get("seasons", 0)
    non_downloaded_seasons = list(range(1, season_count + 1))
    for s in seasons:
        stats = s.get("statistics")
        if s.get("seasonNumber") > 0 and (
            stats.get("episodeFileCount") == stats.get("totalEpisodeCount")
        ):
            non_downloaded_seasons.remove(s.get("seasonNumber"))
    return non_downloaded_seasons


######################
# interactive search #
######################


async def search_and_grab_sonarr(serie_id: int, season_number: int):
    search = input("Trigger interactive search (y/n) : ")
    if search == "y":
        try:
            print("Looking for releases...")
            releases = await get_sonarr_releases(
                serie_id=serie_id, season_number=season_number
            )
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

            series_id = release.get("seriesId") or serie_id
            episode_ids = release.get("episodeIds") or []
            if not episode_ids:
                episode_ids = await get_sonarr_episode_ids(
                    series_id=series_id,
                    season_number=season_number,
                )
            if not episode_ids:
                print("No episode IDs found for this season")
                return

            try:
                grab = await post_sonarr_release(
                    guid=guid,
                    indexer_id=indexer_id,
                    series_id=series_id,
                    episode_ids=episode_ids,
                )
                print(grab)
                print("Release successfully grabbed")
            except ApiError as exc:
                print(f"Échec : {exc}")
                return
