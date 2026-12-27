from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import flet_geolocator as ftg

logger = logging.getLogger(__name__)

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
        # Sin time_limit: en macOS el primer fix puede tardar bastante en
        # llegar. La precisión MEDIUM es suficiente para centrar el mapa.
        self._geolocator = ftg.Geolocator(
            configuration=ftg.GeolocatorConfiguration(
                accuracy=ftg.GeolocatorPositionAccuracy.MEDIUM,
            )
        )
        self._on_location_change: Callable[[DeviceLocation], None] | None = None
        self._tracking_started = False

    async def ensure_location_access(self) -> None:
        """Comprueba que el servicio de ubicación y el permiso estén disponibles."""
        try:
            service_enabled = await self._geolocator.is_location_service_enabled()
        except Exception as exc:
            logger.warning(
                "No se pudo comprobar el servicio de ubicación",
                exc_info=True,
            )
            raise LocationError(
                "No se pudo comprobar la ubicación del dispositivo."
            ) from exc

        if not service_enabled:
            raise LocationError(
                "La ubicación del dispositivo está desactivada. "
                "Actívala en los ajustes del sistema."
            )

        try:
            await self._ensure_permission()
        except LocationError:
            raise
        except Exception as exc:
            logger.warning(
                "No se pudo obtener el permiso de ubicación",
                exc_info=True,
            )
            raise LocationError(
                "No se pudo obtener el permiso de ubicación del dispositivo."
            ) from exc

    async def get_current_location(
        self, *, check_access: bool = True
    ) -> DeviceLocation:
        """Devuelve la última ubicación conocida o la posición actual."""
        if check_access:
            await self.ensure_location_access()

        last_known = await self._get_last_known_location()
        if last_known is not None:
            return last_known

        try:
            position = await self._geolocator.get_current_position()
        except Exception as exc:
            logger.warning(
                "No se pudo obtener la ubicación actual",
                exc_info=True,
            )
            if isinstance(exc, TimeoutError) or "timed out" in str(exc).lower():
                raise LocationError(
                    "La ubicación tardó demasiado en obtenerse. Inténtalo de nuevo."
                ) from exc
            raise LocationError(
                "No se pudo obtener la ubicación del dispositivo."
            ) from exc

        return DeviceLocation.from_position(position)

    async def _get_last_known_location(self) -> DeviceLocation | None:
        try:
            position = await self._geolocator.get_last_known_position()
        except Exception:
            logger.debug(
                "No hay última ubicación conocida disponible",
                exc_info=True,
            )
            return None

        if position is None:
            return None

        try:
            return DeviceLocation.from_position(position)
        except LocationError:
            return None

    def start_tracking(
        self, on_location_change: Callable[[DeviceLocation], None]
    ) -> None:
        """Empieza a escuchar cambios de ubicación y notifica al callback."""
        self._on_location_change = on_location_change
        if self._tracking_started:
            return

        self._geolocator.on_position_change = self._handle_position_change
        self._geolocator.on_error = self._handle_error
        self._geolocator.update()
        self._tracking_started = True

    def stop_tracking(self) -> None:
        """Deja de escuchar cambios de ubicación."""
        self._on_location_change = None
        if not self._tracking_started:
            return

        self._tracking_started = False
        self._geolocator.on_position_change = None
        self._geolocator.on_error = None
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

    def _handle_error(self, event: Any) -> None:
        logger.warning(
            "Error de geolocalización: %s",
            getattr(event, "data", event),
        )
