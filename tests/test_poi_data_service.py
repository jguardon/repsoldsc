from __future__ import annotations

import hashlib
import json

import httpx
import pytest

from services.poi_data_service import (
    POI_GEOJSON_STORAGE_NAME,
    POI_METADATA_STORAGE_NAME,
    PoiDataError,
    PoiDataService,
)

URL = "https://cdn.example.test/estaciones_servicio.geojson"
LAST_MODIFIED = "Sun, 27 Dec 2026 23:17:48 GMT"


def _geojson(name: str = "Estación A") -> bytes:
    return json.dumps(
        {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-3.7, 40.4]},
                    "properties": {"codigo": "1", "estacion": name},
                }
            ],
        }
    ).encode("utf-8")


GEOJSON_V1 = _geojson("Estación v1")
GEOJSON_V2 = _geojson("Estación v2")


class _MemoryStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.writes: list[str] = []

    async def read(self, name: str) -> bytes | None:
        return self.files.get(name)

    async def write(self, name: str, data: bytes) -> None:
        self.files[name] = data
        self.writes.append(name)


async def _seed(
    storage: _MemoryStorage,
    content: bytes = GEOJSON_V1,
    *,
    etag: str = '"v1"',
) -> PoiDataService:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=content,
            headers={"etag": etag, "last-modified": LAST_MODIFIED},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        service = PoiDataService(storage, url=URL, client=client)
        dataset = await service.fetch_update()
    assert dataset is not None
    return PoiDataService(storage, url=URL)


@pytest.mark.asyncio
async def test_first_download_is_persisted_with_metadata() -> None:
    storage = _MemoryStorage()
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            content=GEOJSON_V1,
            headers={"etag": '"v1"', "last-modified": LAST_MODIFIED},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        service = PoiDataService(storage, url=URL, client=client)
        dataset = await service.fetch_update()
        cached = await service.load_cached()

    assert dataset is not None
    assert dataset.content == GEOJSON_V1
    assert dataset.sha256 == hashlib.sha256(GEOJSON_V1).hexdigest()
    assert dataset.updated is True
    assert requests[0].headers["cache-control"] == "no-cache"
    assert "if-none-match" not in requests[0].headers
    assert storage.files[POI_GEOJSON_STORAGE_NAME] == GEOJSON_V1

    metadata = json.loads(storage.files[POI_METADATA_STORAGE_NAME])
    assert metadata["sha256"] == dataset.sha256
    assert metadata["etag"] == '"v1"'
    assert metadata["last_modified"] == LAST_MODIFIED
    assert cached is not None
    assert cached.content == GEOJSON_V1
    assert cached.etag == '"v1"'
    assert cached.last_modified == LAST_MODIFIED
    assert cached.updated is False


@pytest.mark.asyncio
async def test_conditional_request_uses_cache_on_304() -> None:
    storage = _MemoryStorage()
    await _seed(storage)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(304)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        service = PoiDataService(storage, url=URL, client=client)
        cached = await service.load_cached()
        result = await service.fetch_update(cached=cached)
        after = await service.load_cached()

    assert result is None
    assert requests[0].headers["if-none-match"] == '"v1"'
    assert requests[0].headers["if-modified-since"] == LAST_MODIFIED
    assert after is not None
    assert after.content == GEOJSON_V1


@pytest.mark.asyncio
async def test_new_version_replaces_cached_dataset() -> None:
    storage = _MemoryStorage()
    await _seed(storage)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=GEOJSON_V2,
            headers={"etag": '"v2"', "last-modified": LAST_MODIFIED},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        service = PoiDataService(storage, url=URL, client=client)
        cached = await service.load_cached()
        updated = await service.fetch_update(cached=cached)
        after = await service.load_cached()

    assert updated is not None
    assert updated.content == GEOJSON_V2
    assert updated.etag == '"v2"'
    assert after is not None
    assert after.content == GEOJSON_V2
    assert after.etag == '"v2"'


@pytest.mark.asyncio
async def test_same_content_updates_validators_without_rewriting_data() -> None:
    storage = _MemoryStorage()
    await _seed(storage)
    writes_before = len(storage.writes)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=GEOJSON_V1,
            headers={"etag": '"v1b"', "last-modified": LAST_MODIFIED},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        service = PoiDataService(storage, url=URL, client=client)
        cached = await service.load_cached()
        result = await service.fetch_update(cached=cached)
        after = await service.load_cached()

    assert result is None
    assert storage.writes[writes_before:] == [POI_METADATA_STORAGE_NAME]
    assert after is not None
    assert after.etag == '"v1b"'
    assert after.content == GEOJSON_V1


@pytest.mark.asyncio
async def test_network_error_without_cache_raises() -> None:
    storage = _MemoryStorage()

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        service = PoiDataService(storage, url=URL, client=client)
        with pytest.raises(PoiDataError):
            await service.fetch_update()
        assert await service.load_cached() is None


@pytest.mark.asyncio
async def test_network_error_keeps_cached_dataset() -> None:
    storage = _MemoryStorage()
    await _seed(storage)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        service = PoiDataService(storage, url=URL, client=client)
        cached = await service.load_cached()
        with pytest.raises(PoiDataError):
            await service.fetch_update(cached=cached)
        after = await service.load_cached()

    assert after is not None
    assert after.content == GEOJSON_V1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        b"no es json",
        b'{"type":"FeatureCollection","features":[]}',
    ],
)
async def test_invalid_download_does_not_overwrite_cache(payload: bytes) -> None:
    storage = _MemoryStorage()
    await _seed(storage)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=payload, headers={"etag": '"bad"'})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as client:
        service = PoiDataService(storage, url=URL, client=client)
        cached = await service.load_cached()
        with pytest.raises(PoiDataError):
            await service.fetch_update(cached=cached)
        after = await service.load_cached()

    assert after is not None
    assert after.content == GEOJSON_V1
    assert after.etag == '"v1"'


@pytest.mark.asyncio
async def test_corrupt_cache_is_ignored() -> None:
    storage = _MemoryStorage()
    await _seed(storage)
    storage.files[POI_GEOJSON_STORAGE_NAME] = b"contenido alterado"

    service = PoiDataService(storage, url=URL)

    assert await service.load_cached() is None
