from __future__ import annotations

import json
from pathlib import Path

from services.poi_service import (
    GeoBounds,
    PoiRepository,
    load_pois,
)

FIXTURE_PATH = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "estaciones_servicio.geojson"
)


def _repository() -> PoiRepository:
    return PoiRepository.from_path(FIXTURE_PATH)


def test_repository_loads_all_stations_with_typed_data() -> None:
    repository = _repository()

    assert repository.poi_count == 34

    first = repository.all_pois[0]
    assert first.name == "CRED LAS CHUMBERAS"
    assert first.latitude == 28.4647
    assert first.longitude == -16.3049
    assert first.schedule == "L-D: 24H"
    assert "Cafetería/Bar" in first.services
    assert [fuel.kind for fuel in first.fuels] == ["Gasolina 95", "Diesel"]
    assert first.fuels[0].price_with_iva == 1.239


def test_bounds_query_matches_brute_force_filter() -> None:
    repository = _repository()
    bounds = GeoBounds(south=40.3, west=-3.9, north=40.5, east=-3.6)

    result = repository.pois_in_bounds(bounds)
    expected = tuple(
        poi
        for poi in repository.all_pois
        if 40.3 <= poi.latitude <= 40.5 and -3.9 <= poi.longitude <= -3.6
    )

    assert {poi.id for poi in result} == {poi.id for poi in expected}
    assert result
    assert all(bounds.contains(poi.latitude, poi.longitude) for poi in result)


def test_wrapped_bounds_include_longitudes_on_both_sides() -> None:
    bounds = GeoBounds(south=-10, west=170, north=10, east=-170)

    assert bounds.contains(0, 179.5)
    assert bounds.contains(0, -179.5)
    assert not bounds.contains(0, 0)


def test_tiles_partition_all_stations_without_duplicates() -> None:
    repository = _repository()
    level = 5
    tile_count = 1 << level
    station_ids: list[str] = []

    for x in range(tile_count):
        for y in range(tile_count):
            stations = repository.pois_in_tile(level, x, y)
            station_ids.extend(station.id for station in stations)

    assert len(station_ids) == repository.poi_count
    assert len(set(station_ids)) == repository.poi_count
    assert repository.pois_in_tile(level, tile_count + 3, 10) == repository.pois_in_tile(
        level, 3, 10
    )
    assert repository.pois_in_tile(level, 3, -1) == ()
    assert repository.pois_in_tile(level, 3, tile_count) == ()


def test_invalid_features_are_ignored(tmp_path) -> None:
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [-3.7, 40.4]},
                "properties": {"codigo": "1", "estacion": "Válida"},
            },
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [200, 40.4]},
                "properties": {"codigo": "2", "estacion": "Fuera de rango"},
            },
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": []},
                "properties": {"codigo": "3", "estacion": "Geometría incorrecta"},
            },
        ],
    }
    path = tmp_path / "stations.geojson"
    path.write_text(json.dumps(geojson), encoding="utf-8")

    pois = load_pois(path)

    assert len(pois) == 1
    assert pois[0].name == "Válida"
    assert pois[0].fuels == ()
    assert pois[0].services == ()


def test_repository_can_be_loaded_from_bytes() -> None:
    repository = PoiRepository.from_bytes(FIXTURE_PATH.read_bytes())

    assert repository.poi_count == 34
    assert load_pois(FIXTURE_PATH) == repository.all_pois
