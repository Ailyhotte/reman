import httpx
from fastapi.responses import RedirectResponse
from nicegui import app, ui

JELLYFIN_URL = "https://jellyfin.legrobato.site"


def login_page() -> None:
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
                        "Erreur réseau Jellyfin : Connexion impossible", color="warning"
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
