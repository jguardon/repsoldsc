from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import flet as ft
import flet_map as ftm

from components.poi_details_sheet import build_poi_details_sheet
from services.navigation_service import (
    NavigationService,
    build_web_directions_url,
    prefers_native_navigation,
)
from services.poi_cluster_service import MapCluster, MapViewport, PoiMapController
from services.poi_service import Poi, PoiRepository

OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
DEFAULT_CENTER = ftm.MapLatitudeLongitude(latitude=40.4168, longitude=-3.7038)
DEFAULT_ZOOM = 13
LOCATION_ZOOM = 16

CLUSTER_REFRESH_DELAY_SECONDS = 0.12
CLUSTER_ZOOM_STEP = 2.0
MAX_CLUSTER_ZOOM = 18.0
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
    content = ft.Container(
        width=36,
        height=36,
        border_radius=18,
        border=ft.Border.all(2, ft.Colors.PRIMARY),
        bgcolor=ft.Colors.SURFACE,
        alignment=ft.Alignment.CENTER,
        tooltip=station_name,
        on_click=on_click,
        content=ft.Icon(
            ft.Icons.LOCAL_GAS_STATION,
            size=19,
            color=ft.Colors.PRIMARY,
        ),
    )
    return ftm.Marker(
        content=content,
        coordinates=ftm.MapLatitudeLongitude(
            latitude=node.latitude,
            longitude=node.longitude,
        ),
        width=40,
        height=40,
        alignment=ft.Alignment.CENTER,
    )


@ft.component
def OsmMap(
    map_ref: ft.Ref[ftm.Map],
    initial_center: ftm.MapLatitudeLongitude = DEFAULT_CENTER,
    initial_zoom: int = DEFAULT_ZOOM,
) -> ft.Control:
    """Mapa interactivo con teselas de OpenStreetMap y estaciones agrupadas."""
    page = ft.context.page

    repository = ft.use_memo(PoiRepository, [])
    cluster_controller = ft.use_memo(
        lambda: PoiMapController(repository),
        [],
    )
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
    clusters, set_clusters = ft.use_state(tuple())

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
            ftm.SimpleAttribution(text="© OpenStreetMap contributors"),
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

    return ftm.Map(
        ref=map_ref,
        expand=True,
        initial_center=initial_center,
        initial_zoom=initial_zoom,
        layers=layers,
        on_init=handle_map_init,
        on_position_change=handle_position_change,
        on_size_change=handle_size_change,
    )
