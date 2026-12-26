from api_client import (
    ApiError,
    get_sonarr_episode_ids,
    get_sonarr_releases,
    get_sonarr_series_by_id,
    post_sonarr_command,
    post_sonarr_release,
    post_sonarr_series,
    put_sonarr_series,
    sonarr_lookup,
)


async def lookup_sonarr_serie(media) -> int | None:
    # None = error, else serie_id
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
        return serie_id

    else:
        serie_id = lookup.get("id")
        print("Show already added")
        return serie_id


async def lookup_sonarr_seasons(serie_id: int) -> tuple[list[int], int] | None:
    serie_details = await get_sonarr_series_by_id(serie_id=serie_id)
    season_count = serie_details.get("statistics", 0).get("seasonCount", 0)
    if season_count == 0:
        print("Failed to retrieve season count")
        return
    seasons = serie_details.get("seasons", 0)
    downloaded_seasons = []
    for s in seasons:
        stats = s.get("statistics")
        if s.get("seasonNumber") > 0 and (
            stats.get("episodeFileCount") == stats.get("totalEpisodeCount")
        ):
            downloaded_seasons.append(s.get("seasonNumber"))
    return downloaded_seasons, season_count


async def search_releases_season_sonarr(
    serie_id: int, season_number: int
) -> list | None:
    try:
        print("Looking for releases...")
        releases = await get_sonarr_releases(
            serie_id=serie_id, season_number=season_number
        )
        if not releases:
            print("No releases found")
            return
        return releases
    except ApiError as exc:
        print(f"Échec : {exc}")
        return


async def grab_release_sonarr(release: dict, serie_id: int, season_number: int) -> None:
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


async def auto_download_season_sonarr(series_id: int, season_number: int) -> dict:
    await ensure_season_monitored_sonarr(series_id, season_number)
    try:
        result = await post_sonarr_command(
            {
                "name": "SeasonSearch",
                "seriesId": series_id,
                "seasonNumber": season_number,
            }
        )
    except ApiError:
        print(
            "Échec recherche auto Sonarr pour series_id=%s season=%s",
            series_id,
            season_number,
        )
        raise

    print(
        "Recherche auto Sonarr lancée pour series_id=%s season=%s",
        series_id,
        season_number,
    )
    return result


async def ensure_season_monitored_sonarr(series_id: int, season_number: int) -> None:
    series = await get_sonarr_series_by_id(series_id)
    changed = False

    if not series.get("monitored", False):
        series["monitored"] = True
        changed = True

    for season in series.get("seasons", []):
        if season.get("seasonNumber") == season_number and not season.get(
            "monitored", False
        ):
            season["monitored"] = True
            changed = True

    if changed:
        await put_sonarr_series(series_id, series)
        print(
            "Série/saison passée en monitored=True pour series_id=%s season=%s",
            series_id,
            season_number,
        )
