from __future__ import annotations

import flet as ft


@ft.component
def AppHeader(title: str = "Securitas Solred") -> ft.Control:
    """Encabezado con título y espacio reservado para el logotipo."""
    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(
                    title,
                    size=24,
                    weight=ft.FontWeight.BOLD,
                ),
                ft.Container(
                    key="logo_placeholder",
                    width=44,
                    height=44,
                    border_radius=10,
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    alignment=ft.Alignment.CENTER,
                    tooltip="Espacio reservado para el logotipo",
                    content=ft.Icon(
                        ft.Icons.IMAGE_OUTLINED,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                ),
            ],
        ),
    )
