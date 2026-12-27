from __future__ import annotations

import math
from dataclasses import dataclass

from services.poi_service import Poi, PoiRepository

TILE_SIZE_PX = 256
MAX_TILE_LEVEL = 22
DEFAULT_CLUSTER_RADIUS_PX = 56.0
DEFAULT_PRELOAD_RATIO = 0.25
DEFAULT_RETAIN_RATIO = 0.75
DEFAULT_MARKER_MARGIN_PX = 32.0


@dataclass(frozen=True, slots=True)
class TileId:
    """Tesela Web Mercator que agrupa las estaciones que se cargan juntas."""

    level: int
    x: int
    y: int


@dataclass(frozen=True, slots=True)
class MapCluster:
    """Nodo que se dibuja en el mapa: una estación o un grupo de estaciones."""

    latitude: float
    longitude: float
    count: int
    station: Poi | None = None

    @property
    def is_single(self) -> bool:
        return self.count == 1 and self.station is not None


@dataclass(frozen=True, slots=True)
class MapViewport:
    """Cámara y tamaño de pantalla del mapa en un instante."""

    latitude: float
    longitude: float
    zoom: float
    width: float
    height: float
    rotation: float = 0.0


@dataclass(frozen=True, slots=True)
class ViewportUpdate:
    """Resultado de actualizar la zona visible del mapa."""

    clusters: tuple[MapCluster, ...]
    active_tiles: frozenset[TileId]
    loaded_points: int


@dataclass(frozen=True, slots=True)
class _PixelRect:
    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True, slots=True)
class _ProjectedPoi:
    poi: Poi
    x: float
    y: float


def _longitude_to_x(longitude: float) -> float:
    return (longitude + 180.0) / 360.0


def _x_to_longitude(x: float) -> float:
    return ((x % 1.0) * 360.0) - 180.0


def _latitude_to_y(latitude: float) -> float:
    clamped_latitude = min(max(latitude, -85.05112878), 85.05112878)
    latitude_radians = math.radians(clamped_latitude)
    return (1.0 - math.asinh(math.tan(latitude_radians)) / math.pi) / 2.0


def _y_to_latitude(y: float) -> float:
    clamped_y = min(max(y, 0.0), 1.0)
    return math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * clamped_y))))


def cluster_points(
    pois: tuple[Poi, ...] | list[Poi],
    *,
    zoom: float,
    reference_latitude: float,
    reference_longitude: float,
    radius_px: float = DEFAULT_CLUSTER_RADIUS_PX,
) -> tuple[MapCluster, ...]:
    """Agrupa estaciones cuya distancia en pantalla no supera ``radius_px``.

    La agrupación se hace en píxeles Web Mercator para que el radio visual sea
    estable en cualquier zoom. La coordenada de referencia sirve para unir
    correctamente puntos situados a ambos lados del antimeridiano.
    """
    if not pois:
        return ()
    if radius_px <= 0:
        raise ValueError("El radio de agrupación debe ser mayor que cero.")

    world_px = TILE_SIZE_PX * (2.0**zoom)
    reference_x = _longitude_to_x(reference_longitude) * world_px

    projected: list[_ProjectedPoi] = []
    for poi in pois:
        x = _longitude_to_x(poi.longitude) * world_px
        x += world_px * round((reference_x - x) / world_px)
        y = _latitude_to_y(poi.latitude) * world_px
        projected.append(_ProjectedPoi(poi=poi, x=x, y=y))
    projected.sort(key=lambda item: (item.y, item.x, item.poi.id))

    radius_squared = radius_px * radius_px
    cells: dict[tuple[int, int], list[int]] = {}
    for index, item in enumerate(projected):
        cell = (math.floor(item.x / radius_px), math.floor(item.y / radius_px))
        cells.setdefault(cell, []).append(index)

    assigned = [False] * len(projected)
    clusters: list[MapCluster] = []

    for seed_index, seed in enumerate(projected):
        if assigned[seed_index]:
            continue

        cell_x = math.floor(seed.x / radius_px)
        cell_y = math.floor(seed.y / radius_px)
        members: list[_ProjectedPoi] = []

        for offset_x in (-1, 0, 1):
            for offset_y in (-1, 0, 1):
                for candidate_index in cells.get(
                    (cell_x + offset_x, cell_y + offset_y), ()
                ):
                    if assigned[candidate_index]:
                        continue
                    candidate = projected[candidate_index]
                    if (candidate.x - seed.x) ** 2 + (
                        candidate.y - seed.y
                    ) ** 2 <= radius_squared:
                        assigned[candidate_index] = True
                        members.append(candidate)

        if len(members) == 1:
            clusters.append(
                MapCluster(
                    latitude=seed.poi.latitude,
                    longitude=seed.poi.longitude,
                    count=1,
                    station=seed.poi,
                )
            )
            continue

        center_x = sum(member.x for member in members) / len(members)
        center_y = sum(member.y for member in members) / len(members)
        clusters.append(
            MapCluster(
                latitude=_y_to_latitude(center_y / world_px),
                longitude=_x_to_longitude(center_x / world_px),
                count=len(members),
            )
        )

    return tuple(clusters)


