from __future__ import annotations

from typing import Any, Protocol
from urllib.parse import quote, urlencode

import flet as ft

from services.poi_service import Poi

MOBILE_PLATFORMS = frozenset({ft.PagePlatform.ANDROID, ft.PagePlatform.IOS})


class UrlLauncherProtocol(Protocol):
    async def launch_url(
        self, url: str, *, mode: ft.LaunchMode = ft.LaunchMode.PLATFORM_DEFAULT
    ) -> Any: ...


def format_coordinate(value: float) -> str:
    """Formatea una coordenada con punto decimal y sin ceros innecesarios."""
    formatted = f"{float(value):.6f}".rstrip("0").rstrip(".")
    return "0" if formatted in ("", "-0") else formatted


def build_geo_url(poi: Poi) -> str:
    """URI nativa que el sistema entrega a su aplicación de mapas o navegación."""
    latitude = format_coordinate(poi.latitude)
    longitude = format_coordinate(poi.longitude)
    encoded_name = quote(poi.name, safe="")
    return f"geo:{latitude},{longitude}?q={latitude},{longitude}({encoded_name})"


def build_web_directions_url(poi: Poi) -> str:
    """Enlace HTTPS de navegación válido también como alternativa universal."""
    destination = f"{format_coordinate(poi.latitude)},{format_coordinate(poi.longitude)}"
    query = urlencode({"api": "1", "destination": destination})
    return f"https://www.google.com/maps/dir/?{query}"


def navigation_urls(poi: Poi, *, prefer_native: bool) -> tuple[str, ...]:
    web_url = build_web_directions_url(poi)
    if prefer_native:
        return (build_geo_url(poi), web_url)
    return (web_url,)


def prefers_native_navigation(page: ft.Page) -> bool:
    """Indica si conviene intentar primero la URI nativa ``geo:``."""
    return not bool(page.web) and page.platform in MOBILE_PLATFORMS


class NavigationService:
    """Abre la ruta de una estación en una aplicación externa al mapa."""

    def __init__(
        self,
        *,
        prefer_native: bool = False,
        is_web: bool = False,
        launcher: UrlLauncherProtocol | None = None,
    ) -> None:
        self._prefer_native = prefer_native
        self._is_web = is_web
        self._launcher = launcher if launcher is not None else ft.UrlLauncher()

    async def open_route(self, poi: Poi) -> bool:
        """Intenta abrir la ruta y devuelve ``False`` si fallan todos los intentos."""
        launch_mode = (
            ft.LaunchMode.PLATFORM_DEFAULT
            if self._is_web
            else ft.LaunchMode.EXTERNAL_APPLICATION
        )
        allow_native = self._prefer_native and not self._is_web
        for url in navigation_urls(poi, prefer_native=allow_native):
            try:
                await self._launcher.launch_url(url, mode=launch_mode)
            except Exception:
                continue
            return True
        return False
