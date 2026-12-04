"""Tests for pysmo.classes.StationXML."""

from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from pysmo import MiniSensor, MiniStation, Sensor
from pysmo.classes import StationXML, resolve_epochs
from pysmo.exceptions import MissingValueError
from pysmo.lib.converters import to_azimuth
from pysmo.lib.identities import (
    ChannelIdentity,
    SensorIdentity,
    StationIdentity,
)

SINGLE_EPOCH_FIXTURE = (
    Path(__file__).parent.parent
    / "lib"
    / "io"
    / "assets"
    / "stationxml_anmo_single.xml"
)
BULK_FIXTURE = (
    Path(__file__).parent.parent / "lib" / "io" / "assets" / "stationxml_anmo_bulk.xml"
)

SENSOR_BELOW_STATION = b"""\
<?xml version="1.0"?>
<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1">
  <Network code="IU">
    <Station code="ANMO">
      <Latitude>34.9</Latitude><Longitude>-106.5</Longitude><Elevation>1800</Elevation>
      <Channel code="BHZ" locationCode="00" startDate="2000-01-01T00:00:00">
        <Latitude>34.95</Latitude><Longitude>-106.46</Longitude>
        <Elevation>1700</Elevation><Depth>100</Depth>
      </Channel>
    </Station>
  </Network>
</FDSNStationXML>
"""

NO_STATION_LOCATION = b"""\
<?xml version="1.0"?>
<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1">
  <Network code="IU">
    <Station code="ANMO">
      <Channel code="BHZ" locationCode="00" startDate="2000-01-01T00:00:00">
        <Latitude>34.95</Latitude><Longitude>-106.46</Longitude>
      </Channel>
    </Station>
  </Network>
</FDSNStationXML>
"""

OVERLAPPING_EPOCHS = b"""\
<?xml version="1.0"?>
<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1">
  <Network code="IU">
    <Station code="ANMO">
      <Latitude>34.9</Latitude><Longitude>-106.5</Longitude>
      <Channel code="BHZ" locationCode="00" startDate="2000-01-01T00:00:00.0000"
                endDate="2020-01-01T00:00:00.0000">
        <Response>
          <InstrumentSensitivity>
            <Value>1.0E9</Value>
            <InputUnits><Name>m/s</Name></InputUnits>
          </InstrumentSensitivity>
          <Stage number="1">
            <PolesZeros>
              <PzTransferFunctionType>LAPLACE (RADIANS/SECOND)</PzTransferFunctionType>
              <NormalizationFactor>1.0</NormalizationFactor>
              <Zero number="0"><Real>0.0</Real><Imaginary>0.0</Imaginary></Zero>
              <Pole number="0"><Real>-1.0</Real><Imaginary>0.0</Imaginary></Pole>
            </PolesZeros>
            <Decimation><InputSampleRate>40.0</InputSampleRate><Factor>1</Factor></Decimation>
            <StageGain><Value>1.0</Value><Frequency>1.0</Frequency></StageGain>
          </Stage>
        </Response>
      </Channel>
      <Channel code="BHZ" locationCode="00" startDate="2005-01-01T00:00:00.0000"
                endDate="2025-01-01T00:00:00.0000">
        <Response>
          <InstrumentSensitivity>
            <Value>2.0E9</Value>
            <InputUnits><Name>m/s</Name></InputUnits>
          </InstrumentSensitivity>
          <Stage number="1">
            <PolesZeros>
              <PzTransferFunctionType>LAPLACE (RADIANS/SECOND)</PzTransferFunctionType>
              <NormalizationFactor>1.0</NormalizationFactor>
              <Zero number="0"><Real>0.0</Real><Imaginary>0.0</Imaginary></Zero>
              <Pole number="0"><Real>-2.0</Real><Imaginary>0.0</Imaginary></Pole>
            </PolesZeros>
            <Decimation><InputSampleRate>40.0</InputSampleRate><Factor>1</Factor></Decimation>
            <StageGain><Value>1.0</Value><Frequency>1.0</Frequency></StageGain>
          </Stage>
        </Response>
      </Channel>
    </Station>
  </Network>
</FDSNStationXML>
"""

