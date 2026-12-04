"""Tests for the SEED identities of stations, sensors, and channels."""

import pickle

import attrs
import pytest

from pysmo import MiniSensor, MiniStation, Sensor, Station
from pysmo.classes import SAC
from pysmo.lib.identities import (
    ChannelIdentity,
    SensorIdentity,
    StationIdentity,
)


def _channel(
    network_code: str, station_code: str, location_code: str, channel_code: str
) -> ChannelIdentity:
    station = StationIdentity(network_code=network_code, code=station_code)
    sensor = SensorIdentity(station=station, code=location_code)
    return ChannelIdentity(sensor=sensor, code=channel_code)


class TestNormalisation:
    def test_surrounding_whitespace_is_stripped(self) -> None:
        assert _channel(" IU", "ANMO ", " 00 ", "BHZ  ") == _channel(
            "IU", "ANMO", "00", "BHZ"
        )

    @pytest.mark.parametrize("blank", ["", " ", "  ", "--", " -- "])
    def test_blank_location_codes_become_empty(self, blank: str) -> None:
        assert _channel("IU", "ANMO", blank, "BHZ").sensor.code == ""

    def test_other_location_codes_are_kept(self) -> None:
        assert _channel("IU", "ANMO", "-", "BHZ").sensor.code == "-"
        assert _channel("IU", "ANMO", "0", "BHZ").sensor.code == "0"

    def test_case_is_preserved(self) -> None:
        assert str(_channel("iu", "anmo", "a0", "bhz")) == "iu.anmo.a0.bhz"

    def test_no_length_limits(self) -> None:
        assert _channel("XXXXXXXX", "LONGNAME", "123", "Z").code == "Z"

    def test_evolve_normalises_again(self) -> None:
        sensor = _channel("IU", "ANMO", "00", "BHZ").sensor
        assert attrs.evolve(sensor, code="--").code == ""


class TestValidation:
    @pytest.mark.parametrize(
        ("network_code", "station_code", "channel_code"),
        [("", "ANMO", "BHZ"), ("IU", "  ", "BHZ"), ("IU", "ANMO", " ")],
    )
    def test_empty_codes_are_refused(
        self, network_code: str, station_code: str, channel_code: str
    ) -> None:
        with pytest.raises(ValueError):
            _channel(network_code, station_code, "00", channel_code)

    def test_nested_types_are_checked(self) -> None:
        with pytest.raises(TypeError):
            SensorIdentity(station=("IU", "ANMO"))  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            ChannelIdentity(sensor="IU.ANMO.00", code="BHZ")  # type: ignore[arg-type]

    def test_frozen(self) -> None:
        channel = _channel("IU", "ANMO", "00", "BHZ")
        with pytest.raises(attrs.exceptions.FrozenInstanceError):
            channel.code = "BHN"  # type: ignore[misc]


class TestValues:
    def test_equal_identities_hash_alike(self) -> None:
        keys = {_channel("IU", "ANMO", "--", "BHZ"), _channel("IU", "ANMO", "", "BHZ")}
        assert len(keys) == 1

    @pytest.mark.parametrize(
        ("location_code", "labels"),
        [
            ("00", ("IU.ANMO", "IU.ANMO.00", "IU.ANMO.00.BHZ")),
            ("", ("IU.ANMO", "IU.ANMO.", "IU.ANMO..BHZ")),
        ],
    )
    def test_labels(self, location_code: str, labels: tuple[str, str, str]) -> None:
        channel = _channel("IU", "ANMO", location_code, "BHZ")
        assert (
            str(channel.sensor.station),
            str(channel.sensor),
            str(channel),
        ) == labels

    def test_pickle_round_trip(self) -> None:
        channel = _channel("IU", "ANMO", "00", "BHZ")
        restored = pickle.loads(pickle.dumps(channel))
        assert restored == channel
        assert type(restored).__module__ == "pysmo.lib.identities"


def _static_typing_checks(station: MiniStation, sensor: MiniSensor, sac: SAC) -> None:
    """Compile-time only (pytest-mypy): what satisfies which protocol."""
    as_station: Station = station
    as_sensor: Sensor = sensor
    sac_station: Station = sac.station
    sac_sensor: Sensor = sac.sensor
    _ = (as_station, as_sensor, sac_station, sac_sensor)
