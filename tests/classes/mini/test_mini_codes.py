import pytest

from pysmo import MiniChannelCode, MiniSensorCode, MiniStationCode


class TestMiniCodes:
    def test_from_codes(self) -> None:
        channel = MiniChannelCode.from_codes(
            network="IU", name="ANMO", location="", channel="BHZ"
        )
        assert isinstance(channel.sensor, MiniSensorCode)
        assert isinstance(channel.sensor.station, MiniStationCode)
        assert channel.sensor.location == ""

    def test_validation(self) -> None:
        with pytest.raises(ValueError):
            MiniStationCode(network="", name="ANMO")
        with pytest.raises(ValueError):
            MiniChannelCode.from_codes(
                network="IU", name="ANMO", location=" 00", channel="BHZ"
            )
