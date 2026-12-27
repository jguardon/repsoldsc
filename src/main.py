from __future__ import annotations

import flet as ft

from views.home_view import APP_TITLE, HomeView


def main(page: ft.Page) -> None:
    page.title = APP_TITLE
    page.padding = 0
    page.render(HomeView)


if __name__ == "__main__":
    ft.run(main)