MULTIPLE_LOCATIONS_AND_CHANNELS = b"""\
<?xml version="1.0"?>
<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1">
  <Network code="IU">
    <Station code="ANMO">
      <Latitude>34.9</Latitude><Longitude>-106.5</Longitude>
      <Channel code="BHZ" locationCode="00" startDate="2000-01-01T00:00:00.0000">
        <Response>
          <InstrumentSensitivity>
            <Value>1.0E9</Value>
            <InputUnits><Name>m/s</Name></InputUnits>
          </InstrumentSensitivity>
          <Stage number="1">
            <PolesZeros>
              <PzTransferFunctionType>LAPLACE (RADIANS/SECOND)</PzTransferFunctionType>
              <NormalizationFactor>1.0</NormalizationFactor>
              <Zero number="0"><Real>0.0</Real><Imaginary>0.0</Imaginary></Zero>
              <Pole number="0"><Real>-1.0</Real><Imaginary>0.0</Imaginary></Pole>
            </PolesZeros>
            <Decimation><InputSampleRate>40.0</InputSampleRate><Factor>1</Factor></Decimation>
            <StageGain><Value>1.0</Value><Frequency>1.0</Frequency></StageGain>
          </Stage>
        </Response>
      </Channel>
      <Channel code="BHN" locationCode="00" startDate="2000-01-01T00:00:00.0000">
        <Response>
          <InstrumentSensitivity>
            <Value>2.0E9</Value>
            <InputUnits><Name>m/s</Name></InputUnits>
          </InstrumentSensitivity>
          <Stage number="1">
            <PolesZeros>
              <PzTransferFunctionType>LAPLACE (RADIANS/SECOND)</PzTransferFunctionType>
              <NormalizationFactor>1.0</NormalizationFactor>
              <Zero number="0"><Real>0.0</Real><Imaginary>0.0</Imaginary></Zero>
              <Pole number="0"><Real>-2.0</Real><Imaginary>0.0</Imaginary></Pole>
            </PolesZeros>
            <Decimation><InputSampleRate>40.0</InputSampleRate><Factor>1</Factor></Decimation>
            <StageGain><Value>1.0</Value><Frequency>1.0</Frequency></StageGain>
          </Stage>
        </Response>
      </Channel>
      <Channel code="BHZ" locationCode="10" startDate="2000-01-01T00:00:00.0000">
        <Response>
          <InstrumentSensitivity>
            <Value>3.0E9</Value>
            <InputUnits><Name>m/s</Name></InputUnits>
          </InstrumentSensitivity>
          <Stage number="1">
            <PolesZeros>
              <PzTransferFunctionType>LAPLACE (RADIANS/SECOND)</PzTransferFunctionType>
              <NormalizationFactor>1.0</NormalizationFactor>
              <Zero number="0"><Real>0.0</Real><Imaginary>0.0</Imaginary></Zero>
              <Pole number="0"><Real>-3.0</Real><Imaginary>0.0</Imaginary></Pole>
            </PolesZeros>
            <Decimation><InputSampleRate>40.0</InputSampleRate><Factor>1</Factor></Decimation>
            <StageGain><Value>1.0</Value><Frequency>1.0</Frequency></StageGain>
          </Stage>
        </Response>
      </Channel>
    </Station>
  </Network>
</FDSNStationXML>
"""


