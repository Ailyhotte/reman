import asyncio

import httpx
from nicegui import app, ui

from api_client import fetch_tmdb_results, fetch_tmdb_details
from layout import base_layout
from radarr import check_availability_radarr, search_releases_radarr

TMDB_API_KEY = "c9d6bde1ee2774413d1779d0b9fc9ed1"
RADARR_URL = "https://radarr.legrobato.site"
RADARR_API_KEY = "3cc425e6e967491ea51e99d7fddfaf55"
ROOT_FOLDER_MOVIES = "/data/media/movies"
SONARR_URL = "https://sonarr.legrobato.site"
SONARR_API_KEY = "8f6496b40e464dacb9ff9b210a7231ce"
ROOT_FOLDER_SHOWS = "/data/media/tv_shows"

RADARR_HEADERS = {"X-Api-Key": RADARR_API_KEY, "Content-Type": "application/json"}

SONARR_HEADERS = {"X-Api-Key": SONARR_API_KEY, "Content-Type": "application/json"}


def format_size_gib(size_bytes: int) -> str:
    return f"{size_bytes / (1024 ** 3):.1f} GB"


def search_page() -> None:
    @ui.page("/")
    async def search() -> None:
        if "search_results" not in app.storage.user:
            app.storage.user["search_results"] = []

        async def handle_search() -> None:
            search_query = (search_bar.value or "").strip()
            if not search_query:
                ui.notify("Veuillez entrer un titre à rechercher", color="negative")
                return
            app.storage.user["search_results"] = await fetch_tmdb_results(search_query)
            display_results.refresh()
            return

        ###################
        # MOVIES / RADARR #
        ###################

        # async def update_dialog_movie(tmdb_id: int, request_btn: ui.button) -> None:
        #     print("Checking availability for movie with tmdb_id:", tmdb_id)
        #     availability_status = await check_availability_movie(tmdb_id)
        #     match availability_status:
        #         case -1:
        #             request_btn.set_text("Indisponible")
        #             request_btn.set_background_color("red")
        #             request_btn.set_icon("error")
        #             request_btn.disable()
        #             return
        #         case 0:
        #             request_btn.set_text("Déjà disponible")
        #             request_btn.set_background_color("green")
        #             request_btn.set_icon("check")
        #             request_btn.disable()
        #             return
        #         case 1:match
        #             request_btn.set_text("Déjà en attente")
        #             request_btn.set_background_color("orange")
        #             request_btn.set_icon("hourglass_empty")
        #             request_btn.disable()
        #             return
        #         case 2:
        #             request_btn.set_text("Télécharger")
        #             request_btn.set_background_color("blue")
        #             request_btn.set_icon("cloud_download")
        #             request_btn.enable()
        #         case 3:
        #             request_btn.set_text("Indisponible")
        #             request_btn.set_background_color("red")
        #             request_btn.set_icon("error")
        #             request_btn.disable()
        #     return

        async def open_dialog_movie(media) -> None:
            # details = await fetch_tmdb_details(media_type, tmdb_id)
            movie_id = await check_availability_radarr(media=media)
            match movie_id:
                case -1, None:
                    ui.notify("Erreur lors de la récupération des informations")
                    return
                case -5:
                    ui.notify("Le film est déjà téléchargé et disponible")
                    return
                case _:
                    ui.notify("Recherche du film...")

            releases = await search_releases_radarr(movie_id=movie_id)  # type: ignore
            if not releases:
                ui.notify("Pas de fichiers trouvés pour le moment")
                return
            with ui.column().classes("w-full max-w-3xl mx-auto items-center"):
                for r in releases:
                    with ui.card().classes(
                        "w-full items-center flex-row justify-between relative p-4"
                    ):
                        ui.label(r.get("title"))
                        r.get("quality", {}).get("quality", {}).get("name", "Inconnue")
                        format_size_gib(r.get("size", 0))
                        r.get("seeders")

            with ui.dialog() as dialog, ui.card():
                ui.label(title).classes("text-xl font-bold")
                automatic_choice_button = ui.button(
                    "Téléchargement automatique", on_click=None
                )

                request_btn = (
                    ui.button(
                        "Button template 1",
                        icon="hourglass_empty",
                        on_click=lambda e, mi=tmdb_id: download_movie(mi),
                    )
                    .props("size=md")
                    .classes("bg-primary text-white font-semibold px-4")
                )
                request_btn.disable()
                ui.button("Fermer", on_click=dialog.close).props("size=md").classes(
                    "bg-gray-500 text-white font-semibold px-4"
                )

            dialog.on(
                "show", lambda _, mi=tmdb_id, r=request_btn: update_dialog_movie(mi, r)
            )
            dialog.open()

        ###################
        # SHOWS / SONARR  #
        ###################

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

                        btn = ui.button(icon="hourglass_empty").props("size=md flat")
                        btn.disable()
                        season_buttons[season_num] = btn

                ui.button("Fermer", on_click=dialog.close).classes(
                    "mt-4 bg-gray-500 text-white w-full"
                )

            dialog.open()
            asyncio.create_task(process_dialog_buttons(tmdb_id, season_buttons))

        @ui.refreshable
        async def display_results() -> None:
            search_results = app.storage.user["search_results"]
            if not search_results:
                ui.label("Aucun résultat pour cette recherche")
                return

            with ui.column().classes("w-full max-w-3xl mx-auto items-center"):
                for media in search_results[:10]:
                    media_type = media.get("media_type")

                    if media_type == "movie":
                        display_title = media.get("title")
                        release_date = media.get("release_date", "Inconnue")
                        badge_label, badge_color = "FILM", "bg-red-500"
                    elif media_type == "tv":
                        display_title = media.get("name")
                        release_date = media.get("first_air_date", "Inconnue")
                        details = await fetch_tmdb_details(media_type, media)
                        season_count = details.get("number_of_seasons", 0)
                        badge_label, badge_color = "SÉRIE", "bg-purple-500"
                    else:
                        continue

                    # cards with poster, title, release date, overview and buttons
                    with ui.card().classes(
                        "w-full items-center flex-row justify-between relative p-4"
                    ):
                        # label film or série
                        ui.label(badge_label).classes(
                            f"absolute top-1 right-1 {badge_color} text-white text-xs font-bold rounded font-black tracking-wider uppercase px-2 py-1"
                        )

                        # poster image
                        with ui.row().classes("flex-1 items-center gap-4 min-w-0"):
                            if media.get("poster_path"):
                                poster_url = f"https://image.tmdb.org/t/p/w92{media['poster_path']}"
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
                                    media.get("overview", "Pas de résumé disponible.")
                                ).classes("text-sm text-gray-600 line-clamp-2")

                        # column for the buttons
                        with ui.column().classes(
                            "justify-center items-center flex-shrink-0 pl-4 gap-2"
                        ):

                            # open details dialog button
                            if media_type == "tv":
                                ui.button(
                                    "Télécharger",
                                    icon="download",
                                ).props("size=md").classes(
                                    "bg-gray-500 text-white font-semibold px-4"
                                ).on(
                                    "click",
                                    lambda e, m=media, sc=season_count: open_dialog_show(
                                        m, sc
                                    ),
                                )
                            elif media_type == "movie":
                                ui.button(
                                    "Télécharger",
                                    icon="download",
                                ).props("size=md").classes(
                                    "bg-gray-500 text-white font-semibold px-4"
                                ).on(
                                    "click",
                                    lambda e, m=media: open_dialog_movie(m),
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
