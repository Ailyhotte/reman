#!/usr/bin/env python3

from fastapi import Request
from fastapi.responses import RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware
import httpx

from nicegui import app, ui

JELLYFIN_URL = "https://jellyfin.legrobato.site"
TMDB_API_KEY = "c9d6bde1ee2774413d1779d0b9fc9ed1"
RADARR_URL = "https://radarr.legrobato.site"
RADARR_API_KEY = "3cc425e6e967491ea51e99d7fddfaf55"
ROOT_FOLDER_MOVIES = "/data/media/movies"

# top-level static routes like /favicon.ico must be unrestricted, otherwise the middleware redirects them to /login
unrestricted_page_routes = {"/favicon.ico", "/login"}


@app.add_middleware
class AuthMiddleware(BaseHTTPMiddleware):
    """This middleware restricts access to all NiceGUI pages.

    It redirects the user to the login page if they are not authenticated.
    """

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if (
            app.storage.user.get("authenticated")
            or path in unrestricted_page_routes
            or path.startswith("/_nicegui")
        ):
            return await call_next(request)
        return RedirectResponse(f"/login?redirect_to={path}")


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


def base_layout(title: str):
    def logout() -> None:
        app.storage.user.clear()
        ui.navigate.to("/login")

    with ui.header().classes("justify-between items-center"):
        ui.label(title)
        with ui.row().classes("items-center"):
            ui.label(f"{app.storage.user.get('username', 'Inconnu')}").classes(
                "text-lg font-bold"
            )
            ui.button(on_click=logout, icon="logout")


@ui.page("/login")
def login(redirect_to: str = "/") -> RedirectResponse | None:
    if app.storage.user.get("authenticated"):
        return RedirectResponse("/")

    async def try_login_jellyfin() -> None:
        payload = {"Username": username.value, "Pw": password.value}

        headers = {
            "Content-Type": "application/json",
            "X-Emby-Authorization": (
                "MediaBrowser "
                'Client="ReMa", '
                'Device="ServeurWeb", '
                'DeviceId="python-app", '
                'Version="1.0.0"'
            ),
        }

        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    f"{JELLYFIN_URL}/Users/AuthenticateByName",
                    json=payload,
                    headers=headers,
                    timeout=5.0,
                )
                if response.status_code == 200:
                    data = response.json()
                    app.storage.user.update(
                        username=data["User"]["Name"], authenticated=True
                    )
                    logout_headers = {
                        "X-Emby-Token": data["AccessToken"],
                        "X-Emby-Authorization": headers["X-Emby-Authorization"],
                    }
                    try:
                        await client.post(
                            f"{JELLYFIN_URL}/Sessions/Logout",
                            headers=logout_headers,
                            timeout=2.0,
                        )
                    except httpx.RequestError:
                        pass

                    ui.navigate.to(redirect_to)
                else:
                    ui.notify(
                        "Mauvais nom d'utilisateur ou mot de passe", color="negative"
                    )

            except httpx.RequestError:
                ui.notify(
                    f"Erreur réseau Jellyfin : Connexion impossible", color="warning"
                )

    with ui.card():
        username = (
            ui.input("Nom d'utilisateur")
            .props("autofocus")
            .on("keydown.enter", lambda: password.run_method("focus"))
        )
        password = ui.input(
            "Mot de passe", password=True, password_toggle_button=True
        ).on("keydown.enter", try_login_jellyfin)
        ui.button("Log in", on_click=try_login_jellyfin)

    return None


