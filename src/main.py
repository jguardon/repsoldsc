from __future__ import annotations

import sys

import flet as ft

from views.home_view import APP_TITLE, HomeView


def main(page: ft.Page) -> None:
    page.title = APP_TITLE
    page.padding = 0
    if sys.platform == "win32":
        # Flet only applies Window.icon on Windows and requires an .ico file.
        # Built apps already embed the icon from assets/icon.svg.
        page.window.icon = "icon.ico"
    page.render(HomeView)


if __name__ == "__main__":
    ft.run(main)
