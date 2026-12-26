from nicegui import app, ui

from api_client import ApiError, fetch_tmdb_results
from layout import base_layout
from radarr import (
    auto_download_movie_radarr,
    grab_release_radarr,
    lookup_radarr_movie,
    search_releases_radarr,
)
from sonarr import (
    auto_download_season_sonarr,
    grab_release_sonarr,
    lookup_sonarr_seasons,
    lookup_sonarr_serie,
    search_releases_season_sonarr,
)


def format_size_gib(size_bytes: int) -> str:
    return f"{size_bytes / (1024 ** 3):.1f} GB"


async def handle_grab(
    release: dict,
    media_type: str,
    btn: ui.button,
    serie_id: int | None = None,
    season_number: int | None = None,
) -> None:
    btn.disable()
    try:
        if media_type == "movie":
            await grab_release_radarr(release=release)
        else:
            if serie_id and season_number:
                await grab_release_sonarr(
                    release=release, serie_id=serie_id, season_number=season_number
                )
            else:
                ui.notify("Erreur de la récupération du fichier", type="negative")
                return
        ui.notify("Release envoyée au téléchargement", type="positive")
    except Exception as exc:  # noqa: BLE001
        ui.notify(f"Échec du grab : {exc}", type="negative")


async def handle_automatic_grab(
    media_id: int,
    media_type: str,
    dialog: ui.dialog,
    btn: ui.button,
    season_number: int | None = None,
) -> None:
    btn.disable()
    try:
        if media_type == "movie":
            await auto_download_movie_radarr(movie_id=media_id)
        else:
            if season_number:
                res = await auto_download_season_sonarr(
                    series_id=media_id, season_number=season_number
                )
                print(res)
        ui.notify("Téléchargement lancé", type="positive")
        dialog.close()
    except ApiError as exc:
        short_msg = str(exc).splitlines()[0]
        ui.notify(f"Échec : {short_msg}", type="negative")
    finally:
        btn.enable()


async def open_dialog_season(
    serie_id: int,
    season_number: int,
    parent_dialog: ui.dialog,
    serie_title: str | None = None,
) -> None:
    releases = await search_releases_season_sonarr(
        serie_id=serie_id, season_number=season_number
    )
    if not releases:
        ui.notify("Pas de fichiers trouvés pour le moment", type="negative")
        parent_dialog.close()
        return

    header_title = (
        f"{serie_title} — Saison {season_number}"
        if serie_title
        else f"Saison {season_number}"
    )

    with (
        ui.dialog() as dialog,
        ui.card().classes(
            "w-[95vw] max-w-6xl h-[88vh] flex flex-col overflow-hidden p-5 gap-4"
        ),
    ):
        # Barre d'actions fixe
        with ui.row().classes("w-full shrink-0 items-center justify-between gap-3"):
            ui.label(header_title).classes("text-lg font-bold truncate")

            auto_btn = (
                ui.button("Téléchargement automatique", icon="download")
                .props("unelevated")
                .classes("bg-gray-700 text-white font-semibold px-4")
            )

            async def _on_auto_grab(
                e, s_id=serie_id, s_num=season_number, dlg=dialog
            ) -> None:
                await handle_automatic_grab(
                    media_id=s_id,
                    media_type="serie",
                    season_number=s_num,
                    btn=e.sender,
                    dialog=dlg,
                )

            auto_btn.on_click(_on_auto_grab)
            ui.button(icon="close", on_click=dialog.close).props("flat round")

        # Détails / releases
        with ui.expansion("Détails des torrents", value=False).classes(
            "w-full flex-1 min-h-0 flex flex-col"
        ):
            # En-tête aligné sur la grille des cartes
            with ui.row().classes(
                "w-full shrink-0 grid grid-cols-[minmax(0,1fr)_8rem_6rem_5rem_3.5rem] "
                "items-center gap-3 px-4 py-2 font-semibold text-xs uppercase tracking-wider text-gray-500"
            ):
                ui.label("Torrent").classes("min-w-0")
                ui.label("Qualité").classes("whitespace-nowrap")
                ui.label("Taille").classes("whitespace-nowrap")
                ui.label("Seeders").classes("whitespace-nowrap text-right")
                ui.label("").classes("w-8")

            # Liste scrollable
            with ui.column().classes(
                "w-full flex-1 min-h-0 overflow-y-auto gap-2 pr-1"
            ):
                for r in releases:
                    title = r.get("title") or "Sans titre"
                    quality = _extract_quality_name(r)
                    size = format_size_gib(r.get("size", 0))
                    seeders = r.get("seeders", 0)
                    seeders_cls = (
                        "text-emerald-600 font-semibold"
                        if seeders and seeders > 0
                        else "text-gray-400"
                    )

                    with (
                        ui.card()
                        .props("flat")
                        .classes(
                            "w-full shrink-0 grid grid-cols-[minmax(0,1fr)_8rem_6rem_5rem_3.5rem] "
                            "items-center gap-3 px-4 py-3 border border-gray-500 shadow-none"
                        )
                    ):
                        ui.label(title).classes("min-w-0 truncate").tooltip(title)
                        ui.badge(quality, color="grey-7").props("outline").classes(
                            "w-fit"
                        )
                        ui.label(size).classes(
                            "whitespace-nowrap text-sm text-gray-700"
                        )
                        ui.label(str(seeders)).classes(
                            f"whitespace-nowrap text-sm text-right {seeders_cls}"
                        )

                        grab_btn = ui.button(icon="download").props("flat dense round")

                        async def _on_grab(
                            e, rel=r, b=grab_btn, s_id=serie_id, s_num=season_number
                        ) -> None:
                            await handle_grab(
                                release=rel,
                                media_type="serie",
                                serie_id=s_id,
                                season_number=s_num,
                                btn=b,
                            )

                        grab_btn.on_click(_on_grab)

    parent_dialog.close()
    dialog.open()