@ui.page("/")
async def main_page() -> None:
    base_layout(title="ReMa - Recherche")
    if "search_results" not in app.storage.user:
        app.storage.user["search_results"] = []

    async def handle_search():
        search_query = (search_bar.value or "").strip()
        app.storage.user["search_results"] = await fetch_tmdb_results(search_query)
        await results_container.refresh()

    async def check_availability(tmdb_id: int):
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
                    ui.notify(
                        f"Erreur Radarr (Code {response.status_code})", color="negative"
                    )
                    return (False, "erreur_api")

                movies = response.json()
                if not movies:
                    return (False, "Film indisponible")

                movie_data = movies[0]
                title = movie_data.get("title", "Le film")
                title += "placeholder"

                if "id" in movie_data:
                    movie_file = movie_data.get("movieFile", None)
                    is_monitored = movie_data.get("monitored", False)

                    if movie_file:
                        return (True, "disponible")
                    elif is_monitored:
                        return (True, "monitored")
                    else:
                        return (True, "unmonitored")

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

                    add_res = await client.post(
                        f"{RADARR_URL}/api/v3/movie",
                        headers=headers,
                        json=payload,
                        timeout=5.0,
                    )
                    if add_res.status_code not in [200, 201]:
                        ui.notify(
                            "Impossible d'initier le film dans Radarr.",
                            color="negative",
                        )
                        return (False, "erreur_ajout")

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

                    delete_url = f"{RADARR_URL}/api/v3/movie/{radarr_movie_id}"
                    await client.delete(
                        delete_url,
                        headers=headers,
                        params={"deleteFiles": True},
                        timeout=5.0,
                    )
                    if valid_release_found:
                        return (True, "disponible au download")
                    else:
                        return (False, "pas dispo download")

            except httpx.RequestError:
                ui.notify("Erreur de liaison avec Radarr.", color="negative")
                return (False, "erreur_reseau")

    async def handle_check_click(media_id: int, target_button: ui.button):
        """Exécute la vérification avec un loader NiceGUI corrigé."""
        # 💡 CORRECTION : On utilise ui.notification pour avoir un vrai contrôle dessus
        notification = ui.notification(timeout=None, close_button=False)
        notification.message = "Vérification de la disponibilité du film..."
        notification.spinner = True  # Affiche un spinner de chargement natif
        notification.icon = "loop"

        try:
            result = await check_availability(media_id)
            is_ready, status_type = result if isinstance(
                result, tuple) else (result, "inconnu")

            notification.dismiss()  # 👈 Ça fonctionne à coup sûr maintenant

            if is_ready:
                target_button.enable()
                if status_type in ["disponible", "monitored", "unmonitored"]:
                    ui.notify(
                        f"🍿 Film déjà indexé sur Radarr ({status_type}). Prêt à la requête !", color='positive', icon='check_circle')
                else:
                    ui.notify("✅ Release conforme trouvée ! Bouton 'Request' débloqué.",
                              color='positive', icon='cloud_done')
            else:
                target_button.disable()
                ui.notify(
                    f"❌ Impossible de valider : {status_type}", color='negative', icon='error', duration=5)

        except Exception as e:
            notification.dismiss()
            ui.notify("Une erreur est survenue pendant l'analyse.",
                      color='negative', icon='warning')

    async def request_media(tmdb_id: int):
        """Déclenchée au clic sur 'Request'. Ré-ajoute le film proprement et lance le téléchargement."""
        # 💡 CORRECTION : Même chose ici pour le bouton Request
        notification = ui.notification(timeout=None, close_button=False)
        notification.message = "Envoi de la demande à Radarr..."
        notification.spinner = True

        headers = {"X-Api-Key": RADARR_API_KEY,
                   "Content-Type": "application/json"}

        async with httpx.AsyncClient() as client:
            try:
                lookup_url = f"{RADARR_URL}/api/v3/movie/lookup"
                res = await client.get(lookup_url, headers=headers, params={"term": f"tmdb:{tmdb_id}"}, timeout=5.0)
                if res.status_code != 200 or not res.json():
                    notification.dismiss()
                    ui.notify(
                        "Erreur lors de la récupération des métadonnées de requête.", color='negative')
                    return

                movie_data = res.json()[0]
                title = movie_data.get("title", "Ce film")

                payload = {
                    "title": movie_data.get("title"),
                    "tmdbId": movie_data.get("tmdbId"),
                    "titleslug": movie_data.get("titleSlug"),
                    "images": movie_data.get("images"),
                    "year": movie_data.get("year"),
                    "rootFolderPath": ROOT_FOLDER_MOVIES,
                    "qualityProfileId": 1,
                    "monitored": True,
                    "addOptions": {
                        "searchForMovie": True
                    }
                }

                if "id" in movie_data:
                    movie_data["monitored"] = True
                    movie_id = movie_data["id"]
                    await client.put(f"{RADARR_URL}/api/v3/movie", headers=headers, json=movie_data, timeout=5.0)
                    await client.post(f"{RADARR_URL}/api/v3/command", headers=headers, json={"name": "MoviesSearch", "movieIds": [movie_id]}, timeout=3.0)
                else:
                    await client.post(f"{RADARR_URL}/api/v3/movie", headers=headers, json=payload, timeout=5.0)

                notification.dismiss()  # 👈 Fermeture propre
                ui.notify(f"🚀 '{title}' a été ajouté au téléchargement !",
                          color='positive', icon='downloading')

                await results_container.refresh()

            except Exception as e:
                notification.dismiss()
                ui.notify(
                    "Erreur de liaison lors de la finalisation du téléchargement.", color='negative')

    @ui.refreshable
    async def results_container():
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

                with ui.card().classes("w-full items-center flex-row justify-between relative p-4"):
                    tmdb_url = f"https://www.themoviedb.org/movie/{media_id}" if media_type == "movie" else f"https://www.themoviedb.org/tv/{media_id}"

                    ui.label(badge_label).classes(
                        f"absolute top-1 right-1 {badge_color} text-white text-xs font-bold rounded font-black tracking-wider uppercase px-2 py-1")

                    # --- BLOC INFOS ---
                    with ui.row().classes("flex-1 items-center gap-4 min-w-0"):
                        if item.get("poster_path"):
                            poster_url = f"https://image.tmdb.org/t/p/w92{item['poster_path']}"
                            ui.image(poster_url).classes(
                                "w-20 rounded shadow-sm flex-shrink-0")
                        else:
                            ui.icon("movie" if media_type == "movie" else "tv", size="80px").classes(
                                "text-gray-300 flex-shrink-0")

                        with ui.column().classes("flex-1 min-w-0 gap-1"):
                            ui.label(display_title).classes(
                                "text-lg font-bold truncate w-full")
                            ui.label(f"Sortie : {release_date}").classes(
                                "text-gray-500 text-xs")
                            ui.label(item.get("overview", "Pas de résumé disponible.")).classes(
                                "text-sm text-gray-600 line-clamp-2")

                    # --- BLOC BOUTONS ---
                    with ui.column().classes("justify-center items-center flex-shrink-0 pl-4 gap-2"):

                        # 1. On crée d'abord le bouton Request (désactivé par défaut)
                        # On retire 'disable=true' des props et on utilise la propriété python .disable de NiceGUI
                        request_btn = ui.button(
                            "Request",
                            on_click=lambda e, mi=media_id: request_media(mi),
                            # Tu avais mis 'search', cloud_download est plus adapté pour une requête !
                            icon="cloud_download"
                        ).props("size=md").classes("bg-primary text-white font-semibold px-4")
                        request_btn.disable()  # 👈 Il démarre désactivé ici

                        # 2. On crée le bouton Check, et on lui passe la référence de 'request_btn'
                        ui.button(
                            "Check availability",
                            on_click=lambda e, mi=media_id, rb=request_btn: handle_check_click(
                                mi, rb),
                            icon="search",
                        ).props("size=md").classes("bg-primary text-white font-semibold px-4")

    with ui.row().classes("w-full max-w-3xl mx-auto items-center"):
        search_bar = ui.input().classes("flex-1")
        search_bar.on("keydown.enter", handle_search)
        ui.button(icon="search", on_click=handle_search).classes(
            "align-vertical")

    await results_container()


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(storage_secret="mysecretkey")

