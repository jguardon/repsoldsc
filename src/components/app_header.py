from __future__ import annotations

import flet as ft


@ft.component
def AppHeader(title: str = "Securitas Solred") -> ft.Control:
    """Encabezado con título y logotipo de Securitas."""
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
                    key="logo",
                    width=84,
                    height=40,
                    padding=ft.Padding.symmetric(horizontal=4, vertical=4),
                    border_radius=10,
                    bgcolor=ft.Colors.WHITE,
                    alignment=ft.Alignment.CENTER,
                    content=ft.Image(
                        src="Securitas_AB_logo.svg",
                        width=76,
                        height=32,
                        fit=ft.BoxFit.CONTAIN,
                        semantics_label="Securitas",
                    ),
                ),
            ],
        ),
    )
