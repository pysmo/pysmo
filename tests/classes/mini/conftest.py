import pytest

from pysmo import MiniSensor, MiniStation


@pytest.fixture()
def station() -> MiniStation:
    return MiniStation(
        network="IU", name="ANMO", latitude=34.9459, longitude=-106.4572, elevation=1820
    )


@pytest.fixture()
def sensor(station: MiniStation) -> MiniSensor:
    return MiniSensor(location="00", station=station, latitude=34.95, longitude=-106.46)
