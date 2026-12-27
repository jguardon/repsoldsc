from __future__ import annotations

import flet as ft
import flet_map as ftm

OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
DEFAULT_CENTER = ftm.MapLatitudeLongitude(latitude=40.4168, longitude=-3.7038)
DEFAULT_ZOOM = 13
LOCATION_ZOOM = 16


@ft.component
def OsmMap(
    map_ref: ft.Ref[ftm.Map],
    initial_center: ftm.MapLatitudeLongitude = DEFAULT_CENTER,
    initial_zoom: int = DEFAULT_ZOOM,
) -> ft.Control:
    """Mapa interactivo con teselas de OpenStreetMap."""
    layers = ft.use_memo(
        lambda: [
            ftm.TileLayer(
                url_template=OSM_TILE_URL,
                user_agent_package_name="repsoldsc/0.1.0",
            ),
            ftm.SimpleAttribution(text="© OpenStreetMap contributors"),
        ],
        [],
    )

    return ftm.Map(
        ref=map_ref,
        expand=True,
        initial_center=initial_center,
        initial_zoom=initial_zoom,
        layers=layers,
    )