def _station_block(station: str, sensitivity: str, pole: str) -> str:
    return f"""\
    <Station code="{station}">
      <Latitude>0.0</Latitude><Longitude>0.0</Longitude>
      <Channel code="BHZ" locationCode="00" startDate="2000-01-01T00:00:00.0000">
        <Response>
          <InstrumentSensitivity>
            <Value>{sensitivity}</Value>
            <InputUnits><Name>m/s</Name></InputUnits>
          </InstrumentSensitivity>
          <Stage number="1">
            <PolesZeros>
              <PzTransferFunctionType>LAPLACE (RADIANS/SECOND)</PzTransferFunctionType>
              <NormalizationFactor>1.0</NormalizationFactor>
              <Zero number="0"><Real>0.0</Real><Imaginary>0.0</Imaginary></Zero>
              <Pole number="0"><Real>{pole}</Real><Imaginary>0.0</Imaginary></Pole>
            </PolesZeros>
            <Decimation><InputSampleRate>40.0</InputSampleRate><Factor>1</Factor></Decimation>
            <StageGain><Value>1.0</Value><Frequency>1.0</Frequency></StageGain>
          </Stage>
        </Response>
      </Channel>
    </Station>
"""


def _document(*networks: str) -> bytes:
    body = "".join(networks)
    return (
        '<?xml version="1.0"?>\n'
        '<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1">\n'
        f"{body}"
        "</FDSNStationXML>\n"
    ).encode()


def _network_block(network: str, *station_blocks: str) -> str:
    return (
        f'  <Network code="{network}">\n' + "".join(station_blocks) + "  </Network>\n"
    )


# Two networks sharing the same station/location/channel codes -- only
# `network` disambiguates.
MULTIPLE_NETWORKS = _document(
    _network_block("IU", _station_block("ANMO", "1.0E9", "-1.0")),
    _network_block("II", _station_block("ANMO", "2.0E9", "-2.0")),
)

# One network, two stations sharing the same location/channel codes -- only
# `station` disambiguates.
MULTIPLE_STATIONS = _document(
    _network_block(
        "IU",
        _station_block("ANMO", "1.0E9", "-1.0"),
        _station_block("COLA", "2.0E9", "-2.0"),
    )
)

# A channel-level document: the channel has no <Response>.
NO_RESPONSE = _document(
    _network_block(
        "IU",
        '    <Station code="ANMO">\n'
        "      <Latitude>34.9</Latitude><Longitude>-106.5</Longitude>\n"
        '      <Channel code="BHZ" locationCode="00" '
        'startDate="2000-01-01T00:00:00.0000"/>\n'
        "    </Station>\n",
    )
)

STATION_LEVEL = _document(
    _network_block(
        "IU",
        '    <Station code="ANMO" startDate="2000-01-01T00:00:00.0000">\n'
        "      <Latitude>34.9</Latitude><Longitude>-106.5</Longitude>\n"
        "    </Station>\n",
    )
)

EAST_COMPONENT = _document(
    _network_block(
        "IU",
        '    <Station code="ANMO">\n'
        "      <Latitude>34.9</Latitude><Longitude>-106.5</Longitude>\n"
        '      <Channel code="BH1" locationCode="00" '
        'startDate="2000-01-01T00:00:00.0000">\n'
        "        <Azimuth>-90</Azimuth><Dip>0</Dip>\n"
        "      </Channel>\n"
        "    </Station>\n",
    )
)


