# main.py
from fastapi import Request
from fastapi.responses import RedirectResponse
from nicegui import app, ui
from starlette.middleware.base import BaseHTTPMiddleware

import config  # noqa: F401 # load .env and validate the variables on launch
from pages.home import home_page
from pages.login import login_page

login_page()
home_page()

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


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(storage_secret="un_secret_tres_long_et_securise_12345")