# def base_layout(title: str):
#     def logout() -> None:
#         app.storage.user.clear()
#         ui.navigate.to('/login')

#     with ui.header().classes('justify-between items-center bg-primary p-4 text-white'):
#         ui.label(title).classes('text-lg font-bold')
#         with ui.row().classes('items-center'):
#             ui.label(f'Salut {app.storage.user.get("username", "Inconnu")}!')
#             ui.button(on_click=logout, icon='logout').props('flat color=white')


# @ui.page('/login')
# def login(redirect_to: str = '/') -> RedirectResponse | None:
#     if app.storage.user.get('authenticated'):
#         return RedirectResponse('/')

#     async def try_login_jellyfin() -> None:
#         payload = {
#             "Username": username.value,
#             "Pw": password.value
#         }

#         headers = {
#             "Content-Type": "application/json",
#             "X-Emby-Authorization": (
#                 'MediaBrowser '
#                 'Client="MonSeerrCustom", '
#                 'Device="ServeurWeb", '
#                 'DeviceId="python-app-123", '
#                 'Version="1.0.0"'
#             )
#         }

#         async with httpx.AsyncClient() as client:
#             try:
#                 response = await client.post(
#                     f"{JELLYFIN_URL}/Users/AuthenticateByName",
#                     json=payload,
#                     headers=headers,
#                     timeout=5.0
#                 )
#                 if response.status_code == 200:
#                     data = response.json()
#                     app.storage.user.update(username=data["User"]["Name"], authenticated=True)
#                     logout_headers = {
#                         "X-Emby-Token": data["AccessToken"],
#                         "X-Emby-Authorization": headers["X-Emby-Authorization"]
#                     }
#                     try:
#                         await client.post(f"{JELLYFIN_URL}/Sessions/Logout", headers=logout_headers, timeout=2.0)
#                     except httpx.RequestError:
#                         pass

