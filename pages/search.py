# search.py
from layout import base_layout
import httpx
from nicegui import app, ui
import asyncio

TMDB_API_KEY = "c9d6bde1ee2774413d1779d0b9fc9ed1"
RADARR_URL = "https://radarr.legrobato.site"
RADARR_API_KEY = "3cc425e6e967491ea51e99d7fddfaf55"
ROOT_FOLDER_MOVIES = "/data/media/movies"
SONARR_URL = "https://sonarr.legrobato.site"
SONARR_API_KEY = "8f6496b40e464dacb9ff9b210a7231ce"
ROOT_FOLDER_SHOWS = "/data/media/tv_shows"

RADARR_HEADERS = {"X-Api-Key": RADARR_API_KEY,
                  "Content-Type": "application/json"}

SONARR_HEADERS = {
    "X-Api-Key": SONARR_API_KEY,
    "Content-Type": "application/json"
}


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


async def fetch_tmdb_details(media_type: str, media_id: int) -> dict:
    url = f"https://api.themoviedb.org/3/{media_type}/{media_id}"
    params = {
        "api_key": TMDB_API_KEY,
        "language": "fr-FR",
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, params=params, timeout=5.0)
            if response.status_code == 200:
                return response.json()
            else:
                print(f"TMDB Error: {response.status_code}")
                return {}
        except httpx.RequestError as exc:
            print(f"TMDB Network Error: {exc}")
            return {}


