from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import flet as ft
import flet_map as ftm

from services.poi_cluster_service import MapCluster, MapViewport, PoiMapController
from services.poi_discount import DiscountLevel, color_for_level
from services.poi_service import Poi, PoiRepository

from components.poi_details_sheet import build_poi_details_sheet
from services.navigation_service import (
    NavigationService,
    build_web_directions_url,
    prefers_native_navigation,
)

OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
APP_REPOSITORY_URL = "https://github.com/jguardon/repsoldsc"
DEFAULT_CENTER = ftm.MapLatitudeLongitude(latitude=40.4168, longitude=-3.7038)
DEFAULT_ZOOM = 13
LOCATION_ZOOM = 16

CLUSTER_REFRESH_DELAY_SECONDS = 0.12
CLUSTER_ZOOM_STEP = 2.0
MAX_CLUSTER_ZOOM = 18.0
ROTATION_DISABLED_FLAGS = (
    ftm.InteractionFlag.ALL & ~ftm.InteractionFlag.ROTATE
)
NAVIGATION_ERROR_MESSAGE = (
    "No se pudo abrir la aplicación de navegación en este dispositivo."
)


@dataclass
class _MapCameraState:
    latitude: float
    longitude: float
    zoom: float
    rotation: float = 0.0
    width: float = 0.0
    height: float = 0.0


class _RefreshLoop:
    """Agrupa eventos de cámara y refresca como máximo cada cierto intervalo."""

    def __init__(self) -> None:
        self.running = False
        self.cancelled = False

    def request(self) -> bool:
        if self.running:
            return False
        self.running = True
        return True

    def cancel(self) -> None:
        self.cancelled = True
        self.running = False


def _cluster_marker(node: MapCluster, on_click: Any) -> ftm.Marker:
    diameter = 46.0 if node.count < 1000 else 50.0
    font_size = 13.0 if node.count < 1000 else 11.0
    content = ft.Container(
        width=diameter,
        height=diameter,
        border_radius=diameter / 2,
        border=ft.Border.all(2, ft.Colors.SURFACE),
        bgcolor=ft.Colors.PRIMARY,
        alignment=ft.Alignment.CENTER,
        tooltip=f"{node.count} estaciones en esta zona",
        on_click=on_click,
        content=ft.Text(
            str(node.count),
            size=font_size,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.ON_PRIMARY,
        ),
    )
    return ftm.Marker(
        content=content,
        coordinates=ftm.MapLatitudeLongitude(
            latitude=node.latitude,
            longitude=node.longitude,
        ),
        width=diameter,
        height=diameter,
        alignment=ft.Alignment.CENTER,
    )


def _station_marker(node: MapCluster, on_click: Any) -> ftm.Marker:
    station_name = node.station.name if node.station is not None else "Estación"
    # Calculamos el máximo nivel de descuento de todos los combustibles de la estación
    max_level = DiscountLevel.NONE
    if node.station and node.station.fuels:
        max_level = DiscountLevel.max_level_from_poi(node.station.fuels)
    discount_badge = None
    if max_level >= DiscountLevel.FIVE:
        color = DiscountLevel.color_for_level(max_level)
        if color:
            level_text = {5: "5", 10: "10", 15: "15"}[max_level]
            discount_badge = ft.Container(
                width=24,
                height=24,
                border_radius=12,
                bgcolor=getattr(ft.Colors, color),
                alignment=ft.Alignment(1, -1),  # top-right
                content=ft.Text(
                    level_text,
                    size=12,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.WHITE,
                    text_align=ft.TextAlign.CENTER,
                ),
            )
    content = ft.Container(
        width=44,
        height=44,
        border_radius=18,
        border=ft.Border.all(2, ft.Colors.PRIMARY),
        bgcolor=ft.Colors.SURFACE,
        alignment=ft.Alignment.CENTER,
        tooltip=station_name,
        on_click=on_click,
        content=ft.Row(
            controls=[
                ft.Icon(
                    ft.Icons.LOCAL_GAS_STATION,
                    size=19,
                    color=ft.Colors.PRIMARY,
                ),
                discount_badge if discount_badge else ft.Container(),
            ],
        ),
    )
    return ftm.Marker(
        content=content,
        coordinates=ftm.MapLatitudeLongitude(
            latitude=node.latitude,
            longitude=node.longitude,
        ),
        width=48,
        height=48,
        alignment=ft.Alignment.CENTER,
    )


