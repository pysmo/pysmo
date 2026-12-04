"""Tests for pysmo.classes.SacPZ."""

from pathlib import Path

import pandas as pd
import pytest

from pysmo.classes import SacPZ
from pysmo.exceptions import MissingValueError
from pysmo.lib.identities import ChannelIdentity, StationIdentity
from tests._identities import channel_identity

SINGLE_FIXTURE = (
    Path(__file__).parent.parent / "lib" / "io" / "assets" / "sacpz_anmo_single.txt"
)
BULK_FIXTURE = (
    Path(__file__).parent.parent / "lib" / "io" / "assets" / "sacpz_anmo_bulk.txt"
)

MINIMAL_RECORD = """\
* NETWORK   (KNETWK): IU
* STATION    (KSTNM): ANMO
* LOCATION   (KHOLE): 00
* CHANNEL   (KCMPNM): BHZ
* START             : 2018-07-09T20:45:00
* END               :
* INPUT UNIT        : M
ZEROS\t2
\t+0.000000e+00\t+0.000000e+00
\t+0.000000e+00\t+0.000000e+00
POLES\t1
\t-1.000000e-02\t+0.000000e+00
CONSTANT\t1.0e+09
"""


class TestFromText:
    def test_real_single_record_fixture(self) -> None:
        response = SacPZ.from_text(SINGLE_FIXTURE.read_text())
        assert response.channel == channel_identity("IU", "ANMO", "00", "BHZ")
        assert response.start_date == pd.Timestamp("2014-12-17T18:40:00Z")
        assert response.end_date == pd.Timestamp("2018-07-09T20:45:00Z")
        assert response.input_units == "M"
        assert response.overall_sensitivity == pytest.approx(2.937747e14)
        assert response.reference_sensitivity == pytest.approx(3.404130e9)

    def test_minimal_record(self) -> None:
        response = SacPZ.from_text(MINIMAL_RECORD)
        assert response.end_date is None
        assert len(response.poles) == 1
        assert len(response.zeros) == 2
        assert response.reference_sensitivity is None

    def test_zero_records_raises(self) -> None:
        with pytest.raises(ValueError, match="found 0"):
            SacPZ.from_text("")

    def test_multiple_records_raises(self) -> None:
        text = MINIMAL_RECORD + "\n\n" + MINIMAL_RECORD
        with pytest.raises(ValueError, match="found 2"):
            SacPZ.from_text(text)

    def test_strict_false_narrows_past_a_malformed_record(self) -> None:
        bad = MINIMAL_RECORD.replace(
            "\t-1.000000e-02\t+0.000000e+00", "\tnope\t+0.000000e+00"
        )
        with pytest.warns(UserWarning, match="Skipped 1 malformed"):
            response = SacPZ.from_text(bad + "\n\n" + MINIMAL_RECORD, strict=False)
        assert response.channel.sensor.station.code == "ANMO"

    def test_missing_code_raises_on_access(self) -> None:
        response = SacPZ.from_text(MINIMAL_RECORD.replace("ANMO", ""))
        with pytest.raises(MissingValueError, match="no station code"):
            response.channel


_BAD_RECORD = MINIMAL_RECORD.replace(
    "\t-1.000000e-02\t+0.000000e+00", "\tnope\t+0.000000e+00"
)
# Parses cleanly, but a zero CONSTANT is not a representable SacPZ.
_UNREPRESENTABLE_RECORD = MINIMAL_RECORD.replace("CONSTANT\t1.0e+09", "CONSTANT\t0")


class TestAllFromText:
    def test_real_bulk_fixture(self) -> None:
        responses = SacPZ.all_from_text(BULK_FIXTURE.read_text())
        assert len(responses) == 9
        for response in responses:
            assert response.channel.sensor.station == StationIdentity(
                network_code="IU", code="ANMO"
            )
        for previous, current in zip(responses, responses[1:]):
            assert previous.end_date == current.start_date
        assert responses[-1].end_date is None

    def test_single_record_still_returns_a_list(self) -> None:
        responses = SacPZ.all_from_text(MINIMAL_RECORD)
        assert len(responses) == 1

    def test_strict_true_fails_on_one_malformed_record(self) -> None:
        with pytest.raises(ValueError):
            SacPZ.all_from_text(MINIMAL_RECORD + "\n\n" + _BAD_RECORD)

    def test_strict_false_skips_the_malformed_record(self) -> None:
        text = MINIMAL_RECORD + "\n\n" + _BAD_RECORD + "\n\n" + MINIMAL_RECORD
        with pytest.warns(UserWarning, match="Skipped 1 malformed"):
            responses = SacPZ.all_from_text(text, strict=False)
        assert len(responses) == 2

    def test_strict_true_fails_on_an_unrepresentable_record(self) -> None:
        with pytest.raises(ValueError):
            SacPZ.all_from_text(MINIMAL_RECORD + "\n\n" + _UNREPRESENTABLE_RECORD)

    def test_strict_false_skips_an_unrepresentable_record(self) -> None:
        text = MINIMAL_RECORD + "\n\n" + _UNREPRESENTABLE_RECORD
        with pytest.warns(UserWarning, match="Skipped 1 unrepresentable"):
            responses = SacPZ.all_from_text(text, strict=False)
        assert len(responses) == 1


class TestFetch:
    @pytest.fixture()
    def channel(self) -> ChannelIdentity:
        return channel_identity("IU", "ANMO", "00", "BHZ")

    def test_fetches_and_parses(
        self, monkeypatch: pytest.MonkeyPatch, channel: ChannelIdentity
    ) -> None:
        calls: list[tuple[str, dict[str, object]]] = []

        def fake_http_get(
            url: str, fields: dict[str, object], **kwargs: object
        ) -> bytes:
            calls.append((url, fields))
            return SINGLE_FIXTURE.read_bytes()

        monkeypatch.setattr("pysmo.tools.web.http_get", fake_http_get)

        response = SacPZ.fetch(channel=channel)

        assert response.channel == channel

        _, fields = calls[0]
        assert fields["net"] == "IU"
        assert fields["sta"] == "ANMO"
        assert fields["loc"] == "00"
        assert fields["cha"] == "BHZ"
        assert "time" not in fields

    def test_time_param_passed_through_when_given(
        self, monkeypatch: pytest.MonkeyPatch, channel: ChannelIdentity
    ) -> None:
        calls: list[tuple[str, dict[str, object]]] = []

        def fake_http_get(
            url: str, fields: dict[str, object], **kwargs: object
        ) -> bytes:
            calls.append((url, fields))
            return SINGLE_FIXTURE.read_bytes()

        monkeypatch.setattr("pysmo.tools.web.http_get", fake_http_get)

        SacPZ.fetch(channel=channel, time=pd.Timestamp("2016-01-01T00:00:00Z"))

        _, fields = calls[0]
        assert fields["time"] == "2016-01-01T00:00:00+00:00"
