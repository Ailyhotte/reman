# search.py
from layout import base_layout
import httpx
from nicegui import app, ui

TMDB_API_KEY = "c9d6bde1ee2774413d1779d0b9fc9ed1"
RADARR_URL = "https://radarr.legrobato.site"
RADARR_API_KEY = "3cc425e6e967491ea51e99d7fddfaf55"
ROOT_FOLDER_MOVIES = "/data/media/movies"
SONARR_URL = "https://sonarr.legrobato.site"
SONARR_API_KEY = "8f6496b40e464dacb9ff9b210a7231ce"
ROOT_FOLDER_SHOWS = "/data/media/tv_shows"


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

# legacy 2

# legacy 1

        ###################
        # MOVIES / RADARR #
        ###################

        async def check_availability_movie(tmdb_id: int) -> int:
            # -1 : error
            # 0 : already downloaded / in jellyfin
            # 1 : not downloaded but already monitored in radarr
            # 2 : not downloaded and available for downloading
            # 3 : not downloaded and not available for downloading
            headers = {"X-Api-Key": RADARR_API_KEY,
                       "Content-Type": "application/json"}

            async with httpx.AsyncClient() as client:
                try:
                    lookup_url = f"{RADARR_URL}/api/v3/movie/lookup"
                    response = await client.get(
                        lookup_url,
                        headers=headers,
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

                        print("demande indexers")
                        add_res = await client.post(
                            f"{RADARR_URL}/api/v3/movie",
                            headers=headers,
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
                            headers=headers,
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
                            headers=headers,
                            params={"deleteFiles": True},
                            timeout=5.0,
                        )
                        # not downloaded and available for downloading
                        if valid_release_found:
                            return 2
                        # not downloaded and not available for downloading
                        else:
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
            headers = {"X-Api-Key": RADARR_API_KEY,
                       "Content-Type": "application/json"}

            async with httpx.AsyncClient() as client:
                try:
                    lookup_url = f"{RADARR_URL}/api/v3/movie/lookup"
                    res = await client.get(
                        lookup_url,
                        headers=headers,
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
                            headers=headers,
                            json=movie_data,
                            timeout=5.0,
                        )
                        await client.post(
                            f"{RADARR_URL}/api/v3/command",
                            headers=headers,
                            json={"name": "MoviesSearch",
                                  "movieIds": [movie_id]},
                            timeout=3.0,
                        )
                    else:
                        await client.post(
                            f"{RADARR_URL}/api/v3/movie",
                            headers=headers,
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

        async def check_availability_show(tmdb_id: int, seasons: list[int]) -> int:
            # -1 : error
            # 0 : already downloaded / in jellyfin
            # 1 : not downloaded but already monitored in radarr
            # 2 : not downloaded and available for downloading
            # 3 : not downloaded and not available for downloading
            headers = {"X-Api-Key": SONARR_API_KEY,
                       "Content-Type": "application/json"}

            async with httpx.AsyncClient() as client:
                try:
                    lookup_url = f"{SONARR_URL}/api/v3/series/lookup"
                    response = await client.get(
                        lookup_url,
                        headers=headers,
                        params={"term": f"tmdb:{tmdb_id}"},
                        timeout=5.0,
                    )

                    if response.status_code != 200:
                        return -1

                    # show found in sonarr
                    shows = response.json()
                    if not shows:
                        return -1

                    show_data = shows[0]
                    title = show_data.get("title", "Le show")
                    title += "placeholder"

                    # show monitored in sonarr
                    if "id" in show_data:
                        show_file = show_data.get("showFile", None)
                        # show downloaded
                        if show_file:
                            return 0
                        # monitored but not downloaded
                        else:
                            return 1

                    # show not monitored in sonarr
                    # add the show to sonarr, ask for releases, then remove the show to avoid polluting the sonarr library
                    else:
                        quality_profile_id = 1
                        root_folder = ROOT_FOLDER_SHOWS

                        payload = {
                            "title": show_data.get("title"),
                            "tmdbId": show_data.get("tmdbId"),
                            "titleslug": show_data.get("titleSlug"),
                            "images": show_data.get("images"),
                            "year": show_data.get("year"),
                            "rootFolderPath": root_folder,
                            "qualityProfileId": quality_profile_id,
                            "monitored": False,
                        }

                        print("demande indexers")
                        add_res = await client.post(
                            f"{SONARR_URL}/api/v3/series",
                            headers=headers,
                            json=payload,
                            timeout=5.0,
                        )
                        if add_res.status_code not in [200, 201]:
                            return -1

                        added_show = add_res.json()
                        sonarr_show_id = added_show["id"]

                        release_url = f"{SONARR_URL}/api/v3/release"
                        release_res = await client.get(
                            release_url,
                            headers=headers,
                            params={"seriesId": sonarr_show_id},
                            timeout=15.0,
                        )

                        valid_release_found = False
                        if release_res.status_code == 200:
                            releases = release_res.json()
                            for rel in releases:
                                if rel.get("approved", False):
                                    valid_release_found = True
                                    print("Release found for show n°", tmdb_id)
                                    break

                        # remove the show from sonarr
                        delete_url = f"{SONARR_URL}/api/v3/series/{sonarr_show_id}"
                        await client.delete(
                            delete_url,
                            headers=headers,
                            params={"deleteFiles": True},
                            timeout=5.0,
                        )
                        # not downloaded and available for downloading
                        if valid_release_found:
                            return 2
                        # not downloaded and not available for downloading
                        else:
                            return 3

                except httpx.RequestError:
                    return -1
            return

        async def download_show(tmdb_id: int, seasons: list[int]) -> None:
            ui.notify(
                "Lancement du téléchargement...",
                color="primary",
                icon="hourglass_empty",
            )
            # implementation similaire à download_movie mais avec l'endpoint series de sonarr, et en gérant les saisons sélectionnées
            return

        async def update_dialog_show(tmdb_id: int, season_count: int, request_btn: ui.button) -> None:
            print("Checking availability for show with tmdb_id:", tmdb_id)
            availability_status = await check_availability_show(tmdb_id, seasons=[])
            match availability_status:
                case -1:
                    request_btn.set_text(
                        "Indisponible")
                    return
                case 0:
                    request_btn.set_text("Déjà disponible")
                    return
                case 1:
                    request_btn.set_text("Déjà en attente")
                    return
                case 2:
                    request_btn.set_text("Télécharger")
                    request_btn.enable()
                case 3:
                    request_btn.set_text("Indisponible")
                    request_btn.set_background_color("red")
            return

        async def get_managed_seasons(tmdb_id: int) -> list[int]:
            headers = {"X-Api-Key": SONARR_API_KEY,
                       "Content-Type": "application/json"}

            async with httpx.AsyncClient() as client:
                try:
                    lookup_url = f"{SONARR_URL}/api/v3/series/lookup"
                    response = await client.get(
                        lookup_url,
                        headers=headers,
                        params={"term": f"tmdb:{tmdb_id}"},
                        timeout=5.0,
                    )

                    if response.status_code != 200:
                        return -1
                    
                    data = response.json()[0]
                    managed_seasons = []
                    for season in data.get("seasons", []):
                        if season.get("monitored"):
                            managed_seasons.append(season.get("seasonNumber"))
                    return managed_seasons
                except httpx.RequestError:
                    return -1

        async def open_dialog_show(tmdb_id: int, media_type: str, season_count: int) -> None:
            details = await fetch_tmdb_details(media_type, tmdb_id)
            title = (details.get("title") if media_type ==
                     "movie" else details.get("name")) or "Détails de la série"
            selected_seasons = {i: False for i in range(1, season_count + 1)}
            season_switches: dict[int, ui.switch] = {}
            managed_seasons = await get_managed_seasons(tmdb_id) # placeholder


            def toggle_all_seasons(value: bool, managed_seasons: list[int]) -> None:
                for season_number, season_switch in season_switches.items():
                    if season_number in managed_seasons:
                        continue
                    selected_seasons[season_number] = value
                    season_switch.set_value(value)

            def disable_managed_seasons(managed_seasons: list[int], season_switches: dict[int, ui.switch]) -> None:
                for season_number in managed_seasons:
                    season_switches[season_number].set_value(True)
                    season_switches[season_number].disable()
                return
            
            with ui.dialog() as dialog, ui.card():
                ui.label(title)
                ui.switch(
                    "Tout sélectionner",
                    value=False,
                    on_change=lambda e: toggle_all_seasons(bool(e.value), managed_seasons),
                ).props("size=md")
                for i in range(season_count):
                    season_number = i + 1
                    season_switches[season_number] = ui.switch(
                        f"Saison {season_number}",
                        value=False,
                        on_change=lambda e, i=season_number: selected_seasons.__setitem__(
                            i, bool(e.value)
                        ),
                    ).props("size=md")
                disable_managed_seasons(managed_seasons=managed_seasons, season_switches=season_switches)
                ui.button("print", on_click=lambda: print(selected_seasons))
                request_btn = (
                    ui.button("Vérification de la disponibilité...",
                              icon="hourglass_empty")
                    .props("size=md")
                    .classes("bg-primary text-white font-semibold px-4")
                )
                request_btn.disable()
                ui.button("Fermer", on_click=dialog.close).props(
                    "size=md").classes("bg-gray-500 text-white font-semibold px-4")
            dialog.on("show", lambda _, mi=tmdb_id, r=request_btn, sc=season_count:
                      update_dialog_show(mi, sc, r))
            dialog.open()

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
                                    lambda e, mi=media_id, mt=media_type, sc=season_count: open_dialog_show(
                                        mi, mt, sc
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

                            # legacy 0

                return

        with base_layout(title="ReMan - Recherche"):
            with ui.row().classes("w-full max-w-3xl mx-auto items-center"):
                search_bar = ui.input().classes("flex-1")
                search_bar.on("keydown.enter", handle_search)
                ui.button(icon="search", on_click=handle_search).classes(
                    "align-vertical"
                )

            await display_results()


# legacy 0
# # check availability button
# check_btn = (
#     ui.button(
#         "Check availability",
#         icon="search",
#     )
#     .props("size=md")
#     .classes("bg-primary text-white font-semibold px-4")
# )

# # request button, disabled by default
# request_btn = (
#     ui.button("Request", icon="cloud_download")
#     .props("size=md")
#     .classes("bg-primary text-white font-semibold px-4")
# )

# # if tv_show, dropdown select for seasons
# if media_type == "tv":
#     seasons = [
#         f"S{i+1}" for i in range(season_count)]
#     ui.select(seasons, multiple=True, label='Sélectionner les saisons', clearable=True) \
#         .classes('w-64').props('use-chips')

#     check_btn.on(
#         "click",
#         lambda e, mi=media_id, r=request_btn, mt=media_type: handle_check_click(
#             mi, r, mt
#         ),
#     )
#     request_btn.disable()
#     request_btn.on(
#         "click",
#         lambda e, mi=media_id, r=request_btn: handle_request_click_show(
#             mi, r
#         ),
#     )

# elif media_type == "movie":
#     check_btn.on(
#         "click",
#         lambda e, mi=media_id, r=request_btn, mt=media_type: handle_check_click(
#             mi, r, mt
#         ),
#     )
#     request_btn.disable()
#     request_btn.on(
#         "click",
#         lambda e, mi=media_id, r=request_btn: handle_request_click_movie(
#             mi, r
#         ),
#     )


# legacy 1
# async def handle_request_click_movie(tmdb_id: int, request_btn: ui.button) -> None:
#     request_btn.disable()
#         ui.notify(
#             "Lancement du téléchargement...",
#             color="primary",
#             icon="hourglass_empty",
#             )
#         headers = {"X-Api-Key": RADARR_API_KEY,
#                     "Content-Type": "application/json"}

#         async with httpx.AsyncClient() as client:
#             try:
#                 lookup_url = f"{RADARR_URL}/api/v3/movie/lookup"
#                 res = await client.get(
#                     lookup_url,
#                     headers=headers,
#                     params={"term": f"tmdb:{tmdb_id}"},
#                     timeout=5.0,
#                 )
#                 if res.status_code != 200 or not res.json():
#                     ui.notify("Erreur lors du téléchargement",
#                                 color="negative")
#                     return

#                 movie_data = res.json()[0]

#                 payload = {
#                     "title": movie_data.get("title"),
#                     "tmdbId": movie_data.get("tmdbId"),
#                     "titleslug": movie_data.get("titleSlug"),
#                     "images": movie_data.get("images"),
#                     "year": movie_data.get("year"),
#                     "rootFolderPath": ROOT_FOLDER_MOVIES,
#                     "qualityProfileId": 1,
#                     "monitored": True,
#                     "addOptions": {"searchForMovie": True},
#                 }

#                 if "id" in movie_data:
#                     movie_data["monitored"] = True
#                     movie_id = movie_data["id"]
#                     await client.put(
#                         f"{RADARR_URL}/api/v3/movie",
#                         headers=headers,
#                         json=movie_data,
#                         timeout=5.0,
#                     )
#                     await client.post(
#                         f"{RADARR_URL}/api/v3/command",
#                         headers=headers,
#                         json={"name": "MoviesSearch",
#                                 "movieIds": [movie_id]},
#                         timeout=3.0,
#                     )
#                 else:
#                     await client.post(
#                         f"{RADARR_URL}/api/v3/movie",
#                         headers=headers,
#                         json=payload,
#                         timeout=5.0,
#                     )

#             except Exception:
#                 request_btn.enable()
#                 ui.notify(
#                     "Erreur lors de la finalisation du téléchargement.",
#                     color="negative",
#                 )
#         return


# legacy 2
# async def handle_check_click(tmdb_id: int, request_btn: ui.button, media_type: str) -> None:
#     if media_type == "movie":
#         print("Checking availability for movie with tmdb_id:", tmdb_id)
#         availability_status = await check_availability_movie(tmdb_id)
#     else:
#         print("Checking availability for show with tmdb_id:", tmdb_id)
#         availability_status = await check_availability_show(tmdb_id, seasons=[])
#     media = "Film" if media_type == "movie" else "Série"
#     match availability_status:
#         case -1:
#             ui.notify(
#                 "Erreur lors de la vérification de la disponibilité",
#                 color="negative",
#             )
#         case 0:
#             ui.notify(f"{media} déjà disponible", color="positive")
#         case 1:
#             ui.notify(f"{media} déjà en attente", color="warning")
#         case 2:
#             ui.notify(f"{media} disponible au téléchargement",
#                         color="positive")
#             request_btn.enable()
#         case 3:
#             ui.notify(f"{media} indisponible au téléchargement",
#                         color="warning")
#     return