#                     ui.navigate.to(redirect_to)
#                 else:
#                     ui.notify("Mauvais nom d'utilisateur ou mot de passe", color='negative')

#             except httpx.RequestError:
#                 ui.notify(f"Erreur réseau Jellyfin : Connexion impossible", color='warning')

#     with ui.card().classes('absolute-center items-stretch'):
#         username = ui.input("Nom d'utilisateur").props('autofocus').on('keydown.enter', lambda: password.run_method('focus'))
#         password = ui.input("Mot de passe", password=True, password_toggle_button=True).on('keydown.enter', try_login_jellyfin)
#         ui.button('Log in', on_click=try_login_jellyfin)

#     return None

# @ui.page('/')
# def main_page() -> None:
#     base_layout(title="Mon Seerr Custom - Search")

#     # 1. On récupère l'état précédent stocké dans la session de l'utilisateur (ou vide par défaut)
#     if 'last_query' not in app.storage.user:
#         app.storage.user['last_query'] = ''
#     if 'last_results' not in app.storage.user:
#         app.storage.user['last_results'] = []

#     @ui.refreshable
#     def results_container():
#         # On lit directement dans le storage utilisateur
#         search_results = app.storage.user['last_results']

#         if not search_results:
#             if app.storage.user['last_query']:
#                 ui.label("Aucun résultat pour cette recherche.").classes('text-gray-400 italic mt-4')
#             else:
#                 ui.label("Aucun résultat. Lancez une recherche !").classes('text-gray-400 italic mt-4')
#             return

#         with ui.column().classes('w-full gap-4 mt-6'):
#             for item in search_results:
#                 media_type = item.get('media_type')
#                 media_id = item.get('id')

#                 if media_type == 'movie':
#                     display_title = item.get('title')
#                     release_date = item.get('release_date', 'Inconnue')
#                     badge_label, badge_color = "FILM", "bg-blue-500"
#                 else:
#                     display_title = item.get('name')
#                     release_date = item.get('first_air_date', 'Inconnue')
#                     badge_label, badge_color = "SÉRIE", "bg-purple-500"

#                 # La carte devient un simple conteneur, plus de clic global dessus pour éviter le conflit
#                 with ui.card().classes('w-full p-4 flex-row items-center gap-4 shadow-sm relative overflow-hidden'):

#                     # Le Badge
#                     ui.label(badge_label).classes(f'absolute top-0 right-0 {badge_color} text-white text-[10px] font-bold px-2 py-0.5 rounded-bl z-10')

#                     # ZONE 1 : Tout le bloc d'info devient un bouton/lien géant vers les détails
#                     # On utilise row() avec .on('click') et cursor-pointer
#                     # Calcule l'URL officielle de TMDB selon le type de média
#                     tmdb_url = f"https://www.themoviedb.org/movie/{media_id}" if media_type == 'movie' else f"https://www.themoviedb.org/tv/{media_id}"

