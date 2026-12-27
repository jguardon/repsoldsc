from __future__ import annotations

from collections.abc import Callable

import flet as ft

from services.poi_service import FuelPrice, Poi
from services.poi_discount import DiscountLevel, max_level_from_poi, color_for_level


def format_price(value: float | None) -> str:
    if value is None:
        return "No disponible"
    return f"{value:.3f}".replace(".", ",") + " €/L"


def format_discount(value: float | None) -> str:
    if value is None or value <= 0:
        return ""
    formatted = f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"Dto. {formatted} cts/L"


def address_lines(poi: Poi) -> tuple[str, ...]:
    lines: list[str] = []
    if poi.address:
        lines.append(poi.address)

    city_line = " ".join(
        part for part in (poi.postal_code, poi.locality) if part
    )
    if city_line:
        lines.append(city_line)
    if poi.province:
        lines.append(poi.province)
    return tuple(lines)


def _section_title(title: str) -> ft.Text:
    return ft.Text(
        title,
        size=13,
        weight=ft.FontWeight.BOLD,
        color=ft.Colors.ON_SURFACE_VARIANT,
    )


def _info_row(icon: ft.IconData, text: str) -> ft.Row:
    return ft.Row(
        spacing=10,
        vertical_alignment=ft.CrossAxisAlignment.START,
        controls=[
            ft.Icon(icon, size=20, color=ft.Colors.ON_SURFACE_VARIANT),
            ft.Text(text, expand=True, selectable=True),
        ],
    )


def _discount_badge(discount_cts_l: float | None) -> ft.Container | None:
    """Devuelve un badge circular con el color según el descuento, o None si no hay descuento."""
    if discount_cts_l is None or discount_cts_l <= 0:
        return None
    level = DiscountLevel.from_cts_l(discount_cts_l)
    color = color_for_level(level)
    if color is None:
        return None
    # Mapeo de niveles a textos cortos
    level_text = {5: "5%", 10: "10%", 15: "15%"}[level]
    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=6, vertical=3),
        border_radius=20,
        bgcolor=getattr(ft.Colors, color),
        content=ft.Text(
            level_text,
            size=10,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.WHITE,
        ),
    )


def _fuel_card(fuel: FuelPrice) -> ft.Container:
    details: list[ft.Control] = [
        ft.Text(fuel.kind, weight=ft.FontWeight.BOLD),
        ft.Text(
            fuel.product,
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
        ),
    ]
    price_controls: list[ft.Control] = [
        ft.Text(
            format_price(fuel.price_with_iva),
            weight=ft.FontWeight.BOLD,
            text_align=ft.TextAlign.END,
        )
    ]
    discount = format_discount(fuel.discount_cts_l)
    if discount:
        price_controls.append(
            _discount_badge(fuel.discount_cts_l)
        )

    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=12, vertical=10),
        border_radius=10,
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        content=ft.Row(
            vertical_alignment=ft.CrossAxisAlignment.START,
            controls=[
                ft.Column(spacing=3, expand=True, controls=details),
                ft.Column(
                    spacing=3,
                    horizontal_alignment=ft.CrossAxisAlignment.END,
                    controls=price_controls,
                ),
            ],
        ),
    )


def _service_pill(service: str) -> ft.Container:
    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=10, vertical=6),
        border_radius=16,
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        content=ft.Text(service, size=12),
    )


def build_poi_details_sheet(
    poi: Poi,
    *,
    on_navigate: Callable[[], object],
    on_close: Callable[[], object],
    navigation_action: ft.ClientAction | None = None,
    sheet_height: float = 620,
) -> ft.BottomSheet:
    """Construye la ficha modal de una estación y su botón de navegación."""
    title_controls: list[ft.Control] = [
        ft.Text(
            poi.name,
            size=20,
            weight=ft.FontWeight.BOLD,
            selectable=True,
        )
    ]
    if poi.id:
        title_controls.append(
            ft.Text(
                f"Código {poi.id}",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            )
        )

    header = ft.Row(
        spacing=12,
        vertical_alignment=ft.CrossAxisAlignment.START,
        controls=[
            ft.Container(
                width=44,
                height=44,
                border_radius=12,
                alignment=ft.Alignment.CENTER,
                bgcolor=ft.Colors.PRIMARY_CONTAINER,
                content=ft.Icon(
                    ft.Icons.LOCAL_GAS_STATION,
                    color=ft.Colors.ON_PRIMARY_CONTAINER,
                ),
            ),
            ft.Column(
                spacing=2,
                expand=True,
                controls=title_controls,
            ),
            ft.IconButton(
                icon=ft.Icons.CLOSE,
                tooltip="Cerrar",
                on_click=lambda _event: on_close(),
            ),
        ],
    )

    body: list[ft.Control] = [header]

    address = address_lines(poi)
    if address:
        body.append(_info_row(ft.Icons.PLACE_OUTLINED, "\n".join(address)))
    if poi.schedule:
        body.append(_info_row(ft.Icons.SCHEDULE_OUTLINED, poi.schedule))

    if poi.fuels:
        body.append(ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT))
        body.append(_section_title("Combustibles"))
        body.extend(_fuel_card(fuel) for fuel in poi.fuels)

    if poi.services:
        body.append(ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT))
        body.append(_section_title("Servicios"))
        body.append(
            ft.Row(
                wrap=True,
                spacing=8,
                run_spacing=8,
                controls=[_service_pill(service) for service in poi.services],
            )
        )

    if navigation_action is not None:
        navigation_button = ft.FilledButton(
            content="Cómo llegar",
            icon=ft.Icons.NAVIGATION,
            action=navigation_action,
            on_click=lambda _event: on_close(),
        )
    else:
        navigation_button = ft.FilledButton(
            content="Cómo llegar",
            icon=ft.Icons.NAVIGATION,
            on_click=lambda _event: on_navigate(),
        )
    body.append(navigation_button)

    content_height = max(240.0, sheet_height)
    return ft.BottomSheet(
        scrollable=True,
        show_drag_handle=True,
        bgcolor=ft.Colors.SURFACE,
        content=ft.Container(
            height=content_height,
            padding=ft.Padding.only(left=20, top=8, right=20, bottom=20),
            content=ft.Column(
                scroll=ft.ScrollMode.AUTO,
                spacing=14,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                controls=body,
            ),
        ),
    )