class TestFromBytes:
    def test_single_epoch_fixture(self) -> None:
        epoch = StationXML.from_bytes(
            SINGLE_EPOCH_FIXTURE.read_bytes(), time=pd.Timestamp("2016-01-01T00:00:00Z")
        )

        assert epoch.channel == ChannelIdentity.from_codes("IU", "ANMO", "00", "BHZ")
        assert epoch.sensor.latitude == pytest.approx(34.94591)
        assert epoch.azimuth == 0
        assert epoch.dip == -90

        response = epoch.response
        assert response.input_units == "m/s"
        assert len(response.stages) == 2

    def test_missing_response_raises(self) -> None:
        epoch = StationXML.from_bytes(NO_RESPONSE)
        assert not epoch.has_response
        with pytest.raises(MissingValueError, match="no <Response>"):
            epoch.response

    def test_missing_orientation_raises(self) -> None:
        epoch = StationXML.from_bytes(NO_RESPONSE)
        with pytest.raises(MissingValueError, match="no <Azimuth>"):
            epoch.azimuth
        with pytest.raises(MissingValueError, match="no <Dip>"):
            epoch.dip

    def test_sensor_and_station_locations(self) -> None:
        epoch = StationXML.from_bytes(SENSOR_BELOW_STATION)
        sensor: Sensor = epoch.sensor
        assert sensor.station.latitude == 34.9
        assert sensor.station.elevation == 1800.0
        assert sensor.latitude == 34.95
        assert sensor.elevation == 1700.0
        assert sensor.depth == 100.0
        assert sensor.identity.station == sensor.station.identity

    @pytest.mark.parametrize("location_code", ["  ", "--", ""])
    def test_codes_are_normalised(self, location_code: str) -> None:
        xml = SENSOR_BELOW_STATION.replace(
            b'locationCode="00"', f'locationCode="{location_code}"'.encode()
        ).replace(b'code="BHZ"', b'code=" BHZ"')
        epoch = StationXML.from_bytes(xml)
        assert epoch.channel == ChannelIdentity.from_codes("IU", "ANMO", "", "BHZ")

    def test_station_without_location_takes_the_channels(self) -> None:
        epoch = StationXML.from_bytes(NO_STATION_LOCATION)
        assert epoch.sensor.station.latitude == epoch.sensor.latitude == 34.95
        assert epoch.sensor.station.elevation is None
        assert epoch.sensor.depth is None

    def test_station_level_epoch_has_no_orientation(self) -> None:
        epoch = StationXML.from_bytes(STATION_LEVEL)
        with pytest.raises(MissingValueError, match="no channel code"):
            epoch.channel
        with pytest.raises(MissingValueError):
            epoch.azimuth
        with pytest.raises(MissingValueError):
            epoch.dip

    def test_parsed_azimuth_is_wrapped(self) -> None:
        epoch = StationXML.from_bytes(EAST_COMPONENT)
        assert epoch.azimuth == 270  # <Azimuth>-90</Azimuth>
        assert epoch.dip == 0

    @given(st.floats(allow_nan=False, allow_infinity=False))
    def test_azimuth_setter_wraps(self, value: float) -> None:
        epoch = StationXML.from_bytes(EAST_COMPONENT)
        epoch.azimuth = value
        assert epoch.azimuth == to_azimuth(value)

    @given(st.floats(min_value=-90, max_value=90))
    def test_dip_setter_keeps_valid_dip(self, value: float) -> None:
        epoch = StationXML.from_bytes(EAST_COMPONENT)
        epoch.dip = value
        assert epoch.dip == value

    @given(
        st.floats(min_value=90, exclude_min=True)
        | st.floats(max_value=-90, exclude_max=True)
    )
    def test_dip_setter_rejects_out_of_range(self, value: float) -> None:
        epoch = StationXML.from_bytes(EAST_COMPONENT)
        with pytest.raises(ValueError):
            epoch.dip = value

    def test_reference_sensitivity_excludes_a0(self) -> None:
        """reference_sensitivity must be the plain InstrumentSensitivity
        value, distinct from overall_sensitivity (which has the analog
        stage's A0 normalisation factor folded in) — otherwise
        remove_response's sensitivity-only path mis-scales by A0."""
        response = StationXML.from_bytes(
            SINGLE_EPOCH_FIXTURE.read_bytes(), time=pd.Timestamp("2016-01-01T00:00:00Z")
        ).response

        assert response.reference_sensitivity is not None
        assert response.reference_sensitivity != response.overall_sensitivity
        assert response.reference_sensitivity == pytest.approx(3.40413e9)

    def test_selects_currently_open_epoch(self) -> None:
        response = StationXML.from_bytes(BULK_FIXTURE.read_bytes()).response

        assert len(response.poles) == 13
        assert len(response.stages) == 2

    def test_selects_historical_epoch_by_time(self) -> None:
        response = StationXML.from_bytes(
            BULK_FIXTURE.read_bytes(), time=pd.Timestamp("1999-01-01T00:00:00Z")
        ).response

        assert len(response.stages) == 5

    def test_no_matching_epoch_raises(self) -> None:
        with pytest.raises(ValueError, match="found 0"):
            StationXML.from_bytes(
                BULK_FIXTURE.read_bytes(), time=pd.Timestamp("1990-01-01T00:00:00Z")
            )

    def test_overlapping_epochs_raise(self) -> None:
        with pytest.raises(ValueError, match="found 2"):
            StationXML.from_bytes(
                OVERLAPPING_EPOCHS, time=pd.Timestamp("2010-01-01T00:00:00Z")
            )

    def test_multiple_channels_raises_without_narrowing(self) -> None:
        # A station-level document (or one saved offline for later parsing)
        # commonly covers every sensor and channel on record, not just one --
        # without narrowing by code this is as ambiguous as overlapping epochs.
        with pytest.raises(ValueError, match="found 3"):
            StationXML.from_bytes(MULTIPLE_LOCATIONS_AND_CHANNELS)

    def test_channel_alone_narrows_but_may_still_be_ambiguous(self) -> None:
        with pytest.raises(ValueError, match="found 2"):
            StationXML.from_bytes(MULTIPLE_LOCATIONS_AND_CHANNELS, channel_code="BHZ")

    def test_location_and_channel_narrow_to_one_epoch(self) -> None:
        epoch = StationXML.from_bytes(
            MULTIPLE_LOCATIONS_AND_CHANNELS, location_code="10", channel_code="BHZ"
        )

        assert epoch.channel == ChannelIdentity.from_codes("IU", "ANMO", "10", "BHZ")
        assert epoch.response.reference_sensitivity == pytest.approx(3.0e9)

    def test_filters_are_normalised(self) -> None:
        epoch = StationXML.from_bytes(
            MULTIPLE_LOCATIONS_AND_CHANNELS,
            location_code=" 10 ",
            channel_code="BHZ ",
        )
        assert epoch.channel.sensor.location_code == "10"

    def test_multiple_networks_raise_without_network_narrowing(self) -> None:
        with pytest.raises(ValueError, match="found 2"):
            StationXML.from_bytes(MULTIPLE_NETWORKS)

    def test_network_narrows_to_one_epoch(self) -> None:
        epoch = StationXML.from_bytes(MULTIPLE_NETWORKS, network_code="II")

        assert epoch.sensor.station.identity == StationIdentity(
            network_code="II", station_code="ANMO"
        )
        assert epoch.response.reference_sensitivity == pytest.approx(2.0e9)

    def test_multiple_stations_raise_without_station_narrowing(self) -> None:
        with pytest.raises(ValueError, match="found 2"):
            StationXML.from_bytes(MULTIPLE_STATIONS)

    def test_station_narrows_to_one_epoch(self) -> None:
        epoch = StationXML.from_bytes(MULTIPLE_STATIONS, station_code="COLA")

        assert epoch.sensor.station.identity.station_code == "COLA"
        assert epoch.response.reference_sensitivity == pytest.approx(2.0e9)

    def test_error_message_lists_network_and_station_narrowing(self) -> None:
        with pytest.raises(ValueError, match="network code 'XX', station code 'YY'"):
            StationXML.from_bytes(
                MULTIPLE_NETWORKS, network_code="XX", station_code="YY"
            )


