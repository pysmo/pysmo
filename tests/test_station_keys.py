"""Tests for the station, sensor, channel, and instrument key helpers."""

from pathlib import Path

import attrs
import pytest

from pysmo import (
    Channel,
    ChannelCode,
    MiniChannel,
    MiniChannelCode,
    channel_key,
    instrument_key,
    sensor_key,
    station_key,
)
from pysmo.classes import SAC


@attrs.define
class _StationCode:
    network: str
    name: str


@attrs.define
class _SensorCode:
    location: str
    station: _StationCode


@attrs.define
class _ChannelCode:
    """Codes as a reader might return them, without the Mini classes' checks."""

    channel: str
    sensor: _SensorCode


def _codes(network: str, name: str, location: str, channel: str) -> _ChannelCode:
    station = _StationCode(network=network, name=name)
    return _ChannelCode(
        channel=channel, sensor=_SensorCode(location=location, station=station)
    )


class TestNormalisation:
    def test_surrounding_whitespace_is_stripped(self) -> None:
        codes = _codes(" IU", "ANMO ", " 00 ", "BHZ  ")
        assert channel_key(codes) == ("IU", "ANMO", "00", "BHZ")

    @pytest.mark.parametrize("blank", ["", " ", "  ", "--", " -- "])
    def test_blank_location_codes_become_empty(self, blank: str) -> None:
        assert sensor_key(_codes("IU", "ANMO", blank, "BHZ").sensor)[-1] == ""

    def test_other_location_codes_are_kept(self) -> None:
        assert sensor_key(_codes("IU", "ANMO", "-", "BHZ").sensor)[-1] == "-"
        assert sensor_key(_codes("IU", "ANMO", "0", "BHZ").sensor)[-1] == "0"

    def test_case_is_preserved(self) -> None:
        assert channel_key(_codes("iu", "anmo", "a0", "bhz")) == (
            "iu",
            "anmo",
            "a0",
            "bhz",
        )

    def test_levels_build_on_each_other(self) -> None:
        codes = _codes("IU", "ANMO", "00", "BHZ")
        assert station_key(codes.sensor.station) == ("IU", "ANMO")
        assert sensor_key(codes.sensor) == ("IU", "ANMO", "00")
        assert channel_key(codes) == ("IU", "ANMO", "00", "BHZ")


class TestInstrumentKey:
    def test_components_of_one_instrument_share_a_key(self) -> None:
        keys = {
            instrument_key(_codes("IU", "ANMO", "00", c)) for c in "BHZ BHN BHE".split()
        }
        assert keys == {("IU", "ANMO", "00", "BH")}

    def test_colocated_instruments_differ(self) -> None:
        broadband = instrument_key(_codes("IU", "ANMO", "", "BHZ"))
        strong_motion = instrument_key(_codes("IU", "ANMO", "", "HNZ"))
        assert broadband != strong_motion

    def test_padded_channel_code_is_accepted(self) -> None:
        assert instrument_key(_codes("IU", "ANMO", "00", "BHZ "))[-1] == "BH"

    @pytest.mark.parametrize("channel", ["Z", "BH", "BHZ1", "  "])
    def test_non_three_character_codes_are_refused(self, channel: str) -> None:
        with pytest.raises(ValueError, match="three characters"):
            instrument_key(_codes("IU", "ANMO", "00", channel))


class TestSourcesAgree:
    def test_mini_sac_and_codes_give_the_same_sensor_key(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        sac.native.khole = None
        mini = MiniChannelCode.from_codes(
            network="IU", name="ANMO", location="", channel="BHZ"
        )
        padded = _codes("IU", "ANMO", "  ", "BHZ")
        assert sensor_key(sac.sensor) == sensor_key(mini.sensor)
        assert sensor_key(mini.sensor) == sensor_key(padded.sensor)


def _static_typing_checks(mini: MiniChannel, code: MiniChannelCode) -> None:
    """Compile-time only (pytest-mypy): what satisfies which protocol."""
    as_channel: Channel = mini
    as_code: ChannelCode = mini
    code_only: ChannelCode = code
    _ = (as_channel, as_code, code_only)