async def open_dialog_serie(media: int) -> None:
    serie_id = await lookup_sonarr_serie(media=media)
    if not serie_id:
        ui.notify("Erreur lors de la récupération des informations", type="negative")
        return
    res = await lookup_sonarr_seasons(serie_id=serie_id)
    if not res:
        ui.notify("Erreur lors de la récupération des informations", type="negative")
        return
    downloaded_seasons, season_count = res

    with (
        ui.dialog() as dialog,
        ui.card().classes(
            "w-[95vw] max-w-6xl h-[88vh] flex flex-col overflow-hidden p-6 gap-4"
        ),
    ):
        # En-tête fixe
        with ui.row().classes(
            "w-full shrink-0 items-center justify-between border-b pb-3"
        ):
            with ui.column().classes("gap-0.5"):
                ui.label("Sélection de la saison").classes("text-xl font-bold")
                ui.label(
                    f"{len(downloaded_seasons)} / {season_count} saison(s) disponible(s)"
                ).classes("text-xs text-gray-500")
            ui.button(icon="close", on_click=dialog.close).props("flat round")

        # Zone scrollable dédiée (fonctionne même avec 20+ saisons)
        with ui.column().classes(  # noqa: SIM117
            "w-full flex-1 min-h-0 overflow-y-auto pr-2"
        ):
            with ui.grid().classes(
                "w-full grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3"
            ):
                for i in range(1, season_count + 1):
                    is_downloaded = i in downloaded_seasons

                    card_classes = (
                        "w-full p-4 flex-row items-center justify-between border "
                        + (
                            "bg-emerald-50/70 border-emerald-300"
                            if is_downloaded
                            else "bg-white border-gray-200 hover:border-gray-300"
                        )
                    )

                    with ui.card().classes(card_classes):
                        with ui.column().classes("gap-1 min-w-0"):
                            ui.label(f"Saison {i}").classes(
                                "text-base font-bold text-gray-900"
                            )
                            if is_downloaded:
                                ui.badge("Disponible", color="positive").props(
                                    "outline"
                                )
                            else:
                                ui.label("À télécharger").classes(
                                    "text-xs text-gray-500"
                                )

                        if is_downloaded:
                            ui.button(icon="check_circle").props(
                                "flat round color=positive"
                            ).disable()
                        else:
                            btn = (
                                ui.button("Choisir", icon="download")
                                .props("size=sm unelevated")
                                .classes("bg-gray-700 text-white font-semibold px-3")
                            )

                            async def _on_click(
                                _, s_id=serie_id, season_num=i, dlg=dialog
                            ) -> None:
                                await open_dialog_season(
                                    serie_id=s_id,
                                    season_number=season_num,
                                    parent_dialog=dlg,
                                )

                            btn.on_click(_on_click)

    dialog.open()


def _extract_quality_name(release: dict) -> str:
    quality_block = release.get("quality") or {}
    quality_info = quality_block.get("quality") or {}
    return quality_info.get("name") or "Inconnue"


