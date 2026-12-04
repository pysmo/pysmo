"""Builders for station, sensor, and channel identities in tests."""

from pysmo import MiniSensor, MiniStation
from pysmo.lib.identities import (
    ChannelIdentity,
    SensorIdentity,
    StationIdentity,
)


def channel_identity(
    network_code: str, station_code: str, location_code: str, channel_code: str
) -> ChannelIdentity:
    """A channel identity from its four codes."""
    station = StationIdentity(network_code=network_code, code=station_code)
    sensor = SensorIdentity(station=station, code=location_code)
    return ChannelIdentity(sensor=sensor, code=channel_code)


def mini_sensor(
    network_code: str,
    station_code: str,
    location_code: str,
    *,
    latitude: float,
    longitude: float,
) -> MiniSensor:
    """A sensor and its station, both at the given location."""
    station = MiniStation(
        identity=StationIdentity(network_code=network_code, code=station_code),
        latitude=latitude,
        longitude=longitude,
    )
    return MiniSensor(
        identity=SensorIdentity(station=station.identity, code=location_code),
        station=station,
        latitude=latitude,
        longitude=longitude,
    )
