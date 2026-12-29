from nicegui import ui

# from components.downloads_panel import render_downloads_panel
# from components.favorites_panel import render_favorites_panel
from components.search_panel import render_search_panel
from layout import base_layout


def home_page() -> None:
    @ui.page("/")
    async def home() -> None:
        with base_layout(title="ReMan"):  # noqa: SIM117
            with ui.grid().classes(
                "w-full grid-cols-1 lg:grid-cols-12 gap-4 items-start"
            ):
                with ui.column().classes("lg:col-span-3 w-full"):
                    a = 1
                    # await render_search_panel()

                with ui.column().classes("lg:col-span-6 w-full"):
                    await render_search_panel()

                with ui.column().classes("lg:col-span-3 w-full"):
                    a = 1
                    # await render_search_panel()
