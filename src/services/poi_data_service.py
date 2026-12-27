from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from services.poi_service import parse_pois

logger = logging.getLogger(__name__)

POI_GEOJSON_URL = "http://ea7dfh.com/estaciones_servicio.geojson"
POI_GEOJSON_STORAGE_NAME = "poi/estaciones_servicio.geojson"
POI_METADATA_STORAGE_NAME = "poi/estaciones_servicio.meta.json"
REQUEST_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
DOWNLOAD_ERROR_MESSAGE = (
    "No se pudieron descargar los datos de estaciones. "
    "Comprueba tu conexión e inténtalo de nuevo."
)
SAVE_ERROR_MESSAGE = (
    "No se pudieron guardar los datos de estaciones en el dispositivo."
)
INVALID_DATA_MESSAGE = "El archivo de estaciones recibido no es válido."


class PoiDataError(Exception):
    """Error al descargar, validar o guardar el GeoJSON de estaciones."""


class ByteStorage(Protocol):
    """Almacenamiento asíncrono de bytes compatible con ft.FileStorage."""

    async def read(self, name: str) -> bytes | None: ...

    async def write(self, name: str, data: bytes) -> None: ...


@dataclass(frozen=True, slots=True)
class PoiDataset:
    """Contenido del GeoJSON y metadatos de la versión almacenada."""

    content: bytes
    sha256: str
    etag: str | None = None
    last_modified: str | None = None
    updated: bool = False


@dataclass(frozen=True, slots=True)
class _DatasetMetadata:
    sha256: str
    etag: str | None = None
    last_modified: str | None = None

    @classmethod
    def from_bytes(cls, raw: bytes) -> _DatasetMetadata | None:
        try:
            document: Any = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        if not isinstance(document, Mapping):
            return None
        sha256 = document.get("sha256")
        if not isinstance(sha256, str) or not sha256:
            return None
        etag = document.get("etag")
        last_modified = document.get("last_modified")
        return cls(
            sha256=sha256,
            etag=etag if isinstance(etag, str) else None,
            last_modified=(
                last_modified if isinstance(last_modified, str) else None
            ),
        )

    def to_bytes(self) -> bytes:
        return json.dumps(
            {
                "sha256": self.sha256,
                "etag": self.etag,
                "last_modified": self.last_modified,
            },
            separators=(",", ":"),
        ).encode("utf-8")


class PoiDataService:
    """Descarga el GeoJSON desde un CDN y lo mantiene en el almacenamiento local."""

    def __init__(
        self,
        storage: ByteStorage,
        *,
        url: str = POI_GEOJSON_URL,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._storage = storage
        self._url = url
        self._client = client

    async def load_cached(self) -> PoiDataset | None:
        """Devuelve la copia local si existe y su hash es válido."""
        try:
            content = await self._storage.read(POI_GEOJSON_STORAGE_NAME)
            metadata_raw = await self._storage.read(POI_METADATA_STORAGE_NAME)
        except Exception:
            logger.warning(
                "No se pudo leer la caché de estaciones",
                exc_info=True,
            )
            return None

        if content is None or metadata_raw is None:
            return None

        metadata = _DatasetMetadata.from_bytes(metadata_raw)
        if metadata is None:
            logger.warning("Los metadatos de la caché de estaciones no son válidos")
            return None

        digest = hashlib.sha256(content).hexdigest()
        if digest != metadata.sha256:
            logger.warning("La caché de estaciones está corrupta o incompleta")
            return None

        return PoiDataset(
            content=content,
            sha256=metadata.sha256,
            etag=metadata.etag,
            last_modified=metadata.last_modified,
        )

    async def fetch_update(
        self, cached: PoiDataset | None = None
    ) -> PoiDataset | None:
        """Comprueba el CDN y devuelve una nueva versión si ha cambiado.

        Devuelve ``None`` si el servidor responde 304 o si el contenido es
        idéntico a la copia local. Lanza :class:`PoiDataError` si la descarga
        falla o el archivo recibido no es válido, sin modificar la caché.
        """
        headers = {"Cache-Control": "no-cache"}
        if cached is not None:
            if cached.etag:
                headers["If-None-Match"] = cached.etag
            if cached.last_modified:
                headers["If-Modified-Since"] = cached.last_modified

        try:
            response = await self._get(headers)
        except httpx.HTTPError as exc:
            logger.warning(
                "No se pudo consultar %s",
                self._url,
                exc_info=True,
            )
            raise PoiDataError(DOWNLOAD_ERROR_MESSAGE) from exc

        if response.status_code == 304:
            if cached is None:
                logger.warning("El servidor devolvió 304 sin copia local")
                raise PoiDataError(DOWNLOAD_ERROR_MESSAGE)
            return None

        if not 200 <= response.status_code < 300:
            logger.warning(
                "Respuesta HTTP %s al descargar %s",
                response.status_code,
                self._url,
            )
            raise PoiDataError(DOWNLOAD_ERROR_MESSAGE)

        content = response.content
        digest = hashlib.sha256(content).hexdigest()
        etag = response.headers.get("etag")
        last_modified = response.headers.get("last-modified")

        if cached is not None and digest == cached.sha256:
            try:
                await self._write_metadata(etag, last_modified, digest)
            except Exception:
                logger.warning(
                    "No se pudieron actualizar los metadatos de la caché",
                    exc_info=True,
                )
            return None

        try:
            pois = parse_pois(content)
            if not pois:
                raise ValueError("El GeoJSON no contiene estaciones válidas.")
        except ValueError as exc:
            logger.warning(
                "El GeoJSON descargado desde %s no es válido",
                self._url,
                exc_info=True,
            )
            raise PoiDataError(INVALID_DATA_MESSAGE) from exc

        try:
            await self._storage.write(POI_GEOJSON_STORAGE_NAME, content)
            await self._write_metadata(etag, last_modified, digest)
        except Exception as exc:
            logger.warning(
                "No se pudo guardar el GeoJSON de estaciones",
                exc_info=True,
            )
            raise PoiDataError(SAVE_ERROR_MESSAGE) from exc

        return PoiDataset(
            content=content,
            sha256=digest,
            etag=etag,
            last_modified=last_modified,
            updated=True,
        )

    async def _write_metadata(
        self,
        etag: str | None,
        last_modified: str | None,
        digest: str,
    ) -> None:
        metadata = _DatasetMetadata(
            sha256=digest,
            etag=etag,
            last_modified=last_modified,
        )
        await self._storage.write(
            POI_METADATA_STORAGE_NAME,
            metadata.to_bytes(),
        )

    async def _get(self, headers: dict[str, str]) -> httpx.Response:
        if self._client is not None:
            return await self._client.get(
                self._url,
                headers=headers,
                follow_redirects=True,
            )
        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            return await client.get(self._url, headers=headers)