# One network, three stations; the middle one's response uses an unsupported
# PzTransferFunctionType so parsing that epoch fails.
_MIXED_QUALITY_DOC = _document(
    _network_block(
        "IU",
        _station_block("ANMO", "1.0E9", "-1.0"),
        _station_block("BAD", "9.0E9", "-9.0").replace(
            "LAPLACE (RADIANS/SECOND)", "LAPLACE (HERTZ)"
        ),
        _station_block("COLA", "2.0E9", "-2.0"),
    )
)

# The middle station parses fine but its zero instrument sensitivity is not a
# representable response, so class conversion -- not parsing -- rejects it.
_INVALID_RESPONSE_DOC = _document(
    _network_block(
        "IU",
        _station_block("ANMO", "1.0E9", "-1.0"),
        _station_block("BAD", "0.0", "-9.0"),
        _station_block("COLA", "2.0E9", "-2.0"),
    )
)


class TestAllFromBytes:
    def test_real_bulk_fixture(self) -> None:
        epochs = StationXML.all_from_bytes(BULK_FIXTURE.read_bytes())
        assert len(epochs) == 9
        for epoch in epochs:
            assert epoch.sensor.station.identity == StationIdentity(
                network_code="IU", station_code="ANMO"
            )
        for previous, current in zip(epochs, epochs[1:]):
            assert previous.end_date == current.start_date
        assert epochs[-1].end_date is None

    def test_real_multi_channel_orientation(
        self,
        three_component_events_assets: dict[str, dict[str, dict[str, dict[str, Path]]]],
    ) -> None:
        site = three_component_events_assets["special"]["multiplexed"]["AK.PAX.--"]
        epochs = StationXML.all_from_bytes(site["xml"].read_bytes())
        orientations = {
            epoch.channel.channel_code: (epoch.azimuth, epoch.dip) for epoch in epochs
        }
        assert orientations == {"BHZ": (0, -90), "BHN": (0, 0), "BHE": (90, 0)}

    def test_single_epoch_still_returns_a_list(self) -> None:
        epochs = StationXML.all_from_bytes(SINGLE_EPOCH_FIXTURE.read_bytes())
        assert len(epochs) == 1

    def test_strict_true_fails_on_one_unrepresentable_epoch(self) -> None:
        with pytest.raises(ValueError, match="PzTransferFunctionType"):
            StationXML.all_from_bytes(_MIXED_QUALITY_DOC)

    def test_strict_false_skips_the_unrepresentable_epoch(self) -> None:
        with pytest.warns(UserWarning, match=r"Skipped 1 unrepresentable.*IU\.BAD"):
            epochs = StationXML.all_from_bytes(_MIXED_QUALITY_DOC, strict=False)
        assert [epoch.sensor.station.identity.station_code for epoch in epochs] == [
            "ANMO",
            "COLA",
        ]

    def test_strict_false_lets_from_bytes_narrow_past_a_bad_epoch(self) -> None:
        with pytest.warns(UserWarning, match="Skipped 1 unrepresentable"):
            epoch = StationXML.from_bytes(
                _MIXED_QUALITY_DOC, station_code="COLA", strict=False
            )
        assert epoch.sensor.station.identity.station_code == "COLA"

    def test_strict_true_fails_on_a_class_unrepresentable_epoch(self) -> None:
        with pytest.raises((ValueError, TypeError)):
            StationXML.all_from_bytes(_INVALID_RESPONSE_DOC)

    def test_strict_false_skips_a_class_unrepresentable_epoch(self) -> None:
        with pytest.warns(UserWarning, match="Skipped 1 unrepresentable"):
            epochs = StationXML.all_from_bytes(_INVALID_RESPONSE_DOC, strict=False)
        assert [epoch.sensor.station.identity.station_code for epoch in epochs] == [
            "ANMO",
            "COLA",
        ]