def _legend_row() -> ft.Row:
    """Fila de leyenda con círculos de color y texto descriptivo.
    El color del texto se adapta automáticamente al modo claro/oscuro."""
    text_color = ft.Colors.ON_SURFACE

    return ft.Row(
        spacing=6,
        controls=[
            ft.Container(
                width=16,
                height=16,
                border_radius=4,
                bgcolor=ft.Colors.GREEN_700,
            ),
            ft.Text(
                "15%",
                size=10,
                color=text_color,
                weight=ft.FontWeight.BOLD,
            ),
            ft.Container(
                width=16,
                height=16,
                border_radius=4,
                bgcolor=ft.Colors.AMBER_300,
            ),
            ft.Text(
                "10%",
                size=10,
                color=text_color,
                weight=ft.FontWeight.BOLD,
            ),
            ft.Container(
                width=16,
                height=16,
                border_radius=4,
                bgcolor=ft.Colors.ORANGE_700,
            ),
            ft.Text(
                "5%",
                size=10,
                color=text_color,
                weight=ft.FontWeight.BOLD,
            ),
        ],
    )


@ft.component
def OsmMap(
    map_ref: ft.Ref[ftm.Map],
    repository: PoiRepository,
    initial_center: ftm.MapLatitudeLongitude = DEFAULT_CENTER,
    initial_zoom: int = DEFAULT_ZOOM,
    on_location_button_click: Callable[[], None] | None = None,
) -> ft.Control:
    """Mapa interactivo con teselas de OpenStreetMap y estaciones agrupadas, con leyenda de descuentos."""
    page = ft.context.page

    cluster_controller = ft.use_memo(
        lambda: PoiMapController(repository),
        [],
    )
    current_repository = ft.use_memo(lambda: [repository], [])
    if current_repository[0] is not repository:
        current_repository[0] = repository
        cluster_controller.set_repository(repository)
    navigation_service = ft.use_memo(
        lambda: NavigationService(
            prefer_native=prefers_native_navigation(page),
            is_web=bool(page.web),
        ),
        [],
    )
    camera = ft.use_memo(
        lambda: _MapCameraState(
            latitude=float(initial_center.latitude),
            longitude=float(initial_center.longitude),
            zoom=float(initial_zoom),
        ),
        [],
    )
    refresh_loop = ft.use_memo(_RefreshLoop, [])
    initial_clusters: tuple[MapCluster, ...] = ()
    clusters, set_clusters = ft.use_state(initial_clusters)

    ft.use_effect(
        setup=lambda: None,
        cleanup=refresh_loop.cancel,
        dependencies=[],
    )

    base_layers = ft.use_memo(
        lambda: [
            ftm.TileLayer(
                url_template=OSM_TILE_URL,
                user_agent_package_name="repsoldsc/0.1.0",
            ),
        ],
        [],
    )

    async def refresh_clusters(delay: float) -> None:
        if delay > 0:
            await asyncio.sleep(delay)
        if refresh_loop.cancelled:
            return
        if camera.width <= 0 or camera.height <= 0:
            refresh_loop.running = False
            return

        try:
            update = cluster_controller.update_viewport(
                MapViewport(
                    latitude=camera.latitude,
                    longitude=camera.longitude,
                    zoom=camera.zoom,
                    width=camera.width,
                    height=camera.height,
                    rotation=camera.rotation,
                )
            )
        except ValueError:
            update = None

        if refresh_loop.cancelled:
            return
        if update is not None:
            set_clusters(update.clusters)
        refresh_loop.running = False

    def schedule_refresh(delay: float = CLUSTER_REFRESH_DELAY_SECONDS) -> None:
        if refresh_loop.request():
            page.run_task(refresh_clusters, delay)

    def handle_repository_change() -> None:
        set_clusters(())
        schedule_refresh(delay=0.0)

    ft.use_effect(
        setup=handle_repository_change,
        dependencies=[repository],
    )

    def apply_camera(camera_snapshot: Any) -> None:
        center = getattr(camera_snapshot, "center", None)
        if center is None:
            return
        camera.latitude = float(center.latitude)
        camera.longitude = float(center.longitude)
        camera.zoom = float(camera_snapshot.zoom)
        rotation = getattr(camera_snapshot, "rotation", 0.0)
        camera.rotation = float(rotation if rotation is not None else 0.0)

    def handle_position_change(event: ftm.MapPositionChangeEvent) -> None:
        apply_camera(event.camera)
        schedule_refresh()

    def handle_size_change(event: ft.LayoutSizeChangeEvent) -> None:
        camera.width = float(event.width)
        camera.height = float(event.height)
        if camera.width > 0 and camera.height > 0:
            schedule_refresh(delay=0.0)

    async def read_initial_camera() -> None:
        current_map = map_ref.current
        if current_map is None:
            return
        try:
            camera_snapshot = await current_map.get_camera()
        except Exception:
            return
        apply_camera(camera_snapshot)
        schedule_refresh(delay=0.0)

    def handle_map_init(_event: Any = None) -> None:
        page.run_task(read_initial_camera)

    async def move_to_cluster(node: MapCluster) -> None:
        current_map = map_ref.current
        if current_map is None:
            return
        target_zoom = min(camera.zoom + CLUSTER_ZOOM_STEP, MAX_CLUSTER_ZOOM)
        await current_map.move_to(
            destination=ftm.MapLatitudeLongitude(
                latitude=node.latitude,
                longitude=node.longitude,
            ),
            zoom=target_zoom,
        )

    async def open_navigation(poi: Poi) -> None:
        page.pop_dialog()
        launched = await navigation_service.open_route(poi)
        if not launched:
            page.show_dialog(
                ft.SnackBar(content=ft.Text(NAVIGATION_ERROR_MESSAGE))
            )

    def show_poi_details(poi: Poi) -> None:
        page_height = float(page.height or 0)
        if page_height > 0:
            sheet_height = min(640.0, max(280.0, page_height * 0.82))
        else:
            sheet_height = 620.0
        navigation_action = (
            ft.OpenUrl(
                build_web_directions_url(poi),
                target=ft.UrlTarget.BLANK,
            )
            if page.web
            else None
        )
        sheet = build_poi_details_sheet(
            poi,
            on_navigate=lambda: page.run_task(open_navigation, poi),
            on_close=page.pop_dialog,
            navigation_action=navigation_action,
            sheet_height=sheet_height,
        )
        page.show_dialog(sheet)

    def handle_node_click(node: MapCluster) -> None:
        if node.is_single and node.station is not None:
            show_poi_details(node.station)
            return
        page.run_task(move_to_cluster, node)

    markers: list[ftm.Marker] = []
    for node in clusters:
        if node.is_single:
            markers.append(
                _station_marker(
                    node,
                    lambda _event, selected=node: handle_node_click(selected),
                )
            )
        else:
            markers.append(
                _cluster_marker(
                    node,
                    lambda _event, selected=node: handle_node_click(selected),
                )
            )

    layers: list[ftm.MapLayer] = [
        *base_layers,
        ftm.MarkerLayer(markers=markers),
    ]

    # Return a Container with the map, legend and attribution using Stack
    # The map expands to fill available space; the legend stays in bottom-left
    return ft.Container(
        content=ft.Stack(
            [
                ftm.Map(
                    ref=map_ref,
                    expand=True,
                    initial_center=initial_center,
                    initial_zoom=initial_zoom,
                    initial_rotation=0.0,
                    interaction_configuration=ftm.InteractionConfiguration(
                        flags=ROTATION_DISABLED_FLAGS,
                        keyboard_configuration=ftm.KeyboardConfiguration(
                            enable_qe_rotating=False,
                        ),
                        cursor_keyboard_rotation_configuration=(
                            ftm.CursorKeyboardRotationConfiguration.disabled()
                        ),
                    ),
                    layers=layers,
                    on_init=handle_map_init,
                    on_position_change=handle_position_change,
                    on_size_change=handle_size_change,
                ),
                # Botón para centrar el mapa en la ubicación actual
                ft.Container(
                    width=44,
                    height=44,
                    right=12,
                    bottom=36,
                    border_radius=22,
                    bgcolor=ft.Colors.SURFACE,
                    alignment=ft.Alignment.CENTER,
                    tooltip="Centrar en mi ubicación",
                    shadow=ft.BoxShadow(
                        blur_radius=8,
                        offset=ft.Offset(0, 2),
                        color=ft.Colors.with_opacity(0.25, ft.Colors.BLACK),
                    ),
                    on_click=lambda _event: (
                        on_location_button_click()
                        if on_location_button_click is not None
                        else None
                    ),
                    content=ft.Icon(
                        ft.Icons.MY_LOCATION,
                        color=ft.Colors.PRIMARY,
                        size=22,
                    ),
                ),
                # Leyenda posicionada en bottom-left del Stack
                ft.Container(
                    content=_legend_row(),
                    bgcolor=ft.Colors.SURFACE,
                    border=ft.Border(
                        top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                    ),
                    left=0,
                    bottom=0,
                    width=200,
                    padding=ft.Padding(8, 4, 8, 4),
                ),
                # Atribución posicionada en bottom-right del Stack
                ft.Container(
                    content=ft.Text(
                        "Acerca de",
                        size=10,
                        color=ft.Colors.ON_SURFACE,
                    ),
                    bgcolor=ft.Colors.SURFACE,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                    right=0,
                    bottom=0,
                    tooltip="© OpenStreetMap contributors",
                    action=ft.OpenUrl(
                        APP_REPOSITORY_URL,
                        target=ft.UrlTarget.BLANK,
                    ),
                ),
            ],
            alignment=ft.Alignment(0, 0),
        ),
        expand=True,
    )
