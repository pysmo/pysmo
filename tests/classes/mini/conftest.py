import pytest

from pysmo import MiniSensor, MiniStation
from pysmo.lib.identities import SensorIdentity, StationIdentity


@pytest.fixture()
def station() -> MiniStation:
    return MiniStation(
        identity=StationIdentity(network_code="IU", station_code="ANMO"),
        latitude=34.9459,
        longitude=-106.4572,
        elevation=1820,
    )


@pytest.fixture()
def sensor(station: MiniStation) -> MiniSensor:
    return MiniSensor(
        identity=SensorIdentity(station=station.identity, location_code="00"),
        station=station,
        latitude=34.95,
        longitude=-106.46,
    )
