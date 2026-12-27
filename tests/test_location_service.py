from __future__ import annotations

from types import SimpleNamespace

import pytest
import flet_geolocator as ftg

from services.location_service import (
    DeviceLocation,
    LocationError,
    LocationService,
)


class _FakeGeolocator:
    def __init__(
        self,
        *,
        service_enabled: bool = True,
        permission: ftg.GeolocatorPermissionStatus = (
            ftg.GeolocatorPermissionStatus.WHILE_IN_USE
        ),
        requested_permission: ftg.GeolocatorPermissionStatus | None = None,
        last_known: object | None = None,
        current: object | None = None,
        current_error: Exception | None = None,
    ) -> None:
        self.service_enabled = service_enabled
        self.permission = permission
        self.requested_permission = requested_permission or permission
        self.last_known = last_known
        self.current = current
        self.current_error = current_error
        self.on_position_change = None
        self.on_error = None
        self.update_calls = 0
        self.last_known_calls = 0
        self.current_calls = 0

    async def is_location_service_enabled(self) -> bool:
        return self.service_enabled

    async def get_permission_status(self) -> ftg.GeolocatorPermissionStatus:
        return self.permission

    async def request_permission(self) -> ftg.GeolocatorPermissionStatus:
        self.permission = self.requested_permission
        return self.permission

    async def get_last_known_position(self):
        self.last_known_calls += 1
        return self.last_known

    async def get_current_position(self):
        self.current_calls += 1
        if self.current_error is not None:
            raise self.current_error
        return self.current

    def update(self) -> None:
        self.update_calls += 1


def _position(latitude: float, longitude: float) -> SimpleNamespace:
    return SimpleNamespace(latitude=latitude, longitude=longitude)


def _service(fake: _FakeGeolocator) -> LocationService:
    service = LocationService()
    service._geolocator = fake  # type: ignore[assignment]
    return service


@pytest.mark.asyncio
async def test_uses_last_known_position_before_requesting_current() -> None:
    fake = _FakeGeolocator(last_known=_position(40.4, -3.7))
    service = _service(fake)

    location = await service.get_current_location()

    assert location == DeviceLocation(latitude=40.4, longitude=-3.7)
    assert fake.last_known_calls == 1
    assert fake.current_calls == 0


@pytest.mark.asyncio
async def test_falls_back_to_current_position_when_no_last_known() -> None:
    fake = _FakeGeolocator(
        last_known=None,
        current=_position(41.0, 2.0),
    )
    service = _service(fake)

    location = await service.get_current_location()

    assert location == DeviceLocation(latitude=41.0, longitude=2.0)
    assert fake.last_known_calls == 1
    assert fake.current_calls == 1


@pytest.mark.asyncio
async def test_timeout_is_reported_with_specific_message() -> None:
    fake = _FakeGeolocator(
        current_error=RuntimeError("Location request timed out."),
    )
    service = _service(fake)

    with pytest.raises(LocationError, match="tardó demasiado"):
        await service.get_current_location()


@pytest.mark.asyncio
async def test_disabled_location_service_raises() -> None:
    service = _service(_FakeGeolocator(service_enabled=False))

    with pytest.raises(LocationError, match="desactivada"):
        await service.get_current_location()


@pytest.mark.asyncio
async def test_permission_request_denied_raises() -> None:
    fake = _FakeGeolocator(
        permission=ftg.GeolocatorPermissionStatus.DENIED,
        requested_permission=ftg.GeolocatorPermissionStatus.DENIED_FOREVER,
    )
    service = _service(fake)

    with pytest.raises(LocationError, match="denegado permanentemente"):
        await service.ensure_location_access()


def test_tracking_registers_callbacks_and_notifies_location_changes() -> None:
    fake = _FakeGeolocator()
    service = _service(fake)
    received: list[DeviceLocation] = []

    service.start_tracking(received.append)

    assert fake.update_calls == 1
    assert fake.on_position_change is not None
    assert fake.on_error is not None

    fake.on_position_change(
        SimpleNamespace(position=_position(40.4168, -3.7038))
    )
    assert received == [DeviceLocation(latitude=40.4168, longitude=-3.7038)]

    service.stop_tracking()
    assert fake.on_position_change is None
    assert fake.on_error is None
    assert fake.update_calls == 2
