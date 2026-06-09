# search.py
from layout import base_layout
import httpx
from nicegui import app, ui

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


def search_page() -> None:
    @ui.page("/")
    async def search() -> None:
        if "search_results" not in app.storage.user:
            app.storage.user["search_results"] = []

        async def handle_search() -> None:
            search_query = search_bar.value.strip()
            if not search_query:
                ui.notify("Veuillez entrer un titre à rechercher", color="negative")
                return
            app.storage.user["search_results"] = await fetch_tmdb_results(search_query)
            display_results.refresh()
            return

        async def check_availability(tmdb_id: int) -> None:
            # -1 : error
            # 0 : already downloaded / in jellyfin
            # 1 : not downloaded but already monitored in radarr
            # 2 : not downloaded and available for downloading
            # 3 : not downloaded and not available for downloading
            print("checking availability for tmdb_id:", tmdb_id)
            headers = {"X-Api-Key": RADARR_API_KEY, "Content-Type": "application/json"}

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
                    print("Movie found in radarr lookup:", response.json())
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

        async def handle_check_click(tmdb_id: int, request_btn: ui.button) -> None:
            availability_status = await check_availability(tmdb_id)
            match availability_status:
                case -1:
                    ui.notify(
                        "Erreur lors de la vérification de la disponibilité",
                        color="negative",
                    )
                case 0:
                    ui.notify("Film déjà disponible", color="positive")
                case 1:
                    ui.notify("Film déjà en attente", color="warning")
                case 2:
                    ui.notify("Film disponible au téléchargement", color="positive")
                    request_btn.enable()
                case 3:
                    ui.notify("Film indisponible au téléchargement", color="warning")
            return

        async def handle_request_click(tmdb_id: int, request_btn: ui.button) -> None:
            request_btn.disable()
            ui.notify(
                "Lancement du téléchargement...",
                color="primary",
                icon="hourglass_empty",
            )
            headers = {"X-Api-Key": RADARR_API_KEY, "Content-Type": "application/json"}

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
                        ui.notify("Erreur lors du téléchargement", color="negative")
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
                            json={"name": "MoviesSearch", "movieIds": [movie_id]},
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
                    request_btn.enable()
                    ui.notify(
                        "Erreur lors de la finalisation du téléchargement.",
                        color="negative",
                    )
            return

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
                                    item.get("overview", "Pas de résumé disponible.")
                                ).classes("text-sm text-gray-600 line-clamp-2")

                        # column for the buttons
                        with ui.column().classes(
                            "justify-center items-center flex-shrink-0 pl-4 gap-2"
                        ):

                            # check availability button
                            check_button = (
                                ui.button(
                                    "Check availability",
                                    icon="search",
                                )
                                .props("size=md")
                                .classes("bg-primary text-white font-semibold px-4")
                            )

                            # request button, disabled by default
                            request_btn = (
                                ui.button("Request", icon="cloud_download")
                                .props("size=md")
                                .classes("bg-primary text-white font-semibold px-4")
                            )

                            check_button.on(
                                "click",
                                lambda mi=media_id, rb=request_btn: handle_check_click(
                                    mi, rb
                                ),
                            )
                            request_btn.disable()
                            request_btn.on(
                                "click",
                                lambda mi=media_id, rb=request_btn: handle_request_click(
                                    mi, rb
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