#                     # Au clic, on ouvre le lien dans un nouvel onglet
#                     with ui.row().classes('flex-1 items-start gap-4 cursor-pointer min-w-0').on('click', lambda url=tmdb_url: ui.navigate.to(url, new_tab=True)):
#                     #with ui.row().classes('flex-1 items-start gap-4 cursor-pointer min-w-0').on('click', lambda mt=media_type, mi=media_id: ui.navigate.to(f'/media/{mt}/{mi}')):
#                         # Poster Image
#                         if item.get('poster_path'):
#                             poster_url = f"https://image.tmdb.org/t/p/w92{item['poster_path']}"
#                             ui.image(poster_url).classes('w-20 rounded shadow-sm flex-shrink-0')
#                         else:
#                             ui.icon('movie' if media_type == 'movie' else 'live_tv', size='80px').classes('text-gray-300 flex-shrink-0')

#                         # Content Column
#                         with ui.column().classes('flex-1 min-w-0 gap-0'):
#                             ui.label(display_title).classes('text-lg font-bold truncate w-full')
#                             ui.label(f"Sortie : {release_date}").classes('text-xs text-gray-500 mb-2')
#                             ui.label(item.get('overview', 'Pas de résumé disponible.')).classes('text-sm text-gray-600 line-clamp-2')

#                     # ZONE 2 : Le bouton Request est COMPLÈTEMENT ISOLÉ en dehors de la zone cliquable
#                     with ui.column().classes('justify-center items-center flex-shrink-0 pl-2'):
#                         ui.button(
#                             'Check availability',
#                             on_click=lambda title=display_title: ui.notify(f"Demande enregistrée pour : {title}", color='positive', icon='cloud_download'),
#                             icon='download'
#                         ).props('size=md').classes('px-4 bg-secondary text-white font-semibold')

#     async def handle_search():
#         search_query = search_input.value.strip()
#         if not search_query:
#             ui.notify("Veuillez entrer un titre à rechercher", color='warning')
#             return

#         # On sauvegarde la requête et les résultats dans le storage persistent de l'user
#         app.storage.user['last_query'] = search_query
#         app.storage.user['last_results'] = await fetch_tmdb_results(search_query)

#         results_container.refresh()

#     # Layout Elements
#     with ui.column().classes('w-full p-8 max-w-3xl mx-auto items-center'):
#         ui.label('Que cherchez-vous aujourd\'hui ?').classes('text-2xl font-bold mb-4')

#         # On pré-remplit l'input avec la dernière recherche si elle existe
#         search_input = ui.input(
#             label='Films, séries...',
#             value=app.storage.user['last_query']
#         ).props('outlined rounded clearable').classes('w-full text-lg')

#         search_input.on('keydown.enter', handle_search)
#         ui.button('Rechercher', on_click=handle_search).classes('mt-4 px-6')

#         # Affiche la liste (se chargera automatiquement au "Retour" si des données existent)
#         results_container()

# @ui.page('/media/{media_type}/{media_id}')
# def details_page(media_type: str, media_id: int) -> None:
#     base_layout(title=f"Détails du {media_type.capitalize()}")

#     with ui.column().classes('w-full p-8 max-w-3xl mx-auto items-center'):
#         with ui.card().classes('w-full p-6 shadow-md items-center text-center'):
#             ui.icon('movie' if media_type == 'movie' else 'live_tv', size='96px').classes('text-primary')
#             ui.label(f"Fiche détaillée ({media_type.upper()})").classes('text-2xl font-bold mt-4')

#             with ui.badge().classes('p-2 text-sm mt-2'):
#                 ui.label(f"ID TMDB : {media_id}")

#             ui.label(
#                 "C'est ici qu'on viendra brancher le deuxième call API TMDB "
#                 "pour récupérer le synopsis complet, les saisons, etc."
#             ).classes('text-sm text-gray-600 italic mt-6 max-w-md')

#             ui.button('Retour à la recherche', on_click=lambda: ui.navigate.to('/')).classes('mt-6').props('outline')

# if __name__ in {'__main__', '__mp_main__'}:
#     ui.run(storage_secret='THIS_NEEDS_TO_BE_CHANGED')
