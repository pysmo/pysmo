import pytest

from pysmo import MiniChannel, MiniSensor


class TestMiniChannel:
    def test_from_codes(self) -> None:
        channel = MiniChannel.from_codes(
            network="IU",
            name="ANMO",
            location="00",
            channel="BHZ",
            latitude=34.9459,
            longitude=-106.4572,
            elevation=1820,
        )
        assert channel.channel == "BHZ"
        assert channel.sensor.location == "00"
        assert channel.sensor.station.name == "ANMO"
        assert channel.sensor.elevation == 1820.0

    def test_from_codes_stores_two_copies(self) -> None:
        channel = MiniChannel.from_codes(
            network="IU",
            name="ANMO",
            location="00",
            channel="BHZ",
            latitude=34.9459,
            longitude=-106.4572,
        )
        assert channel.sensor.latitude == channel.sensor.station.latitude
        channel.sensor.station.latitude = 35.0
        assert channel.sensor.latitude == 34.9459

    @pytest.mark.parametrize("bad", ["", " BHZ"])
    def test_channel_validation(self, sensor: MiniSensor, bad: str) -> None:
        with pytest.raises(ValueError):
            MiniChannel(channel=bad, sensor=sensor)

    def test_no_length_limit(self, sensor: MiniSensor) -> None:
        assert MiniChannel(channel="Z", sensor=sensor).channel == "Z"
