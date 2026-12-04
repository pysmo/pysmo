"""Tests for the SEED identities of stations, sensors, and channels."""

import pickle

import attrs
import pytest

from pysmo import MiniSensor, MiniStation, Sensor, Station
from pysmo.classes import SAC
from pysmo.lib.identities import (
    ChannelIdentity,
    SensorIdentity,
)


class TestNormalisation:
    def test_surrounding_whitespace_is_stripped(self) -> None:
        assert ChannelIdentity.from_codes(
            " IU", "ANMO ", " 00 ", "BHZ  "
        ) == ChannelIdentity.from_codes("IU", "ANMO", "00", "BHZ")

    @pytest.mark.parametrize("blank", ["", " ", "  ", "--", " -- "])
    def test_blank_location_codes_become_empty(self, blank: str) -> None:
        assert (
            ChannelIdentity.from_codes("IU", "ANMO", blank, "BHZ").sensor.location_code
            == ""
        )

    def test_other_location_codes_are_kept(self) -> None:
        assert (
            ChannelIdentity.from_codes("IU", "ANMO", "-", "BHZ").sensor.location_code
            == "-"
        )
        assert (
            ChannelIdentity.from_codes("IU", "ANMO", "0", "BHZ").sensor.location_code
            == "0"
        )

    def test_case_is_preserved(self) -> None:
        assert (
            str(ChannelIdentity.from_codes("iu", "anmo", "a0", "bhz"))
            == "iu.anmo.a0.bhz"
        )

    def test_no_length_limits(self) -> None:
        assert (
            ChannelIdentity.from_codes("XXXXXXXX", "LONGNAME", "123", "Z").channel_code
            == "Z"
        )

    def test_evolve_normalises_again(self) -> None:
        sensor = ChannelIdentity.from_codes("IU", "ANMO", "00", "BHZ").sensor
        assert attrs.evolve(sensor, location_code="--").location_code == ""


class TestValidation:
    @pytest.mark.parametrize(
        ("network_code", "station_code", "channel_code"),
        [("", "ANMO", "BHZ"), ("IU", "  ", "BHZ"), ("IU", "ANMO", " ")],
    )
    def test_empty_codes_are_refused(
        self, network_code: str, station_code: str, channel_code: str
    ) -> None:
        with pytest.raises(ValueError):
            ChannelIdentity.from_codes(network_code, station_code, "00", channel_code)

    def test_nested_types_are_checked(self) -> None:
        with pytest.raises(TypeError):
            SensorIdentity(station=("IU", "ANMO"))  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            ChannelIdentity(
                sensor="IU.ANMO.00",  # type: ignore[arg-type]
                channel_code="BHZ",
            )

    def test_frozen(self) -> None:
        channel = ChannelIdentity.from_codes("IU", "ANMO", "00", "BHZ")
        with pytest.raises(attrs.exceptions.FrozenInstanceError):
            channel.channel_code = "BHN"  # type: ignore[misc]


class TestValues:
    def test_equal_identities_hash_alike(self) -> None:
        keys = {
            ChannelIdentity.from_codes("IU", "ANMO", "--", "BHZ"),
            ChannelIdentity.from_codes("IU", "ANMO", "", "BHZ"),
        }
        assert len(keys) == 1

    @pytest.mark.parametrize(
        ("location_code", "labels"),
        [
            ("00", ("IU.ANMO", "IU.ANMO.00", "IU.ANMO.00.BHZ")),
            ("", ("IU.ANMO", "IU.ANMO.", "IU.ANMO..BHZ")),
        ],
    )
    def test_labels(self, location_code: str, labels: tuple[str, str, str]) -> None:
        channel = ChannelIdentity.from_codes("IU", "ANMO", location_code, "BHZ")
        assert (
            str(channel.sensor.station),
            str(channel.sensor),
            str(channel),
        ) == labels

    def test_pickle_round_trip(self) -> None:
        channel = ChannelIdentity.from_codes("IU", "ANMO", "00", "BHZ")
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
