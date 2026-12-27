from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import flet as ft
import flet_geolocator as ftg

GRANTED_PERMISSIONS = (
    ftg.GeolocatorPermissionStatus.WHILE_IN_USE,
    ftg.GeolocatorPermissionStatus.ALWAYS,
)


class LocationError(Exception):
    """Error de geolocalización con un mensaje apto para el usuario."""


@dataclass(frozen=True)
class DeviceLocation:
    """Coordenadas geográficas obtenidas del dispositivo."""

    latitude: float
    longitude: float

    @classmethod
    def from_position(cls, position: ftg.GeolocatorPosition) -> DeviceLocation:
        if position.latitude is None or position.longitude is None:
            raise LocationError("No se pudo determinar la ubicación del dispositivo.")
        return cls(
            latitude=float(position.latitude),
            longitude=float(position.longitude),
        )


class LocationService:
    """Obtiene y sigue la ubicación del dispositivo mediante flet-geolocator."""

    def __init__(self) -> None:
        self._geolocator = ftg.Geolocator(
            configuration=ftg.GeolocatorConfiguration(
                accuracy=ftg.GeolocatorPositionAccuracy.HIGH,
                time_limit=ft.Duration(seconds=20),
            )
        )
        self._on_location_change: Callable[[DeviceLocation], None] | None = None
        self._tracking_started = False

    async def get_current_location(self) -> DeviceLocation:
        """Comprueba permisos y devuelve la ubicación actual del dispositivo."""
        try:
            service_enabled = await self._geolocator.is_location_service_enabled()
            if not service_enabled:
                raise LocationError(
                    "La ubicación del dispositivo está desactivada. "
                    "Actívala en los ajustes del sistema."
                )

            await self._ensure_permission()
            position = await self._geolocator.get_current_position()
        except LocationError:
            raise
        except Exception as exc:
            raise LocationError(
                "No se pudo obtener la ubicación del dispositivo."
            ) from exc

        return DeviceLocation.from_position(position)

    def start_tracking(
        self, on_location_change: Callable[[DeviceLocation], None]
    ) -> None:
        """Empieza a escuchar cambios de ubicación y notifica al callback."""
        self._on_location_change = on_location_change
        if self._tracking_started:
            return

        self._geolocator.on_position_change = self._handle_position_change
        self._geolocator.update()
        self._tracking_started = True

    def stop_tracking(self) -> None:
        """Deja de escuchar cambios de ubicación."""
        self._on_location_change = None
        if not self._tracking_started:
            return

        self._tracking_started = False
        self._geolocator.on_position_change = None
        try:
            self._geolocator.update()
        except RuntimeError:
            # El servicio ya no está montado en ninguna página.
            pass

    async def _ensure_permission(self) -> None:
        permission = await self._geolocator.get_permission_status()
        if permission not in GRANTED_PERMISSIONS:
            permission = await self._geolocator.request_permission()

        if permission == ftg.GeolocatorPermissionStatus.DENIED_FOREVER:
            raise LocationError(
                "El permiso de ubicación está denegado permanentemente. "
                "Actívalo en los ajustes de la aplicación."
            )
        if permission not in GRANTED_PERMISSIONS:
            raise LocationError(
                "Se necesita permiso de ubicación para centrar el mapa."
            )

    def _handle_position_change(
        self, event: ftg.GeolocatorPositionChangeEvent
    ) -> None:
        callback = self._on_location_change
        if callback is None:
            return

        try:
            location = DeviceLocation.from_position(event.position)
        except LocationError:
            return

        callback(location)
