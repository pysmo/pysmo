import pandas as pd
import pytest

from pysmo import MiniEvent, MiniSensor
from pysmo.lib.identities import ChannelIdentity
from tests._identities import mini_sensor


@pytest.fixture()
def sensor_anmo() -> MiniSensor:
    return mini_sensor("IU", "ANMO", "00", latitude=34.945981, longitude=-106.457133)


@pytest.fixture()
def channel_anmo(sensor_anmo: MiniSensor) -> ChannelIdentity:
    return ChannelIdentity(sensor=sensor_anmo.identity, channel_code="LHZ")


@pytest.fixture()
def sensor_cacb() -> MiniSensor:
    return mini_sensor("BL", "CACB", "00", latitude=-21.680301, longitude=-46.732601)


@pytest.fixture()
def channel_cacb(sensor_cacb: MiniSensor) -> ChannelIdentity:
    return ChannelIdentity(sensor=sensor_cacb.identity, channel_code="BHZ")


@pytest.fixture()
def event_maule() -> MiniEvent:
    return MiniEvent(
        latitude=-36.122,
        longitude=-72.898,
        depth=22900.0,
        time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
    )


@pytest.fixture()
def event_other() -> MiniEvent:
    return MiniEvent(
        latitude=38.297,
        longitude=142.373,
        depth=29000.0,
        time=pd.Timestamp("2011-03-11T05:46:24.12Z"),
    )
