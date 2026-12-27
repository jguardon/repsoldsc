from __future__ import annotations

from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import flet as ft
import pytest

from services.navigation_service import (
    NavigationService,
    build_geo_url,
    build_web_directions_url,
    format_coordinate,
    navigation_urls,
    prefers_native_navigation,
)
from services.poi_service import Poi


def _station(name: str = "Estación Central") -> Poi:
    return Poi(
        id="1",
        name=name,
        address="Calle Mayor, 1",
        postal_code="28001",
        locality="Madrid",
        province="Madrid",
        autonomous_community="Madrid",
        schedule="L-D: 24H",
        latitude=40.4168,
        longitude=-3.7038,
        services=(),
        fuels=(),
    )


class _FakeLauncher:
    def __init__(self, failures: int = 0) -> None:
        self.failures = failures
        self.calls: list[tuple[str, ft.LaunchMode]] = []

    async def launch_url(
        self, url: str, *, mode: ft.LaunchMode = ft.LaunchMode.PLATFORM_DEFAULT
    ) -> None:
        self.calls.append((url, mode))
        if len(self.calls) <= self.failures:
            raise RuntimeError("No se pudo abrir")


def test_coordinate_formatting_uses_dot_and_avoids_negative_zero() -> None:
    assert format_coordinate(40.416800) == "40.4168"
    assert format_coordinate(-3.703800) == "-3.7038"
    assert format_coordinate(-0.0000001) == "0"
    assert format_coordinate(2.0) == "2"


def test_geo_url_encodes_station_name() -> None:
    url = build_geo_url(_station("Estación Ñ & Sol"))

    assert url == (
        "geo:40.4168,-3.7038?q=40.4168,-3.7038"
        "(Estaci%C3%B3n%20%C3%91%20%26%20Sol)"
    )


def test_web_url_uses_coordinates_as_destination() -> None:
    url = build_web_directions_url(_station())
    parts = urlsplit(url)
    query = parse_qs(parts.query)

    assert parts.scheme == "https"
    assert parts.netloc == "www.google.com"
    assert parts.path == "/maps/dir/"
    assert query["api"] == ["1"]
    assert query["destination"] == ["40.4168,-3.7038"]


def test_native_url_is_preferred_before_web_fallback() -> None:
    station = _station()

    urls = navigation_urls(station, prefer_native=True)

    assert urls == (build_geo_url(station), build_web_directions_url(station))
    assert navigation_urls(station, prefer_native=False) == (
        build_web_directions_url(station),
    )


def test_native_platform_detection() -> None:
    android = SimpleNamespace(web=False, platform=ft.PagePlatform.ANDROID)
    ios_fake = SimpleNamespace(web=False, platform=ft.PagePlatform.IOS)
    web = SimpleNamespace(web=True, platform=ft.PagePlatform.ANDROID)
    desktop = SimpleNamespace(web=False, platform=ft.PagePlatform.MACOS)

    assert prefers_native_navigation(android)
    assert prefers_native_navigation(ios_fake)
    assert not prefers_native_navigation(web)
    assert not prefers_native_navigation(desktop)


@pytest.mark.asyncio
async def test_navigation_falls_back_to_web_when_native_launch_fails() -> None:
    launcher = _FakeLauncher(failures=1)
    service = NavigationService(
        prefer_native=True,
        is_web=False,
        launcher=launcher,
    )

    launched = await service.open_route(_station())

    assert launched
    assert [url for url, _mode in launcher.calls] == [
        build_geo_url(_station()),
        build_web_directions_url(_station()),
    ]
    assert all(mode == ft.LaunchMode.EXTERNAL_APPLICATION for _, mode in launcher.calls)


@pytest.mark.asyncio
async def test_navigation_reports_failure_when_all_attempts_fail() -> None:
    launcher = _FakeLauncher(failures=10)
    service = NavigationService(
        prefer_native=True,
        is_web=False,
        launcher=launcher,
    )

    launched = await service.open_route(_station())

    assert not launched
    assert len(launcher.calls) == 2


@pytest.mark.asyncio
async def test_web_navigation_never_uses_geo_uri() -> None:
    launcher = _FakeLauncher()
    service = NavigationService(
        prefer_native=True,
        is_web=True,
        launcher=launcher,
    )

    launched = await service.open_route(_station())

    assert launched
    assert len(launcher.calls) == 1
    url, mode = launcher.calls[0]
    assert url.startswith("https://www.google.com/maps/dir/")
    assert mode == ft.LaunchMode.PLATFORM_DEFAULT