class TestFetch:
    @pytest.fixture()
    def channel(self) -> ChannelIdentity:
        return ChannelIdentity.from_codes("IU", "ANMO", "00", "LHZ")

    def test_single_epoch_fixture(
        self, monkeypatch: pytest.MonkeyPatch, channel: ChannelIdentity
    ) -> None:
        calls: list[tuple[str, dict[str, object]]] = []

        def fake_http_get(
            url: str, fields: dict[str, object], **kwargs: object
        ) -> bytes:
            calls.append((url, fields))
            return SINGLE_EPOCH_FIXTURE.read_bytes()

        monkeypatch.setattr("pysmo.tools.web.http_get", fake_http_get)

        epoch = StationXML.fetch(
            channel=channel, time=pd.Timestamp("2016-01-01T00:00:00Z")
        )

        response = epoch.response
        assert response.input_units == "m/s"
        assert len(response.stages) == 2

        _, fields = calls[0]
        assert fields["net"] == "IU"
        assert fields["sta"] == "ANMO"
        assert fields["loc"] == "00"
        assert fields["cha"] == "LHZ"
        assert fields["level"] == "response"

    def test_selects_currently_open_epoch(
        self, monkeypatch: pytest.MonkeyPatch, channel: ChannelIdentity
    ) -> None:
        monkeypatch.setattr(
            "pysmo.tools.web.http_get",
            lambda *args, **kwargs: BULK_FIXTURE.read_bytes(),
        )

        response = StationXML.fetch(channel=channel).response

        assert len(response.poles) == 13
        assert len(response.stages) == 2

    def test_selects_historical_epoch_by_time(
        self, monkeypatch: pytest.MonkeyPatch, channel: ChannelIdentity
    ) -> None:
        monkeypatch.setattr(
            "pysmo.tools.web.http_get",
            lambda *args, **kwargs: BULK_FIXTURE.read_bytes(),
        )

        response = StationXML.fetch(
            channel=channel, time=pd.Timestamp("1999-01-01T00:00:00Z")
        ).response

        assert len(response.stages) == 5

    def test_no_matching_epoch_raises(
        self, monkeypatch: pytest.MonkeyPatch, channel: ChannelIdentity
    ) -> None:
        monkeypatch.setattr(
            "pysmo.tools.web.http_get",
            lambda *args, **kwargs: BULK_FIXTURE.read_bytes(),
        )

        with pytest.raises(ValueError, match="found 0"):
            StationXML.fetch(channel=channel, time=pd.Timestamp("1990-01-01T00:00:00Z"))

    def test_overlapping_epochs_raise(
        self, monkeypatch: pytest.MonkeyPatch, channel: ChannelIdentity
    ) -> None:
        monkeypatch.setattr(
            "pysmo.tools.web.http_get",
            lambda *args, **kwargs: OVERLAPPING_EPOCHS,
        )

        with pytest.raises(ValueError, match="found 2"):
            StationXML.fetch(channel=channel, time=pd.Timestamp("2010-01-01T00:00:00Z"))


