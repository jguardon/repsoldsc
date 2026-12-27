from __future__ import annotations

import json
import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

MAX_MERCATOR_LATITUDE = 85.05112878

_FUEL_KIND_ORDER = {"Gasolina 95": 0, "Diesel": 1}


@dataclass(frozen=True, slots=True)
class FuelPrice:
    """Precio de un combustible en una estación de servicio."""

    kind: str
    product: str
    price_with_iva: float | None
    price_without_iva: float | None
    discount_cts_l: float | None


@dataclass(frozen=True, slots=True)
class Poi:
    """Estación de servicio normalizada a partir del GeoJSON."""

    id: str
    name: str
    address: str
    postal_code: str
    locality: str
    province: str
    autonomous_community: str
    schedule: str
    latitude: float
    longitude: float
    services: tuple[str, ...]
    fuels: tuple[FuelPrice, ...]


@dataclass(frozen=True, slots=True)
class GeoBounds:
    """Rectángulo geográfico en grados.

    Si ``west`` es mayor que ``east``, el rectángulo cruza el antimeridiano.
    """

    south: float
    west: float
    north: float
    east: float

    def contains(self, latitude: float, longitude: float) -> bool:
        if not self.south <= latitude <= self.north:
            return False
        if self.west <= self.east:
            return self.west <= longitude <= self.east
        return longitude >= self.west or longitude <= self.east


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _optional_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _parse_services(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, str):
        return ()
    services = (part.strip() for part in raw.split(","))
    return tuple(service for service in services if service)


def _parse_fuels(raw: Any) -> tuple[FuelPrice, ...]:
    if not isinstance(raw, Mapping):
        return ()

    fuels: list[FuelPrice] = []
    for kind_value, details in raw.items():
        if not isinstance(details, Mapping):
            continue
        kind = _clean_text(kind_value)
        if not kind:
            continue
        fuels.append(
            FuelPrice(
                kind=kind,
                product=_clean_text(details.get("producto")) or kind,
                price_with_iva=_optional_float(details.get("precio_iva_inc")),
                price_without_iva=_optional_float(details.get("precio_sin_iva")),
                discount_cts_l=_optional_float(details.get("descuento_cts_l")),
            )
        )

    fuels.sort(
        key=lambda fuel: (
            _FUEL_KIND_ORDER.get(fuel.kind, len(_FUEL_KIND_ORDER)),
            fuel.kind,
        )
    )
    return tuple(fuels)


def _poi_from_feature(feature: Any) -> Poi | None:
    if not isinstance(feature, Mapping):
        return None
    geometry = feature.get("geometry")
    properties = feature.get("properties")
    if not isinstance(geometry, Mapping) or not isinstance(properties, Mapping):
        return None
    if geometry.get("type") != "Point":
        return None

    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, (list, tuple)) or len(coordinates) != 2:
        return None
    longitude = _optional_float(coordinates[0])
    latitude = _optional_float(coordinates[1])
    if longitude is None or latitude is None:
        return None
    if not -180.0 <= longitude <= 180.0 or not -90.0 <= latitude <= 90.0:
        return None

    identifier = _clean_text(properties.get("codigo"))
    name = _clean_text(properties.get("estacion")) or "Estación sin nombre"

    return Poi(
        id=identifier,
        name=name,
        address=_clean_text(properties.get("direccion")),
        postal_code=_clean_text(properties.get("codigo_postal")),
        locality=_clean_text(properties.get("localidad")),
        province=_clean_text(properties.get("provincia")),
        autonomous_community=_clean_text(properties.get("comunidad_autonoma")),
        schedule=_clean_text(properties.get("horario")),
        latitude=latitude,
        longitude=longitude,
        services=_parse_services(properties.get("servicios")),
        fuels=_parse_fuels(properties.get("combustibles")),
    )


def parse_pois(content: bytes | str) -> tuple[Poi, ...]:
    """Interpreta un GeoJSON en memoria y devuelve las estaciones válidas."""
    try:
        document = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("El GeoJSON no es un JSON válido.") from exc

    features = document.get("features") if isinstance(document, Mapping) else None
    if not isinstance(features, list):
        raise ValueError("El GeoJSON no contiene una lista 'features'.")

    pois = (_poi_from_feature(feature) for feature in features)
    return tuple(poi for poi in pois if poi is not None)


def load_pois(path: Path) -> tuple[Poi, ...]:
    """Lee un GeoJSON desde disco y devuelve las estaciones válidas."""
    return parse_pois(path.read_bytes())


class PoiRepository:
    """Índice en memoria para consultar estaciones por zona geográfica."""

    def __init__(self, pois: Iterable[Poi]) -> None:
        self._pois = tuple(pois)
        self._pois_by_latitude = tuple(
            sorted(self._pois, key=lambda poi: (poi.latitude, poi.id))
        )
        self._latitudes = tuple(poi.latitude for poi in self._pois_by_latitude)

    @classmethod
    def from_bytes(cls, content: bytes | str) -> PoiRepository:
        """Crea el repositorio a partir del contenido de un GeoJSON."""
        return cls(parse_pois(content))

    @classmethod
    def from_path(cls, path: Path) -> PoiRepository:
        """Crea el repositorio a partir de un GeoJSON en disco."""
        return cls(load_pois(path))

    @property
    def poi_count(self) -> int:
        return len(self._pois)

    @property
    def all_pois(self) -> tuple[Poi, ...]:
        return self._pois

    def pois_in_bounds(self, bounds: GeoBounds) -> tuple[Poi, ...]:
        """Devuelve solo las estaciones dentro del rectángulo indicado."""
        if bounds.south > bounds.north:
            return ()

        start = bisect_left(self._latitudes, bounds.south)
        end = bisect_right(self._latitudes, bounds.north)
        return tuple(
            poi
            for poi in self._pois_by_latitude[start:end]
            if bounds.contains(poi.latitude, poi.longitude)
        )

    def pois_in_tile(self, level: int, x: int, y: int) -> tuple[Poi, ...]:
        """Devuelve las estaciones de una tesela Web Mercator.

        Las teselas son intervalos semiabiertos para que una estación situada
        justo sobre un borde pertenezca a una sola de ellas.
        """
        if level < 0:
            raise ValueError("El nivel de zoom no puede ser negativo.")

        tile_count = 1 << level
        normalized_x = x % tile_count
        if y < 0 or y >= tile_count:
            return ()

        west = -180.0 + (normalized_x / tile_count) * 360.0
        east = -180.0 + ((normalized_x + 1) / tile_count) * 360.0
        north = _mercator_y_to_latitude(y / tile_count)
        south = _mercator_y_to_latitude((y + 1) / tile_count)

        start = bisect_left(self._latitudes, south)
        end = bisect_left(self._latitudes, north)
        includes_east_edge = normalized_x == tile_count - 1

        return tuple(
            poi
            for poi in self._pois_by_latitude[start:end]
            if (west <= poi.longitude < east)
            or (includes_east_edge and poi.longitude == east)
        )


def _mercator_y_to_latitude(y: float) -> float:
    clamped_y = min(max(y, 0.0), 1.0)
    return math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * clamped_y))))