def search_page() -> None:
    @ui.page("/")
    async def search() -> None:
        if "search_results" not in app.storage.user:
            app.storage.user["search_results"] = []

        async def handle_search() -> None:
            search_query = (search_bar.value or "").strip()
            if not search_query:
                ui.notify("Veuillez entrer un titre à rechercher",
                          color="negative")
                return
            app.storage.user["search_results"] = await fetch_tmdb_results(search_query)
            display_results.refresh()
            return

        ###################
        # MOVIES / RADARR #
        ###################

        async def check_availability_movie(tmdb_id: int) -> int:
            # -1 : error
            # 0 : already downloaded / in jellyfin
            # 1 : not downloaded but already monitored in radarr
            # 2 : not downloaded and available for downloading
            # 3 : not downloaded and not available for downloading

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
                        return -1

                    # movie found in radarr
                    print("Movie found in radarr lookup")
                    movies = response.json()
                    if not movies:
                        return -1

                    movie_data = movies[0]
                    title = movie_data.get("title", "Le film")
                    title += "placeholder"

                    # movie monitored in radarr
                    if "id" in movie_data:
                        movie_file = movie_data.get("movieFile", None)
                        # movie downloaded
                        if movie_file:
                            return 0
                        # monitored but not downloaded
                        else:
                            return 1

                    # movie not monitored in radarr
                    # add the movie to radarr, ask for releases, then remove the movie to avoid polluting the radarr library
                    else:
                        quality_profile_id = 1
                        root_folder = ROOT_FOLDER_MOVIES

                        payload = {
                            "title": movie_data.get("title"),
                            "tmdbId": movie_data.get("tmdbId"),
                            "titleslug": movie_data.get("titleSlug"),
                            "images": movie_data.get("images"),
                            "year": movie_data.get("year"),
                            "rootFolderPath": root_folder,
                            "qualityProfileId": quality_profile_id,
                            "monitored": False,
                        }

                        print("demande indexers for movie n°", tmdb_id)
                        add_res = await client.post(
                            f"{RADARR_URL}/api/v3/movie",
                            headers=RADARR_HEADERS,
                            json=payload,
                            timeout=5.0,
                        )
                        if add_res.status_code not in [200, 201]:
                            return -1

                        added_movie = add_res.json()
                        radarr_movie_id = added_movie["id"]

                        release_url = f"{RADARR_URL}/api/v3/release"
                        release_res = await client.get(
                            release_url,
                            headers=RADARR_HEADERS,
                            params={"movieId": radarr_movie_id},
                            timeout=15.0,
                        )

                        valid_release_found = False
                        if release_res.status_code == 200:
                            releases = release_res.json()
                            for rel in releases:
                                if rel.get("approved", False):
                                    valid_release_found = True
                                    print("Release found for movie n°", tmdb_id)
                                    break

                        # remove the movie from radarr
                        delete_url = f"{RADARR_URL}/api/v3/movie/{radarr_movie_id}"
                        await client.delete(
                            delete_url,
                            headers=RADARR_HEADERS,
                            params={"deleteFiles": True},
                            timeout=5.0,
                        )
                        # not downloaded and available for downloading
                        if valid_release_found:
                            return 2
                        # not downloaded and not available for downloading
                        else:
                            print("no release found for movie n°", tmdb_id)
                            return 3

                except httpx.RequestError:
                    return -1
            return

        async def download_movie(tmdb_id: int) -> None:
            ui.notify(
                "Lancement du téléchargement...",
                color="primary",
                icon="hourglass_empty",
            )

            async with httpx.AsyncClient() as client:
                try:
                    lookup_url = f"{RADARR_URL}/api/v3/movie/lookup"
                    res = await client.get(
                        lookup_url,
                        headers=RADARR_HEADERS,
                        params={"term": f"tmdb:{tmdb_id}"},
                        timeout=5.0,
                    )
                    if res.status_code != 200 or not res.json():
                        ui.notify("Erreur lors du téléchargement",
                                  color="negative")
                        return

                    movie_data = res.json()[0]

                    payload = {
                        "title": movie_data.get("title"),
                        "tmdbId": movie_data.get("tmdbId"),
                        "titleslug": movie_data.get("titleSlug"),
                        "images": movie_data.get("images"),
                        "year": movie_data.get("year"),
                        "rootFolderPath": ROOT_FOLDER_MOVIES,
                        "qualityProfileId": 1,
                        "monitored": True,
                        "addOptions": {"searchForMovie": True},
                    }

                    if "id" in movie_data:
                        movie_data["monitored"] = True
                        movie_id = movie_data["id"]
                        await client.put(
                            f"{RADARR_URL}/api/v3/movie",
                            headers=RADARR_HEADERS,
                            json=movie_data,
                            timeout=5.0,
                        )
                        await client.post(
                            f"{RADARR_URL}/api/v3/command",
                            headers=RADARR_HEADERS,
                            json={"name": "MoviesSearch",
                                  "movieIds": [movie_id]},
                            timeout=3.0,
                        )
                    else:
                        await client.post(
                            f"{RADARR_URL}/api/v3/movie",
                            headers=RADARR_HEADERS,
                            json=payload,
                            timeout=5.0,
                        )

                except Exception:
                    ui.notify(
                        "Erreur lors de la finalisation du téléchargement.",
                        color="negative",
                    )
            return

        async def update_dialog_movie(tmdb_id: int, request_btn: ui.button) -> None:
            print("Checking availability for movie with tmdb_id:", tmdb_id)
            availability_status = await check_availability_movie(tmdb_id)
            match availability_status:
                case -1:
                    request_btn.set_text(
                        "Indisponible")
                    request_btn.set_background_color("red")
                    request_btn.set_icon("error")
                    request_btn.disable()
                    return
                case 0:
                    request_btn.set_text("Déjà disponible")
                    request_btn.set_background_color("green")
                    request_btn.set_icon("check")
                    request_btn.disable()
                    return
                case 1:
                    request_btn.set_text("Déjà en attente")
                    request_btn.set_background_color("orange")
                    request_btn.set_icon("hourglass_empty")
                    request_btn.disable()
                    return
                case 2:
                    request_btn.set_text("Télécharger")
                    request_btn.set_background_color("blue")
                    request_btn.set_icon("cloud_download")
                    request_btn.enable()
                case 3:
                    request_btn.set_text("Indisponible")
                    request_btn.set_background_color("red")
                    request_btn.set_icon("error")
                    request_btn.disable()
            return

        async def open_dialog_movie(tmdb_id: int, media_type: str) -> None:
            details = await fetch_tmdb_details(media_type, tmdb_id)
            title = (details.get("title") if media_type ==
                     "movie" else details.get("name")) or "Détails de la série"
            with ui.dialog() as dialog, ui.card():
                ui.label(title).classes(
                    "text-xl font-bold")
                request_btn = (
                    ui.button("Vérification de la disponibilité...",
                              icon="hourglass_empty", on_click=lambda e, mi=tmdb_id: download_movie(mi))
                    .props("size=md")
                    .classes("bg-primary text-white font-semibold px-4")
                )
                request_btn.disable()
                ui.button("Fermer", on_click=dialog.close).props(
                    "size=md").classes("bg-gray-500 text-white font-semibold px-4")

            dialog.on("show", lambda _, mi=tmdb_id,
                      r=request_btn: update_dialog_movie(mi, r))
            dialog.open()

        ###################
        # SHOWS / SONARR  #
        ###################

        async def get_sonarr_data(tmdb_id: int) -> dict | None:
            async with httpx.AsyncClient() as client:
                try:
                    lookup_url = f"{SONARR_URL}/api/v3/series/lookup"
                    response = await client.get(
                        lookup_url,
                        headers=SONARR_HEADERS,
                        params={"term": f"tmdb:{tmdb_id}"},
                        timeout=5.0
                    )

                    if response.status_code != 200 or not response.json():
                        print(
                            f"Sonarr lookup failed for TMDB ID {tmdb_id} with status code {response.status_code}")
                        return None

                    show_data = response.json()[0]
                    if not show_data:
                        print(
                            f"Sonarr lookup returned empty for TMDB ID {tmdb_id}")
                        return None

                    if "id" in show_data:
                        sonarr_id = show_data["id"]
                        local_url = f"{SONARR_URL}/api/v3/series/{sonarr_id}"
                        local_res = await client.get(local_url, headers=SONARR_HEADERS, timeout=5.0)

                        if local_res.status_code == 200:
                            print(
                                f"Sonarr local data found for TMDB ID {tmdb_id} (Sonarr ID: {sonarr_id})")
                            return local_res.json()

                        print(
                            f"Sonarr local data not found for TMDB ID {tmdb_id} (Sonarr ID: {sonarr_id}), using lookup data")
                        return show_data

                    return show_data

                except httpx.RequestError:
                    print(
                        f"Sonarr Network Error during lookup for TMDB ID {tmdb_id}")
                    return None

        async def add_show_sonarr(show_data: dict, qualityProfileId: int) -> int:
            async with httpx.AsyncClient() as client:
                payload = {
                    "title": show_data.get("title"),
                    "TvdbId": show_data.get("tvdbId"),
                    "tmdbId": show_data.get("tmdbId"),
                    "titleslug": show_data.get("titleSlug"),
                    "images": show_data.get("images"),
                    "year": show_data.get("year"),
                    "rootFolderPath": ROOT_FOLDER_SHOWS,
                    "qualityProfileId": qualityProfileId,
                    "monitored": False,
                }

                add_res = await client.post(
                    f"{SONARR_URL}/api/v3/series",
                    headers=SONARR_HEADERS,
                    json=payload,
                    timeout=5.0
                )

                if add_res.status_code not in [200, 201]:
                    print(
                        f"Failed to add show to Sonarr: {add_res.status_code} - {add_res.text}")
                    return -1

                sonarr_show_id = add_res.json()["id"]
                print(f"Show added to Sonarr with ID: {sonarr_show_id}")
                return sonarr_show_id

        async def remove_show_sonarr(sonarr_show_id: int) -> None:
            async with httpx.AsyncClient() as client:
                try:
                    delete_url = f"{SONARR_URL}/api/v3/series/{sonarr_show_id}"
                    await client.delete(
                        delete_url,
                        headers=SONARR_HEADERS,
                        params={"deleteFiles": True},
                        timeout=5.0
                    )
                    print(
                        f"Cleaning up temporary show ID {sonarr_show_id}")
                except httpx.RequestError:
                    print(
                        f"Failed to clean up temporary show ID {sonarr_show_id}")
                return

        def check_season_status(show_data: dict | None, season_number: int) -> str:
            if show_data is None or show_data.get("id") is None:
                print("No Sonarr data available to check season status.")
                return "NOT_MONITORED"

            seasons_info = show_data.get("seasons", [])
            sonarr_season = next((s for s in seasons_info if s.get(
                "seasonNumber") == season_number), None)

            if not sonarr_season:
                print(f"Season {season_number} not found in Sonarr data.")
                return "NOT_MONITORED"

            stats = sonarr_season.get("statistics", {})
            episode_count = stats.get("episodeCount", 0)
            file_count = stats.get("episodeFileCount", 0)

            if episode_count > 0 and file_count >= episode_count:
                print(f"Season {season_number} is fully downloaded in Sonarr.")
                return "DOWNLOADED"

            if sonarr_season.get("monitored", False):
                print(
                    f"Season {season_number} is monitored in Sonarr but not fully downloaded.")
                return "MONITORED"

            print(f"Season {season_number} is not monitored in Sonarr.")
            return "NOT_MONITORED"

        async def check_indexer_for_season(tmdb_id: int, season_number: int) -> bool:
            async with httpx.AsyncClient() as client:
                sonarr_show_id = None
                is_temporary_show = False

                try:
                    show_data = await get_sonarr_data(tmdb_id)
                    if not show_data:
                        return False
                    tvdb_id = show_data.get("tvdbId", None)
                    if not tvdb_id or tvdb_id <= 0:
                        print(
                            f"Invalid TVDB ID for TMDB ID {tmdb_id}: {tvdb_id}")
                        return False
                    sonarr_show_id = show_data.get("id", None)
                    if sonarr_show_id:
                        is_temporary_show = False
                        print(
                            f"Using existing Sonarr show ID {sonarr_show_id} for TMDB ID {tmdb_id}")
                    else:
                        is_temporary_show = True
                        # à changer la valeur du qualityprofile
                        sonarr_show_id = await add_show_sonarr(show_data, qualityProfileId=7)
                        if sonarr_show_id == -1:
                            return False

                    release_url = f"{SONARR_URL}/api/v3/release"
                    release_res = await client.get(
                        release_url,
                        headers=SONARR_HEADERS,
                        params={"seriesId": sonarr_show_id,
                                "seasonNumber": season_number},
                        timeout=30.0
                    )

                    valid_release_found = False

                    if release_res.status_code == 200:
                        releases = release_res.json()
                        print(
                            f"season {season_number}: {len(releases)} releases found")
                        for rel in releases:
                            rel_season = rel.get("seasonNumber")
                            if rel_season == season_number and rel.get("approved", False):
                                valid_release_found = True
                                print(f"season {season_number}: Release found")
                                break

                    return valid_release_found

                except httpx.RequestError as e:
                    print(
                        f"Error occurred while checking indexer for TMDB ID {tmdb_id}: {e}")
                    return False

                finally:
                    if sonarr_show_id and is_temporary_show:
                        await remove_show_sonarr(sonarr_show_id)

        def update_button_ui(button, status: str) -> None:
            if status == "DOWNLOADED":
                button.props("icon=check_circle color=green flat")
                button.set_text("Disponible")
                button.disable()

            elif status == "MONITORED":
                button.props("icon=cloud_download color=orange flat")
                button.set_text("En cours")
                button.disable()

            elif status == "AVAILABLE":
                button.props("icon=download color=primary raised")
                button.set_text("Télécharger")
                button.enable()
                # Ici tu pourras ajouter un : button.on_click(lambda: start_download(season_number))

            elif status == "UNAVAILABLE":
                button.props("icon=block color=grey flat")
                button.set_text("Introuvable")
                button.disable()

        async def process_dialog_buttons(tmdb_id: int, season_buttons: dict) -> None:

            show_data = await get_sonarr_data(tmdb_id)

            for season_num, button in season_buttons.items():
                status = check_season_status(show_data, season_num)
                if status == "NOT_MONITORED":
                    is_available = await check_indexer_for_season(tmdb_id, season_num)
                    status = "AVAILABLE" if is_available else "UNAVAILABLE"

                update_button_ui(button, status)

        async def open_dialog_show(tmdb_id: int, season_count: int) -> None:
            season_buttons = {}

            # À remplacer par tes données lookup_data.get("title")
            title = "Lorem Ipsum"

            with ui.dialog() as dialog, ui.card().classes("w-96"):
                ui.label(title).classes("text-xl font-bold")

                for i in range(season_count):
                    season_num = i + 1
                    with ui.row().classes("items-center justify-between w-full gap-4"):
                        ui.label(f"Saison {season_num}").classes("font-medium")

                        btn = ui.button(icon="hourglass_empty").props(
                            "size=md flat")
                        btn.disable()
                        season_buttons[season_num] = btn

                ui.button("Fermer", on_click=dialog.close).classes(
                    "mt-4 bg-gray-500 text-white w-full")

            dialog.open()
            asyncio.create_task(
                process_dialog_buttons(tmdb_id, season_buttons))

        @ui.refreshable
        async def display_results() -> None:
            search_results = app.storage.user["search_results"]
            if not search_results:
                ui.label("Aucun résultat pour cette recherche")
                return

            with ui.column().classes("w-full max-w-3xl mx-auto items-center"):
                for item in search_results[:10]:
                    media_type = item.get("media_type")
                    media_id = int(item.get("id"))

                    if media_type == "movie":
                        display_title = item.get("title")
                        release_date = item.get("release_date", "Inconnue")
                        badge_label, badge_color = "FILM", "bg-red-500"
                    elif media_type == "tv":
                        display_title = item.get("name")
                        release_date = item.get("first_air_date", "Inconnue")
                        details = await fetch_tmdb_details(media_type, media_id)
                        season_count = details.get("number_of_seasons", 0)
                        badge_label, badge_color = "SÉRIE", "bg-purple-500"
                    else:
                        continue

                    # cards with poster, title, release date, overview and buttons
                    with ui.card().classes(
                        "w-full items-center flex-row justify-between relative p-4"
                    ):
                        tmdb_url = (
                            f"https://www.themoviedb.org/movie/{media_id}"
                            if media_type == "movie"
                            else f"https://www.themoviedb.org/tv/{media_id}"
                        )

                        # label film or série
                        ui.label(badge_label).classes(
                            f"absolute top-1 right-1 {badge_color} text-white text-xs font-bold rounded font-black tracking-wider uppercase px-2 py-1"
                        )

                        # poster image
                        with ui.row().classes("flex-1 items-center gap-4 min-w-0"):
                            if item.get("poster_path"):
                                poster_url = f"https://image.tmdb.org/t/p/w92{item['poster_path']}"
                                ui.image(poster_url).classes(
                                    "w-20 rounded shadow-sm flex-shrink-0"
                                )
                            else:
                                ui.icon(
                                    "movie" if media_type == "movie" else "tv",
                                    size="80px",
                                ).classes("text-gray-300 flex-shrink-0")

                            with ui.column().classes("flex-1 min-w-0 gap-1"):
                                # title
                                ui.label(display_title).classes(
                                    "text-lg font-bold truncate w-full"
                                )
                                # release date
                                ui.label(f"Sortie : {release_date}").classes(
                                    "text-gray-500 text-xs"
                                )
                                # overview
                                ui.label(
                                    item.get(
                                        "overview", "Pas de résumé disponible.")
                                ).classes("text-sm text-gray-600 line-clamp-2")

                        # column for the buttons
                        with ui.column().classes(
                            "justify-center items-center flex-shrink-0 pl-4 gap-2"
                        ):

                            # open details dialog button
                            if media_type == "tv":
                                ui.button(
                                    "Détails",
                                    icon="info",
                                ).props("size=md").classes(
                                    "bg-gray-500 text-white font-semibold px-4"
                                ).on(
                                    "click",
                                    lambda e, mi=media_id, sc=season_count: open_dialog_show(
                                        mi, sc
                                    ),
                                )
                            elif media_type == "movie":
                                ui.button(
                                    "Détails",
                                    icon="info",
                                ).props("size=md").classes(
                                    "bg-gray-500 text-white font-semibold px-4"
                                ).on(
                                    "click",
                                    lambda e, mi=media_id, mt=media_type: open_dialog_movie(
                                        mi, mt
                                    ),
                                )

                return

        with base_layout(title="ReMan - Recherche"):
            with ui.row().classes("w-full max-w-3xl mx-auto items-center"):
                search_bar = ui.input().classes("flex-1")
                search_bar.on("keydown.enter", handle_search)
                ui.button(icon="search", on_click=handle_search).classes(
                    "align-vertical"
                )

            await display_results()
