from __future__ import annotations

import logging
from dataclasses import dataclass

import flet as ft
import flet_map as ftm

from components.app_header import AppHeader
from components.osm_map import DEFAULT_CENTER, DEFAULT_ZOOM, LOCATION_ZOOM, OsmMap
from services.location_service import DeviceLocation, LocationError, LocationService
from services.poi_data_service import PoiDataError, PoiDataService
from services.poi_service import PoiRepository

APP_TITLE = "Securitas Solred"
LOADING_TEXT = "Cargando estaciones..."
DATASET_ERROR_MESSAGE = "No se pudieron obtener los datos de estaciones."

logger = logging.getLogger(__name__)


@dataclass
class _LocationState:
    last_location: DeviceLocation | None = None
    centered_once: bool = False


@ft.component
def _MapPanel(repository: PoiRepository) -> ft.Control:
    """Mapa, geolocalización y botón de recentrado una vez cargados los datos."""
    page = ft.context.page
    map_ref = ft.use_memo(lambda: ft.Ref[ftm.Map](), [])
    location_service = ft.use_memo(LocationService, [])
    location_state = ft.use_memo(_LocationState, [])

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
        location_state.last_location = location
        if location_state.centered_once:
            return
        location_state.centered_once = True
        page.run_task(recenter_map, location)

    async def locate_device() -> None:
        try:
            await location_service.ensure_location_access()
        except LocationError as exc:
            page.show_dialog(ft.SnackBar(content=ft.Text(str(exc))))
            return

        location_service.start_tracking(handle_location_change)

        try:
            location = await location_service.get_current_location(
                check_access=False
            )
        except LocationError:
            # El seguimiento ya está activo: el primer evento de posición
            # recentrará el mapa cuando el sistema entregue un fix.
            return

        location_state.last_location = location
        if not location_state.centered_once:
            location_state.centered_once = True
            await recenter_map(location)

    async def center_on_user_location() -> None:
        location = location_state.last_location
        if location is not None:
            await recenter_map(location)
            return

        try:
            await location_service.ensure_location_access()
        except LocationError as exc:
            page.show_dialog(ft.SnackBar(content=ft.Text(str(exc))))
            return

        location_service.start_tracking(handle_location_change)

        try:
            location = await location_service.get_current_location(
                check_access=False
            )
        except LocationError:
            return

        location_state.last_location = location
        location_state.centered_once = True
        await recenter_map(location)

    def handle_location_button_click() -> None:
        page.run_task(center_on_user_location)

    ft.use_effect(
        setup=locate_device,
        cleanup=location_service.stop_tracking,
        dependencies=[],
    )

    return OsmMap(
        map_ref=map_ref,
        repository=repository,
        initial_center=DEFAULT_CENTER,
        initial_zoom=DEFAULT_ZOOM,
        on_location_button_click=handle_location_button_click,
    )


@ft.component
def HomeView() -> ft.Control:
    """Vista principal: carga los datos y muestra el mapa centrado en el dispositivo."""
    storage = ft.use_memo(lambda: ft.FileStorage(), [])
    data_service = ft.use_memo(
        lambda: PoiDataService(storage),
        [],
    )
    repository, set_repository = ft.use_state(None)
    error_message, set_error_message = ft.use_state(None)
    retry_round, set_retry_round = ft.use_state(0)

    async def initialize_dataset() -> None:
        set_error_message(None)

        cached = await data_service.load_cached()
        if cached is not None:
            try:
                set_repository(PoiRepository.from_bytes(cached.content))
            except ValueError:
                logger.warning(
                    "La caché de estaciones no contiene un GeoJSON válido",
                    exc_info=True,
                )
                cached = None
            else:
                try:
                    updated = await data_service.fetch_update(cached=cached)
                except PoiDataError:
                    return
                if updated is None:
                    return
                try:
                    set_repository(PoiRepository.from_bytes(updated.content))
                except ValueError:
                    logger.warning(
                        "La actualización de estaciones no contiene un GeoJSON válido",
                        exc_info=True,
                    )
                return

        try:
            downloaded = await data_service.fetch_update(cached=None)
        except PoiDataError as exc:
            set_error_message(str(exc))
            return

        if downloaded is None:
            set_error_message(DATASET_ERROR_MESSAGE)
            return

        try:
            set_repository(PoiRepository.from_bytes(downloaded.content))
        except ValueError:
            logger.warning(
                "Los datos descargados no contienen un GeoJSON válido",
                exc_info=True,
            )
            set_error_message(DATASET_ERROR_MESSAGE)

    ft.use_effect(
        setup=initialize_dataset,
        dependencies=[retry_round],
    )

    def retry() -> None:
        set_retry_round(lambda value: value + 1)

    if repository is None:
        if error_message is not None:
            content: ft.Control = ft.Container(
                expand=True,
                alignment=ft.Alignment.CENTER,
                padding=24,
                content=ft.Column(
                    tight=True,
                    spacing=16,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Icon(
                            ft.Icons.CLOUD_OFF,
                            size=48,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        ft.Text(
                            error_message,
                            text_align=ft.TextAlign.CENTER,
                        ),
                        ft.FilledButton(
                            content="Reintentar",
                            icon=ft.Icons.REFRESH,
                            on_click=lambda _event: retry(),
                        ),
                    ],
                ),
            )
        else:
            content = ft.Container(
                expand=True,
                alignment=ft.Alignment.CENTER,
                content=ft.Column(
                    tight=True,
                    spacing=12,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.ProgressRing(),
                        ft.Text(LOADING_TEXT),
                    ],
                ),
            )
    else:
        content = _MapPanel(repository=repository)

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
                        content=content,
                    ),
                ),
            ],
        ),
    )