async def open_dialog_movie(media: dict) -> None:
    movie_id = await lookup_radarr_movie(media=media)
    if movie_id is None:
        ui.notify("Erreur lors de la récupération des informations", type="negative")
        return
    if movie_id == -5:
        ui.notify("Le film est déjà téléchargé et disponible", type="positive")
        return

    ui.notify("Recherche du film...", type="info")
    releases = await search_releases_radarr(movie_id=movie_id)
    if not releases:
        ui.notify("Pas de fichiers trouvés pour le moment", type="warning")
        return

    title_media = media.get("title") or "Film"

    with (
        ui.dialog() as dialog,
        ui.card().classes(
            "w-[95vw] max-w-6xl h-[88vh] flex flex-col overflow-hidden p-5 gap-4"
        ),
    ):
        # Barre d'actions fixe
        with ui.row().classes("w-full shrink-0 items-center justify-between"):
            # with ui.column().classes("gap-0.5 min-w-0"):
            ui.label(title_media).classes("text-lg font-bold truncate")

            auto_btn = (
                ui.button("Téléchargement automatique", icon="download")
                .props("unelevated")
                .classes("bg-gray-700 text-white font-semibold px-4")
            )

            async def _on_auto_grab(e, m_id=movie_id, dlg=dialog) -> None:
                await handle_automatic_grab(
                    media_id=m_id,
                    media_type="movie",
                    btn=e.sender,
                    dialog=dlg,
                )

            auto_btn.on_click(_on_auto_grab)
            ui.button(icon="close", on_click=dialog.close).props("flat round")

        # Détails / releases
        with ui.expansion("Détails des torrents", value=False).classes(
            "w-full flex-1 min-h-0 flex flex-col"
        ):
            # En-tête aligné sur la grille des cartes
            with ui.row().classes(
                "w-full shrink-0 grid grid-cols-[minmax(0,1fr)_8rem_6rem_5rem_3.5rem] "
                "items-center gap-3 px-4 py-2 font-semibold text-xs uppercase tracking-wider text-gray-500"
            ):
                ui.label("Torrent").classes("min-w-0")
                ui.label("Qualité").classes("whitespace-nowrap")
                ui.label("Taille").classes("whitespace-nowrap")
                ui.label("Seeders").classes("whitespace-nowrap text-right")
                ui.label("").classes("w-8")

            # Liste scrollable
            with ui.column().classes(
                "w-full flex-1 min-h-0 overflow-y-auto gap-2 pr-1"
            ):
                for r in releases:
                    title = r.get("title") or "Sans titre"
                    quality = _extract_quality_name(r)
                    size = format_size_gib(r.get("size", 0))
                    seeders = r.get("seeders", 0)
                    seeders_cls = (
                        "text-emerald-600 font-semibold"
                        if seeders and seeders > 0
                        else "text-gray-400"
                    )

                    with ui.card().classes(
                        "w-full shrink-0 grid grid-cols-[minmax(0,1fr)_8rem_6rem_5rem_3.5rem] "
                        "items-center gap-3 px-4 py-3 border border-gray-500 shadow-none"
                    ):
                        ui.label(title).classes("min-w-0 truncate").tooltip(title)
                        ui.badge(quality, color="grey-7").props("outline").classes(
                            "w-fit"
                        )
                        ui.label(size).classes(
                            "whitespace-nowrap text-sm text-gray-700"
                        )
                        ui.label(str(seeders)).classes(
                            f"whitespace-nowrap text-sm text-right {seeders_cls}"
                        )

                        grab_btn = ui.button(icon="download").props("flat dense round")

                        async def _on_grab(e, rel=r, b=grab_btn) -> None:
                            await handle_grab(
                                release=rel,
                                media_type="movie",
                                btn=b,
                            )

                        grab_btn.on_click(_on_grab)

    dialog.open()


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

        @ui.refreshable
        async def display_results() -> None:
            handlers = {
                "tv": open_dialog_serie,
                "movie": open_dialog_movie,
            }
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
                            handler = handlers.get(media_type)
                            if handler is not None:
                                ui.button("Télécharger", icon="download").props(
                                    "size=md"
                                ).classes(
                                    "bg-gray-500 text-white font-semibold px-4"
                                ).on(
                                    "click", lambda _, m=media, fn=handler: fn(m)
                                )

        with base_layout(title="ReMan - Recherche"):
            with ui.row().classes("w-full max-w-3xl mx-auto items-center"):
                search_bar = ui.input().classes("flex-1")
                search_bar.on("keydown.enter", handle_search)
                ui.button(icon="search", on_click=handle_search).classes(
                    "align-vertical"
                )

            await display_results()