class PoiMapController:
    """Carga teselas cercanas a la cámara y calcula los clusters visibles."""

    def __init__(
        self,
        repository: PoiRepository,
        *,
        cluster_radius_px: float = DEFAULT_CLUSTER_RADIUS_PX,
        preload_ratio: float = DEFAULT_PRELOAD_RATIO,
        retain_ratio: float = DEFAULT_RETAIN_RATIO,
        marker_margin_px: float = DEFAULT_MARKER_MARGIN_PX,
    ) -> None:
        if preload_ratio < 0:
            raise ValueError("El margen de precarga no puede ser negativo.")
        if retain_ratio < preload_ratio:
            raise ValueError("El margen de retención debe cubrir el de precarga.")
        if cluster_radius_px <= 0 or marker_margin_px < 0:
            raise ValueError("Los márgenes del clustering no son válidos.")

        self._repository = repository
        self._cluster_radius_px = cluster_radius_px
        self._preload_ratio = preload_ratio
        self._retain_ratio = retain_ratio
        self._marker_margin_px = marker_margin_px

        self._level: int | None = None
        self._active_tiles: set[TileId] = set()
        self._tile_points: dict[TileId, tuple[Poi, ...]] = {}
        self._cluster_cache_key: tuple[float, frozenset[TileId]] | None = None
        self._cluster_cache: tuple[MapCluster, ...] = ()

    @property
    def active_tiles(self) -> frozenset[TileId]:
        return frozenset(self._active_tiles)

    @property
    def loaded_points(self) -> int:
        return sum(len(points) for points in self._tile_points.values())

    def set_repository(self, repository: PoiRepository) -> None:
        """Sustituye los datos de estaciones e invalida la caché de teselas."""
        if repository is self._repository:
            return
        self._repository = repository
        self._level = None
        self._active_tiles.clear()
        self._tile_points.clear()
        self._cluster_cache_key = None
        self._cluster_cache = ()

    def update_viewport(self, viewport: MapViewport) -> ViewportUpdate:
        """Actualiza las teselas activas y devuelve solo los nodos visibles."""
        self._validate_viewport(viewport)

        level = min(max(math.floor(viewport.zoom), 0), MAX_TILE_LEVEL)
        if level != self._level:
            self._reset_level(level)

        tile_count = 1 << level
        world_px = TILE_SIZE_PX * (2.0**viewport.zoom)
        center_x = _longitude_to_x(viewport.longitude) * world_px
        center_y = _latitude_to_y(viewport.latitude) * world_px
        rotation_radians = math.radians(viewport.rotation)

        viewport_rect = self._viewport_rect(
            center_x=center_x,
            center_y=center_y,
            width=viewport.width,
            height=viewport.height,
            rotation_radians=rotation_radians,
        )
        load_rect = _expand_rect(
            viewport_rect,
            viewport.width * self._preload_ratio,
            viewport.height * self._preload_ratio,
        )
        retain_rect = _expand_rect(
            viewport_rect,
            viewport.width * self._retain_ratio,
            viewport.height * self._retain_ratio,
        )

        tiles_to_load = _tiles_for_rect(
            load_rect, tile_count, world_px
        ) - self._active_tiles
        tiles_to_retain = _tiles_for_rect(retain_rect, tile_count, world_px)

        self._active_tiles = (self._active_tiles & tiles_to_retain) | tiles_to_load
        for tile in tiles_to_load:
            self._tile_points[tile] = self._repository.pois_in_tile(
                tile.level, tile.x, tile.y
            )
        for tile in tuple(self._tile_points):
            if tile not in self._active_tiles:
                self._tile_points.pop(tile)

        active_tiles = frozenset(self._active_tiles)

        cache_key = (viewport.zoom, active_tiles)
        if cache_key != self._cluster_cache_key:
            points: list[Poi] = []
            for tile in sorted(self._active_tiles, key=lambda item: (item.y, item.x)):
                points.extend(self._tile_points[tile])
            self._cluster_cache = cluster_points(
                points,
                zoom=viewport.zoom,
                reference_latitude=viewport.latitude,
                reference_longitude=viewport.longitude,
                radius_px=self._cluster_radius_px,
            )
            self._cluster_cache_key = cache_key

        visible = tuple(
            cluster
            for cluster in self._cluster_cache
            if self._is_visible(
                cluster=cluster,
                center_x=center_x,
                center_y=center_y,
                world_px=world_px,
                width=viewport.width,
                height=viewport.height,
                rotation_radians=rotation_radians,
            )
        )
        return ViewportUpdate(
            clusters=visible,
            active_tiles=active_tiles,
            loaded_points=self.loaded_points,
        )

    def _reset_level(self, level: int) -> None:
        self._level = level
        self._active_tiles.clear()
        self._tile_points.clear()
        self._cluster_cache_key = None
        self._cluster_cache = ()

    @staticmethod
    def _validate_viewport(viewport: MapViewport) -> None:
        numeric_values = (
            viewport.latitude,
            viewport.longitude,
            viewport.zoom,
            viewport.width,
            viewport.height,
            viewport.rotation,
        )
        if not all(math.isfinite(value) for value in numeric_values):
            raise ValueError("La cámara contiene valores no finitos.")
        if viewport.zoom < 0:
            raise ValueError("El zoom no puede ser negativo.")
        if viewport.width <= 0 or viewport.height <= 0:
            raise ValueError("El tamaño del mapa debe ser mayor que cero.")
        if not -90 <= viewport.latitude <= 90:
            raise ValueError("La latitud de la cámara no es válida.")

    @staticmethod
    def _viewport_rect(
        *,
        center_x: float,
        center_y: float,
        width: float,
        height: float,
        rotation_radians: float,
    ) -> _PixelRect:
        half_width = width / 2.0
        half_height = height / 2.0
        cosine = math.cos(rotation_radians)
        sine = math.sin(rotation_radians)

        horizontal_offsets: list[float] = []
        vertical_offsets: list[float] = []
        for offset_x, offset_y in (
            (-half_width, -half_height),
            (half_width, -half_height),
            (half_width, half_height),
            (-half_width, half_height),
        ):
            horizontal_offsets.append(offset_x * cosine - offset_y * sine)
            vertical_offsets.append(offset_x * sine + offset_y * cosine)

        return _PixelRect(
            left=center_x + min(horizontal_offsets),
            top=center_y + min(vertical_offsets),
            right=center_x + max(horizontal_offsets),
            bottom=center_y + max(vertical_offsets),
        )

    def _is_visible(
        self,
        *,
        cluster: MapCluster,
        center_x: float,
        center_y: float,
        world_px: float,
        width: float,
        height: float,
        rotation_radians: float,
    ) -> bool:
        point_x = _longitude_to_x(cluster.longitude) * world_px
        point_x += world_px * round((center_x - point_x) / world_px)
        point_y = _latitude_to_y(cluster.latitude) * world_px

        offset_x = point_x - center_x
        offset_y = point_y - center_y
        margin = self._marker_margin_px

        if abs(rotation_radians) > 1e-9:
            # El rectángulo girado queda dentro de esta circunferencia. Así no
            # se pierde ningún nodo sea cual sea el signo de la rotación.
            radius = math.hypot(width, height) / 2.0 + margin
            return offset_x**2 + offset_y**2 <= radius**2

        return (
            -width / 2.0 - margin <= offset_x <= width / 2.0 + margin
            and -height / 2.0 - margin <= offset_y <= height / 2.0 + margin
        )


def _expand_rect(rect: _PixelRect, horizontal: float, vertical: float) -> _PixelRect:
    return _PixelRect(
        left=rect.left - horizontal,
        top=rect.top - vertical,
        right=rect.right + horizontal,
        bottom=rect.bottom + vertical,
    )


def _tiles_for_rect(
    rect: _PixelRect, tile_count: int, world_px: float
) -> set[TileId]:
    scale = tile_count / world_px
    epsilon = max(1.0, abs(rect.right), abs(rect.bottom)) * 1e-12

    first_x = math.floor(rect.left * scale)
    last_x = math.floor((rect.right - epsilon) * scale)
    first_y = max(0, math.floor(rect.top * scale))
    last_y = min(tile_count - 1, math.floor((rect.bottom - epsilon) * scale))

    tiles: set[TileId] = set()
    if first_y > last_y:
        return tiles
    for x in range(first_x, last_x + 1):
        normalized_x = x % tile_count
        for y in range(first_y, last_y + 1):
            tiles.add(TileId(level=tile_count.bit_length() - 1, x=normalized_x, y=y))
    return tiles
