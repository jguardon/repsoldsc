from __future__ import annotations

import flet as ft
import flet_map as ftm

OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
INITIAL_CENTER = ftm.MapLatitudeLongitude(latitude=40.4168, longitude=-3.7038)


def main(page: ft.Page) -> None:
    page.title = "Repsoldsc"
    page.padding = 0

    osm_map = ftm.Map(
        expand=True,
        initial_center=INITIAL_CENTER,
        initial_zoom=13,
        layers=[
            ftm.TileLayer(
                url_template=OSM_TILE_URL,
                user_agent_package_name="repsoldsc/0.1.0",
            ),
            ftm.SimpleAttribution(text="© OpenStreetMap contributors"),
        ],
    )

    page.add(
        ft.SafeArea(
            expand=True,
            content=ft.Container(
                padding=16,
                content=ft.Column(
                    expand=True,
                    spacing=16,
                    controls=[
                        ft.Container(
                            expand=True,
                            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                            border_radius=12,
                            content=osm_map,
                        ),
                        ft.Row(
                            alignment=ft.MainAxisAlignment.CENTER,
                            controls=[
                                ft.FilledButton(
                                    content="Abrir en Google Maps",
                                    icon=ft.Icons.MAP_OUTLINED,
                                )
                            ],
                        ),
                    ],
                ),
            ),
        )
    )


if __name__ == "__main__":
    ft.run(main)
