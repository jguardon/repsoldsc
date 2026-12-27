from __future__ import annotations

from pathlib import Path

import pytest

from services.poi_cluster_service import (
    MapViewport,
    PoiMapController,
    cluster_points,
)
from services.poi_service import Poi, PoiRepository

MADRID = (40.4168, -3.7038)
BARCELONA = (41.3874, 2.1686)
FIXTURE_PATH = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "estaciones_servicio.geojson"
)


@pytest.fixture(scope="module")
def repository() -> PoiRepository:
    return PoiRepository.from_path(FIXTURE_PATH)


def _station(identifier: str, latitude: float, longitude: float) -> Poi:
    return Poi(
        id=identifier,
        name=f"Estación {identifier}",
        address="",
        postal_code="",
        locality="",
        province="",
        autonomous_community="",
        schedule="",
        latitude=latitude,
        longitude=longitude,
        services=(),
        fuels=(),
    )


def test_cluster_points_preserves_all_stations(repository: PoiRepository) -> None:
    clusters = cluster_points(
        repository.all_pois,
        zoom=5,
        reference_latitude=MADRID[0],
        reference_longitude=MADRID[1],
    )

    assert sum(cluster.count for cluster in clusters) == repository.poi_count
    assert len(clusters) < repository.poi_count
    for cluster in clusters:
        if cluster.count == 1:
            assert cluster.station is not None
        else:
            assert cluster.station is None
            assert cluster.count > 1


def test_clusters_split_when_zoom_increases(repository: PoiRepository) -> None:
    low_zoom = cluster_points(
        repository.all_pois,
        zoom=5,
        reference_latitude=MADRID[0],
        reference_longitude=MADRID[1],
    )
    high_zoom = cluster_points(
        repository.all_pois,
        zoom=13,
        reference_latitude=MADRID[0],
        reference_longitude=MADRID[1],
    )

    assert len(high_zoom) > len(low_zoom)
    assert sum(cluster.count for cluster in high_zoom) == repository.poi_count


def test_nearby_points_cluster_and_distant_points_stay_separate() -> None:
    stations = [
        _station("a", 0.0, 0.0),
        _station("b", 0.0001, 0.0001),
        _station("c", 0.0, 0.5),
    ]

    clusters = cluster_points(
        stations,
        zoom=10,
        reference_latitude=0.0,
        reference_longitude=0.0,
    )

    assert sorted(cluster.count for cluster in clusters) == [1, 2]


def test_points_across_antimeridian_can_share_a_cluster() -> None:
    stations = [
        _station("east", 0.0, 179.99),
        _station("west", 0.0, -179.99),
    ]

    clusters = cluster_points(
        stations,
        zoom=10,
        reference_latitude=0.0,
        reference_longitude=180.0,
    )

    assert len(clusters) == 1
    assert clusters[0].count == 2
    assert abs(clusters[0].longitude) == pytest.approx(180.0, abs=0.001)


def test_invalid_cluster_arguments_are_rejected() -> None:
    with pytest.raises(ValueError):
        cluster_points(
            [_station("a", 0.0, 0.0)],
            zoom=10,
            reference_latitude=0.0,
            reference_longitude=0.0,
            radius_px=0,
        )


def test_controller_loads_only_a_viewport_fraction(
    repository: PoiRepository,
) -> None:
    controller = PoiMapController(repository)

    update = controller.update_viewport(
        MapViewport(MADRID[0], MADRID[1], zoom=15, width=900, height=700)
    )

    assert update.loaded_points > 0
    assert update.loaded_points < repository.poi_count
    assert update.clusters
    assert sum(cluster.count for cluster in update.clusters) <= update.loaded_points
    assert len(update.active_tiles) < 100


def test_pan_loads_new_tiles_and_evicts_old_ones(
    repository: PoiRepository,
) -> None:
    controller = PoiMapController(repository)

    madrid_update = controller.update_viewport(
        MapViewport(MADRID[0], MADRID[1], zoom=13, width=900, height=700)
    )
    barcelona_update = controller.update_viewport(
        MapViewport(BARCELONA[0], BARCELONA[1], zoom=13, width=900, height=700)
    )

    assert barcelona_update.loaded_points > 0
    assert madrid_update.active_tiles != barcelona_update.active_tiles
    assert madrid_update.active_tiles - barcelona_update.active_tiles
    assert barcelona_update.active_tiles - madrid_update.active_tiles
    assert len(madrid_update.clusters) > 0
    assert len(barcelona_update.clusters) > 0


def test_small_pan_inside_same_tiles_does_not_reload(
    repository: PoiRepository,
) -> None:
    controller = PoiMapController(repository)

    first = controller.update_viewport(
        MapViewport(MADRID[0], MADRID[1], zoom=13, width=900, height=700)
    )
    second = controller.update_viewport(
        MapViewport(MADRID[0] + 0.0001, MADRID[1], zoom=13, width=900, height=700)
    )

    assert first.active_tiles == second.active_tiles
    assert first.loaded_points == second.loaded_points


def test_zoom_level_change_replaces_tiles(repository: PoiRepository) -> None:
    controller = PoiMapController(repository)

    controller.update_viewport(
        MapViewport(MADRID[0], MADRID[1], zoom=13, width=900, height=700)
    )
    update = controller.update_viewport(
        MapViewport(MADRID[0], MADRID[1], zoom=14, width=900, height=700)
    )

    assert update.active_tiles
    assert all(tile.level == 14 for tile in update.active_tiles)
    assert update.loaded_points > 0


def test_empty_area_returns_no_clusters(repository: PoiRepository) -> None:
    controller = PoiMapController(repository)

    update = controller.update_viewport(
        MapViewport(0.0, 0.0, zoom=13, width=900, height=700)
    )

    assert update.clusters == ()
    assert update.loaded_points == 0
    assert update.active_tiles


def test_rotated_viewport_still_contains_central_stations(
    repository: PoiRepository,
) -> None:
    controller = PoiMapController(repository)

    update = controller.update_viewport(
        MapViewport(
            MADRID[0],
            MADRID[1],
            zoom=13,
            width=900,
            height=700,
            rotation=35.0,
        )
    )

    assert update.clusters
    assert all(tile.level == 13 for tile in update.active_tiles)


def test_invalid_viewport_is_rejected(repository: PoiRepository) -> None:
    controller = PoiMapController(repository)

    with pytest.raises(ValueError):
        controller.update_viewport(
            MapViewport(MADRID[0], MADRID[1], zoom=13, width=0, height=700)
        )
    with pytest.raises(ValueError):
        controller.update_viewport(
            MapViewport(MADRID[0], MADRID[1], zoom=-1, width=900, height=700)
        )


def test_set_repository_replaces_station_data(
    repository: PoiRepository,
) -> None:
    controller = PoiMapController(repository)
    viewport = MapViewport(MADRID[0], MADRID[1], zoom=13, width=900, height=700)
    initial = controller.update_viewport(viewport)

    replacement = PoiRepository([_station("new", *MADRID)])
    controller.set_repository(replacement)
    updated = controller.update_viewport(viewport)

    assert initial.loaded_points > 1
    assert updated.loaded_points == 1
    assert updated.clusters[0].station is not None
    assert updated.clusters[0].station.id == "new"
