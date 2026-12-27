from __future__ import annotations

import flet as ft

from components.poi_details_sheet import (
    address_lines,
    build_poi_details_sheet,
    format_discount,
    format_price,
)
from services.poi_service import Poi


def _station() -> Poi:
    return Poi(
        id="",
        name="Sin datos",
        address="",
        postal_code="",
        locality="",
        province="",
        autonomous_community="",
        schedule="",
        latitude=40.0,
        longitude=-3.0,
        services=(),
        fuels=(),
    )


def test_price_and_discount_formatting() -> None:
    assert format_price(1.239) == "1,239 €/L"
    assert format_price(None) == "No disponible"
    assert format_discount(15.0) == "Dto. 15 cts/L"
    assert format_discount(12.5) == "Dto. 12,5 cts/L"
    assert format_discount(None) == ""
    assert format_discount(0) == ""


def test_address_lines_include_only_available_parts() -> None:
    station = Poi(
        id="1",
        name="Estación",
        address="Calle Mayor, 1",
        postal_code="28001",
        locality="Madrid",
        province="Madrid",
        autonomous_community="Comunidad de Madrid",
        schedule="",
        latitude=40.0,
        longitude=-3.0,
        services=(),
        fuels=(),
    )

    assert address_lines(station) == (
        "Calle Mayor, 1",
        "28001 Madrid",
        "Madrid",
    )
    assert address_lines(_station()) == ()


def test_sheet_can_be_built_with_incomplete_data() -> None:
    sheet = build_poi_details_sheet(
        _station(),
        on_navigate=lambda: None,
        on_close=lambda: None,
        sheet_height=400,
    )

    assert sheet.content.height == 400
    assert sheet.scrollable


def test_sheet_uses_client_action_for_web_navigation() -> None:
    # OpenUrl necesita el contexto de una página real; aquí basta comprobar
    # que la acción recibida se asigna al botón.
    action = object()

    sheet = build_poi_details_sheet(
        _station(),
        on_navigate=lambda: None,
        on_close=lambda: None,
        navigation_action=action,
    )

    button = sheet.content.content.controls[-1]
    assert isinstance(button, ft.FilledButton)
    assert button.action == action