_MULTI = b"""\
<?xml version="1.0"?>
<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1">
  <Network code="IU">
    <Station code="ANMO" startDate="1989-01-01T00:00:00">
      <Latitude>34.9</Latitude><Longitude>-106.4</Longitude><Elevation>1800</Elevation>
      <Channel code="BHZ" locationCode="00" startDate="2000-01-01T00:00:00"
               endDate="2010-01-01T00:00:00">
        <Latitude>34.9</Latitude><Longitude>-106.4</Longitude><Elevation>1700</Elevation>
      </Channel>
      <Channel code="BHZ" locationCode="00" startDate="2010-01-01T00:00:00">
        <Latitude>34.9</Latitude><Longitude>-106.4</Longitude><Elevation>1650</Elevation>
      </Channel>
      <Channel code="BH1" locationCode="00" startDate="2000-01-01T00:00:00">
        <Latitude>34.9</Latitude><Longitude>-106.4</Longitude><Elevation>1700</Elevation>
      </Channel>
    </Station>
  </Network>
  <Network code="II">
    <Station code="BFO" startDate="1996-01-01T00:00:00">
      <Latitude>48.3</Latitude><Longitude>8.3</Longitude><Elevation>590</Elevation>
      <Channel code="BHZ" locationCode="00" startDate="1996-01-01T00:00:00"/>
    </Station>
  </Network>
</FDSNStationXML>
"""

_OVERLAPPING_STATION_EPOCHS = b"""\
<?xml version="1.0"?>
<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1">
  <Network code="IU">
    <Station code="ANMO" startDate="1989-01-01T00:00:00">
      <Latitude>34.9</Latitude><Longitude>-106.4</Longitude>
      <Channel code="BHZ" locationCode="00" startDate="2000-01-01T00:00:00"
               endDate="2015-01-01T00:00:00">
        <Latitude>34.9</Latitude><Longitude>-106.4</Longitude>
      </Channel>
      <Channel code="BHZ" locationCode="00" startDate="2005-01-01T00:00:00"
               endDate="2020-01-01T00:00:00">
        <Latitude>34.9</Latitude><Longitude>-106.4</Longitude>
      </Channel>
    </Station>
  </Network>
</FDSNStationXML>
"""

