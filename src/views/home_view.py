from __future__ import annotations

import flet as ft
import flet_map as ftm

from components.app_header import AppHeader
from components.osm_map import DEFAULT_CENTER, DEFAULT_ZOOM, LOCATION_ZOOM, OsmMap
from services.location_service import DeviceLocation, LocationError, LocationService

APP_TITLE = "Securitas Solred"


@ft.component
def HomeView() -> ft.Control:
    """Vista principal: encabezado, mapa centrado en el dispositivo y botón."""
    page = ft.context.page
    map_ref = ft.use_memo(lambda: ft.Ref[ftm.Map](), [])
    location_service = ft.use_memo(LocationService, [])

    async def recenter_map(location: DeviceLocation) -> None:
        current_map = map_ref.current
        if current_map is None:
            return
        await current_map.move_to(
            destination=ftm.MapLatitudeLongitude(
                latitude=location.latitude,
                longitude=location.longitude,
            ),
            zoom=LOCATION_ZOOM,
        )

    def handle_location_change(location: DeviceLocation) -> None:
        page.run_task(recenter_map, location)

    async def locate_device() -> None:
        try:
            location = await location_service.get_current_location()
        except LocationError as exc:
            page.show_dialog(ft.SnackBar(content=ft.Text(str(exc))))
            return

        await recenter_map(location)
        location_service.start_tracking(handle_location_change)

    ft.use_effect(
        setup=locate_device,
        cleanup=location_service.stop_tracking,
        dependencies=[],
    )

    return ft.SafeArea(
        expand=True,
        content=ft.Column(
            expand=True,
            spacing=0,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                AppHeader(title=APP_TITLE),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.only(left=16, top=8, right=16, bottom=8),
                    content=ft.Container(
                        expand=True,
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                        border_radius=12,
                        content=OsmMap(
                            map_ref=map_ref,
                            initial_center=DEFAULT_CENTER,
                            initial_zoom=DEFAULT_ZOOM,
                        ),
                    ),
                ),
                ft.Container(
                    alignment=ft.Alignment.CENTER,
                    padding=ft.Padding.only(left=16, top=8, right=16, bottom=16),
                    content=ft.FilledButton(
                        content="Abrir en Google Maps",
                        icon=ft.Icons.MAP_OUTLINED,
                    ),
                ),
            ],
        ),
    )
