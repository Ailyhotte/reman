# layout.py
from contextlib import contextmanager
from nicegui import app, ui


@contextmanager
def base_layout(title: str = "ReMan"):
    # 1. Configuration de la page (Titre de l'onglet, menu, etc.)
    # ui.query('head').header(f'<title>{title}</title>')

    # 2. Le Header (Barre du haut)
    with ui.header().classes(
        "bg-primary text-white row items-center justify-between p-4"
    ):
        ui.label(title).classes("text-xl font-bold")

        # Petit bouton de déconnexion si l'utilisateur est loggé
        if app.storage.user.get("authenticated"):
            with ui.row().classes("items-center gap-4"):
                ui.label(f"Salut, {app.storage.user.get('username', 'User')}")
                ui.button(
                    icon="logout",
                    on_click=lambda: [
                        app.storage.user.update(authenticated=False),
                        ui.navigate.to("/login"),
                    ],
                ).props("flat color=white")

    # 3. Le conteneur principal (où le code de tes pages va s'injecter)
    with ui.column().classes("w-full max-w-5xl mx-auto p-4 gap-4"):
        yield  # 👈 C'est ici que le contenu spécifique de search.py va s'afficher !