_T2010 = pd.Timestamp("2010-06-01T00:00:00Z")


def _epoch(
    network_code: str,
    station_code: str,
    channel_code: str,
    start: str,
    end: str | None,
) -> StationXML:
    station = MiniStation(
        identity=StationIdentity(network_code=network_code, station_code=station_code),
        latitude=0.0,
        longitude=0.0,
    )
    sensor = MiniSensor(
        identity=SensorIdentity(station=station.identity, location_code="00"),
        station=station,
        latitude=0.0,
        longitude=0.0,
    )
    return StationXML(
        channel_code=channel_code, sensor=sensor, start_date=start, end_date=end
    )


class TestResolveEpochs:
    def test_collapses_each_channel_to_covering_epoch(self) -> None:
        epochs = [
            _epoch("IU", "ANMO", "BHZ", "2000-01-01", "2010-01-01"),
            _epoch("IU", "ANMO", "BHZ", "2010-01-01", None),
            _epoch("IU", "COLA", "BHZ", "2005-01-01", None),
        ]
        resolved = resolve_epochs(epochs, _T2010)
        assert {(str(e.channel), e.start_date.year) for e in resolved} == {
            ("IU.ANMO.00.BHZ", 2010),
            ("IU.COLA.00.BHZ", 2005),
        }

    def test_groups_station_level_epochs_too(self) -> None:
        epochs = [_epoch("IU", "ANMO", "", "2000-01-01", None)]
        assert resolve_epochs(epochs, _T2010) == epochs

    def test_drops_channel_with_no_covering_epoch(self) -> None:
        epochs = [_epoch("IU", "ANMO", "BHZ", "2015-01-01", None)]
        assert resolve_epochs(epochs, _T2010) == []

    def test_raises_on_overlapping_epochs(self) -> None:
        epochs = [
            _epoch("IU", "ANMO", "BHZ", "2000-01-01", "2015-01-01"),
            _epoch("IU", "ANMO", "BHZ", "2005-01-01", "2020-01-01"),
        ]
        with pytest.raises(ValueError, match="2 epochs covering"):
            resolve_epochs(epochs, _T2010)


class TestNarrowingWorkflow:
    """The `stations_from_stationxml` convenience was dropped — narrowing is
    now explicit: parse to a flat list, filter by comprehension, resolve."""

    def test_channel_filter_then_resolve_selects_historical_epoch(self) -> None:
        epochs = StationXML.all_from_bytes(_MULTI)
        bhz = [e for e in epochs if e.channel.channel_code == "BHZ"]
        resolved = resolve_epochs(bhz, _T2010)
        anmo = next(
            e for e in resolved if e.channel.sensor.station.station_code == "ANMO"
        )
        assert anmo.start_date == pd.Timestamp("2010-01-01T00:00:00Z")

    def test_network_filter(self) -> None:
        epochs = StationXML.all_from_bytes(_MULTI)
        bhz = [e.channel for e in epochs if e.channel.channel_code == "BHZ"]
        assert {c.sensor.station.network_code for c in bhz} == {"IU", "II"}
        ii = [c for c in bhz if c.sensor.station.network_code == "II"]
        assert ii[0].sensor.station.station_code == "BFO"

    def test_channel_with_no_covering_epoch_dropped(self) -> None:
        epochs = StationXML.all_from_bytes(_MULTI)
        bhz = [e for e in epochs if e.channel.channel_code == "BHZ"]
        assert resolve_epochs(bhz, pd.Timestamp("1990-01-01T00:00:00Z")) == []

    def test_overlapping_document_epochs_raise(self) -> None:
        epochs = StationXML.all_from_bytes(_OVERLAPPING_STATION_EPOCHS)
        with pytest.raises(ValueError, match="epochs covering"):
            resolve_epochs(epochs, _T2010)
