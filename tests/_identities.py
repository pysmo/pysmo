"""Builders for sensors in tests."""

from pysmo import MiniSensor, MiniStation
from pysmo.lib.identities import SensorIdentity, StationIdentity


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
        identity=StationIdentity(network_code=network_code, station_code=station_code),
        latitude=latitude,
        longitude=longitude,
    )
    return MiniSensor(
        identity=SensorIdentity(station=station.identity, location_code=location_code),
        station=station,
        latitude=latitude,
        longitude=longitude,
    )
