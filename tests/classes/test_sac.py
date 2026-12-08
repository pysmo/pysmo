from datetime import UTC
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import attrs
import numpy as np
import numpy.testing as npt
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from pysmo import Sensor, Station
from pysmo.classes import SAC
from pysmo.exceptions import MissingValueError
from pysmo.lib.converters import to_azimuth
from pysmo.lib.defaults import SeismogramDefaults
from pysmo.lib.identities import (
    ChannelIdentity,
    SensorIdentity,
    StationIdentity,
)
from pysmo.lib.io import SacIO
from pysmo.lib.io._sacio import SAC_OPTIONAL_TIME_HEADERS

# Real SAC-generated fixtures (see tests/lib/io/conftest.py's sacfile_irlim
# and sacfile_uneven) - not reachable as pytest fixtures here since they're
# scoped to tests/lib/io/, so referenced directly by path.
IRLIM_FIXTURE = (
    Path(__file__).parent.parent / "lib" / "io" / "assets" / "funcgen_irlim_v7.sac"
)
UNEVEN_FIXTURE = (
    Path(__file__).parent.parent / "lib" / "io" / "assets" / "funcgen_uneven_v6.sac"
)


def _zip_of(entries: dict[str, bytes]) -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


class TestSAC:
    def test_create_instance(self) -> None:
        sac = SAC()
        assert isinstance(sac, SAC)

        # coordinates for event and station are None.
        with pytest.raises(MissingValueError):
            sac.station.latitude
        with pytest.raises(MissingValueError):
            sac.event.latitude

    def test_defaults(self) -> None:
        sac = SAC()

        with pytest.warns(RuntimeWarning) as record:
            assert sac.seismogram.begin_time == SeismogramDefaults.begin_time
        assert (
            str(record[0].message)
            == "SAC object has no reference time (kzdate/kztime), assuming 1970-01-01T00:00:00+00:00"
        )
        assert sac.seismogram.delta == SeismogramDefaults.delta
        npt.assert_allclose(sac.seismogram.data, np.array([]))

        with pytest.raises(MissingValueError):
            sac.event.latitude
        with pytest.raises(MissingValueError):
            sac.event.longitude
        with pytest.raises(MissingValueError):
            sac.event.time

    def test_create_instance_from_file(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        assert isinstance(sac, SAC)

    def test_native_is_frozen(self, sacfile: Path) -> None:
        """Reassigning `native` would orphan the nested helpers (they bind
        to the `SacIO` instance at construction time), so it must be
        blocked. Reloading data must go through `read`/`read_bytes`,
        which mutate the same `SacIO` instance in place instead."""

        sac = SAC.from_file(sacfile)
        original_native = sac.native
        with pytest.raises(AttributeError):
            sac.native = SacIO()  # type: ignore[misc]
        assert sac.native is original_native

        sac.read(sacfile)
        assert sac.native is original_native
        assert sac.station._parent is sac.native
        assert sac.event._parent is sac.native
        assert sac.seismogram._parent is sac.native
        assert sac.timestamps._parent is sac.native

    def test_from_file_rejects_incompatible_native(self) -> None:
        """SacIO can read spectral/unevenly-spaced files, but SAC must not
        silently expose them through `seismogram` as if they were a normal,
        evenly-spaced `Seismogram`."""
        with pytest.raises(NotImplementedError, match="IFTYPE=ITIME"):
            SAC.from_file(IRLIM_FIXTURE)
        with pytest.raises(NotImplementedError, match="LEVEN=True"):
            SAC.from_file(UNEVEN_FIXTURE)

    def test_from_bytes_rejects_incompatible_native(self) -> None:
        with pytest.raises(NotImplementedError, match="IFTYPE=ITIME"):
            SAC.from_bytes(IRLIM_FIXTURE.read_bytes())

    def test_read_rejects_incompatible_native(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        npts_before = len(sac.seismogram.data)
        with pytest.raises(NotImplementedError, match="IFTYPE=ITIME"):
            sac.read(IRLIM_FIXTURE)
        # a rejected read must not have disturbed the existing instance
        assert len(sac.seismogram.data) == npts_before

    def test_read_bytes_rejects_incompatible_native(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        npts_before = len(sac.seismogram.data)
        with pytest.raises(NotImplementedError, match="IFTYPE=ITIME"):
            sac.read_bytes(IRLIM_FIXTURE.read_bytes())
        assert len(sac.seismogram.data) == npts_before

    def test_sac_seismogram(self, sacfile: Path) -> None:
        sacseis = SAC.from_file(sacfile).seismogram
        sacio = SacIO.from_file(sacfile)
        assert isinstance(sacseis.data, np.ndarray)
        assert sacseis.data.all() == sacio.data.all()
        assert list(sacseis.data[:5]) == [
            -47437.0,
            -47268.0,
            -47103.0,
            -46941.0,
            -46789.0,
        ]
        assert (
            sacseis.delta.total_seconds()
            == pytest.approx(sacio.delta, 0.001)
            == pytest.approx(0.05, 0.001)
        )
        assert sacseis.begin_time.timestamp() == pytest.approx(
            pd.Timestamp(2010, 2, 27, 6, 44, 6, 69538, tzinfo=UTC).timestamp()
        )
        assert sacseis.begin_time.year == sacio.nzyear
        if sacio.nzjday:
            assert sacseis.begin_time.timetuple().tm_yday == sacio.nzjday + int(
                sacio.b / 3600
            )
        if sacio.nzmin:
            assert sacseis.begin_time.minute == (sacio.nzmin + int(sacio.b / 60)) % 60
        if sacio.nzsec:
            assert sacseis.begin_time.second == (sacio.nzsec + int(sacio.b)) % 60
        if sacio.nzmsec:
            # abs=1000: the formula truncates b's sub-millisecond part via
            # int(...*1000), so it can be off from the true microsecond
            # value by up to a full millisecond.
            assert sacseis.begin_time.microsecond == pytest.approx(
                1000 * (sacio.nzmsec + int(sacio.b * 1000)) % 1000000, abs=1000
            )
        assert sacseis.end_time.timestamp() == pytest.approx(
            pd.Timestamp(2010, 2, 27, 7, 31, 59, 269538, tzinfo=UTC).timestamp()
        )
        assert (sacseis.end_time - sacseis.begin_time).total_seconds() == pytest.approx(
            sacio.delta * (sacio.npts - 1)
        )

        # Change some values
        random_data = np.random.randn(100)
        new_time1 = pd.Timestamp.fromisoformat("2011-11-04T00:05:23.123").replace(
            tzinfo=UTC
        )
        sacseis.data = random_data
        # changing data should also change end time
        assert sacseis.data.all() == random_data.all()
        assert sacseis.end_time - sacseis.begin_time == sacseis.delta * (
            len(sacseis.data) - 1
        )
        # changing delta also changes end time
        new_delta = sacseis.delta * 2
        sacseis.delta = new_delta
        assert sacseis.delta.total_seconds() == pytest.approx(new_delta.total_seconds())
        assert sacseis.end_time - sacseis.begin_time == sacseis.delta * (
            len(sacseis.data) - 1
        )
        # changing the begin time changes end time
        sacseis.begin_time = new_time1
        assert sacseis.begin_time == new_time1
        assert sacseis.end_time - sacseis.begin_time == sacseis.delta * (
            len(sacseis.data) - 1
        )

    def test_sac_as_station(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        sacstation = sac.station
        sacio = SacIO.from_file(sacfile)
        assert sacstation.identity == StationIdentity(
            network_code=sacio.knetwk, station_code=sacio.kstnm
        )
        assert sacstation.latitude == sacio.stla == pytest.approx(34.945980072021484)
        assert sacstation.longitude == sacio.stlo == pytest.approx(-106.4571304321289)
        assert sacstation.elevation == sacio.stel == pytest.approx(1671.0)

        # try changing values
        new_identity = StationIdentity(network_code="network", station_code="new_name")
        new_latitude = 23.3
        bad_latitude = 9199
        new_longitude = -123
        bad_longitude = 500
        new_elevation = 123
        sacstation.identity = new_identity
        sacstation.latitude = new_latitude
        sacstation.longitude = new_longitude
        sacstation.elevation = new_elevation
        assert sacstation.identity == new_identity
        assert (sac.native.knetwk, sac.native.kstnm) == ("network", "new_name")
        assert sacstation.latitude == new_latitude == sac.native.stla
        assert sacstation.longitude == new_longitude == sac.native.stlo
        assert sacstation.elevation == new_elevation == sac.native.stel
        with pytest.raises(ValueError):
            sacstation.latitude = bad_latitude
        with pytest.raises(ValueError):
            sacstation.longitude = bad_longitude
        # the antimeridian is a valid longitude (SacIO validates -180..180)
        sacstation.longitude = -180
        assert sacstation.longitude == -180

        # This is also true for getting None back from attributes.
        # They may be None in sacio, but not in sac.station
        sac.native.kstnm = None
        with pytest.raises(MissingValueError):
            sacstation.identity
        sac.native.stla = None
        with pytest.raises(MissingValueError):
            sacstation.latitude
        sac.native.stlo = None
        with pytest.raises(MissingValueError):
            sacstation.longitude
        sac.native.kstnm = "ANMO"
        sac.native.knetwk = None
        with pytest.raises(MissingValueError):
            sacstation.identity

    def test_sac_as_sensor_and_channel(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        sacio = SacIO.from_file(sacfile)
        sensor = sac.sensor

        assert sensor.station is sac.station
        assert sensor.identity.location_code == sacio.khole
        assert sensor.identity.station == sac.station.identity
        assert sac.channel.channel_code == sacio.kcmpnm
        assert sac.channel.sensor == sensor.identity
        assert str(sac.channel) == "IU.ANMO.00.BHZ"

        # SAC has one location: the sensor reads and writes the station headers.
        assert sensor.latitude == sac.station.latitude
        sensor.latitude = 23.3
        assert sac.station.latitude == 23.3 == sac.native.stla
        sensor.elevation = 100
        assert sac.station.elevation == 100 == sac.native.stel
        sensor.depth = 12.5
        assert sensor.depth == 12.5 == sac.native.stdp

        sensor.identity = attrs.evolve(sensor.identity, location_code="10")
        assert sac.native.khole == "10"
        sac.channel = attrs.evolve(sac.channel, channel_code="BHN")
        assert sac.native.kcmpnm == "BHN"

        # Setting the channel writes every code header.
        station = StationIdentity(network_code="II", station_code="PFO")
        sac.channel = ChannelIdentity(
            sensor=SensorIdentity(station=station), channel_code="HHZ"
        )
        assert (sac.native.knetwk, sac.native.kstnm) == ("II", "PFO")
        assert sac.channel == ChannelIdentity(
            sensor=SensorIdentity(station=station), channel_code="HHZ"
        )
        assert sac.native.khole is None

        # A missing location code is common and read as "".
        sac.native.khole = None
        assert sensor.identity.location_code == ""
        sac.native.kcmpnm = None
        with pytest.raises(MissingValueError):
            sac.channel

    def test_sac_views_typing(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        station: Station = sac.station
        sensor: Sensor = sac.sensor
        assert sensor.station is station

    def test_sac_as_event(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        sacevent = sac.event
        sacio = SacIO.from_file(sacfile)
        assert sacevent.latitude == sacio.evla == pytest.approx(-36.12200164794922)
        assert sacevent.longitude == sacio.evlo == pytest.approx(-72.89800262451172)
        if sacio.evdp is not None:
            assert sacevent.depth == sacio.evdp * 1000 == pytest.approx(22900)
        if sac.native.o is not None:
            assert sacevent.time == sac.seismogram.begin_time + pd.Timedelta(
                seconds=sac.native.o - sac.native.b
            )
        newtime = sacevent.time + pd.Timedelta(seconds=30)
        if sac.native.iztype == "o":
            with pytest.raises(RuntimeError):
                sacevent.time = newtime
        else:
            sacevent.time = newtime
            assert sacevent.time.timestamp() == pytest.approx(newtime.timestamp())
        sacevent.latitude, sacevent.longitude, sacevent.depth = 32, 100, 5000
        assert sacevent.latitude == 32 == sac.native.evla
        assert sacevent.longitude == 100 == sac.native.evlo
        if sac.native.evdp:
            assert sacevent.depth == 5000 == sac.native.evdp * 1000
        with pytest.raises(ValueError):
            sacevent.latitude = 100
        with pytest.raises(ValueError):
            sacevent.latitude = -100
        with pytest.raises(ValueError):
            sacevent.longitude = 500
        with pytest.raises(ValueError):
            sacevent.longitude = -500
        #
        #
        sac.native.evdp = None
        with pytest.raises(MissingValueError):
            sacevent.depth

    def test_sac_as_orientation(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        orientation = sac.orientation
        assert orientation.azimuth == 0
        assert orientation.dip == -90  # BHZ: cmpinc 0 is vertical up

        orientation.azimuth, orientation.dip = 90, 0
        assert sac.native.cmpaz == 90
        assert sac.native.cmpinc == 90

        sac.native.cmpaz = -90
        assert orientation.azimuth == 270
        assert sac.native.cmpaz == -90

        sac.native.cmpaz = None
        with pytest.raises(MissingValueError, match="cmpaz"):
            orientation.azimuth
        sac.native.cmpinc = None
        with pytest.raises(MissingValueError, match="cmpinc"):
            orientation.dip

    def test_sac_timestamps(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        sacio = SacIO.from_file(sacfile)
        assert sac.timestamps.e is not None
        assert sac.timestamps.b is not None
        assert (sac.timestamps.e - sac.timestamps.b).total_seconds() == pytest.approx(
            sacio.e - sacio.b, 0.000001
        )
        now = pd.Timestamp.now(UTC)
        with pytest.raises(AttributeError):
            sac.timestamps.e = now
        assert sac.timestamps.t0 is None
        sac.timestamps.t0 = now
        assert sac.timestamps.t0 is not None
        sac.timestamps.t0 = None
        assert sac.timestamps.t0 is None
        sac.timestamps.b = now
        assert sac.timestamps.b.timestamp() == pytest.approx(now.timestamp())
        with pytest.raises(TypeError):
            sac.timestamps.b = None  # type: ignore
        # Naive timestamp should be converted to UTC automatically now
        naive_now = pd.Timestamp.now()
        sac.timestamps.b = naive_now
        assert sac.timestamps.b.tzinfo == UTC

    def test_nested_objects_reject_unknown_attributes(self, sacfile: Path) -> None:
        """Unknown attributes on the nested helper objects must raise."""

        sac = SAC.from_file(sacfile)
        with pytest.raises(AttributeError):
            sac.seismogram.t0 = 60  # type: ignore[attr-defined]
        with pytest.raises(AttributeError):
            sac.station.foo = 60  # type: ignore[attr-defined]
        with pytest.raises(AttributeError):
            sac.event.foo = 60  # type: ignore[attr-defined]
        with pytest.raises(AttributeError):
            sac.orientation.foo = 60  # type: ignore[attr-defined]
        with pytest.raises(AttributeError):
            sac.timestamps.t10 = 60  # type: ignore[attr-defined]

    def test_set_sac_from_timestamp_optional_none(self, sacfile: Path) -> None:
        sac = SAC.from_file(sacfile)
        sac.event._set_sac_from_timestamp(SAC_OPTIONAL_TIME_HEADERS.o, None)
        assert getattr(sac.event._parent, SAC_OPTIONAL_TIME_HEADERS.o) is None


class TestSacOrientationProperties:
    # -12345 is SAC's "undefined" value; SacIO stores it as None.
    @given(
        st.floats(allow_nan=False, allow_infinity=False).filter(
            lambda value: value != -12345
        )
    )
    def test_any_cmpaz_reads_wrapped(self, cmpaz: float) -> None:
        sac = SAC()
        sac.native.cmpaz = cmpaz
        assert sac.orientation.azimuth == to_azimuth(cmpaz)
        assert sac.native.cmpaz == cmpaz

    @given(st.floats(min_value=-90, max_value=90))
    def test_dip_round_trips_through_cmpinc(self, dip: float) -> None:
        sac = SAC()
        sac.orientation.dip = dip
        assert sac.native.cmpinc == dip + 90
        assert sac.orientation.dip == pytest.approx(dip, abs=1e-12)

    @given(
        st.floats(min_value=90, exclude_min=True)
        | st.floats(max_value=-90, exclude_max=True)
        | st.just(float("nan"))
    )
    def test_dip_setter_rejects_out_of_range(self, dip: float) -> None:
        sac = SAC()
        sac.native.cmpinc = 0
        with pytest.raises(ValueError):
            sac.orientation.dip = dip
        assert sac.native.cmpinc == 0


@pytest.mark.parametrize("channel", ["BHZ", "BHN", "BHE"])
def test_real_missing_orientation_raises(
    three_component_events_assets: dict[str, dict[str, dict[str, dict[str, Path]]]],
    channel: str,
) -> None:
    site = three_component_events_assets["special"]["missing_orientation"]
    orientation = SAC.from_file(site["AK.BAL.--"][channel]).orientation
    with pytest.raises(MissingValueError, match="cmpaz"):
        orientation.azimuth
    with pytest.raises(MissingValueError, match="cmpinc"):
        orientation.dip


class TestFetch:
    def test_fetches_and_parses_single_member(
        self,
        monkeypatch: pytest.MonkeyPatch,
        assets: dict[str, Path],
        sac_channel: ChannelIdentity,
    ) -> None:
        sac_bytes = assets["orgfile"].read_bytes()
        calls: list[tuple[str, dict[str, object]]] = []

        def fake_http_get(
            url: str, fields: dict[str, object], **kwargs: object
        ) -> bytes:
            calls.append((url, fields))
            return _zip_of({"IU.ANMO.00.BHZ.SAC": sac_bytes})

        monkeypatch.setattr("pysmo.tools.web.http_get", fake_http_get)

        sac = SAC.fetch(
            channel=sac_channel,
            starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
            endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
        )

        assert isinstance(sac, SAC)
        assert sac.channel == sac_channel

        _, fields = calls[0]
        assert (fields["net"], fields["sta"], fields["loc"], fields["cha"]) == (
            "IU",
            "ANMO",
            "00",
            "BHZ",
        )
        assert fields["format"] == "sac.zip"
        assert fields["starttime"] == "2010-02-27T06:44:00+00:00"
        assert fields["endtime"] == "2010-02-27T06:54:00+00:00"

    def test_empty_response_raises(
        self, monkeypatch: pytest.MonkeyPatch, sac_channel: ChannelIdentity
    ) -> None:
        """dataselect returns an empty body (HTTP 204) for a well-formed
        request that matches no data -- not a zero-member zip archive.
        Confirmed against the live service."""
        monkeypatch.setattr("pysmo.tools.web.http_get", lambda *args, **kwargs: b"")

        with pytest.raises(ValueError, match="No waveform data returned"):
            SAC.fetch(
                channel=sac_channel,
                starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
                endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
            )

    def test_no_members_raises(
        self, monkeypatch: pytest.MonkeyPatch, sac_channel: ChannelIdentity
    ) -> None:
        monkeypatch.setattr(
            "pysmo.tools.web.http_get", lambda *args, **kwargs: _zip_of({})
        )

        with pytest.raises(ValueError, match="contains no SAC segments"):
            SAC.fetch(
                channel=sac_channel,
                starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
                endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
            )

    def test_non_zip_response_raises(
        self, monkeypatch: pytest.MonkeyPatch, sac_channel: ChannelIdentity
    ) -> None:
        monkeypatch.setattr(
            "pysmo.tools.web.http_get", lambda *args, **kwargs: b"not a zip archive"
        )

        with pytest.raises(ValueError, match="Not a valid zip archive"):
            SAC.fetch(
                channel=sac_channel,
                starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
                endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
            )

    def test_corrupt_member_raises(
        self, monkeypatch: pytest.MonkeyPatch, sac_channel: ChannelIdentity
    ) -> None:
        monkeypatch.setattr(
            "pysmo.tools.web.http_get",
            lambda *args, **kwargs: _zip_of({"segment.SAC": b"too short"}),
        )

        with pytest.raises(ValueError, match="Could not parse segment"):
            SAC.fetch(
                channel=sac_channel,
                starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
                endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
            )

    def test_multiple_members_raises(
        self,
        monkeypatch: pytest.MonkeyPatch,
        assets: dict[str, Path],
        sac_channel: ChannelIdentity,
    ) -> None:
        sac_bytes = assets["orgfile"].read_bytes()
        monkeypatch.setattr(
            "pysmo.tools.web.http_get",
            lambda *args, **kwargs: _zip_of(
                {"segment_1.SAC": sac_bytes, "segment_2.SAC": sac_bytes}
            ),
        )

        with pytest.raises(ValueError, match="2 segments"):
            SAC.fetch(
                channel=sac_channel,
                starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
                endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
            )


class TestFromZip:
    def test_from_zip_single_segment(
        self, assets: dict[str, Path], sac_channel: ChannelIdentity
    ) -> None:
        sac_bytes = assets["orgfile"].read_bytes()
        archive = _zip_of({"IU.ANMO.00.BHZ.SAC": sac_bytes})

        sac = SAC.from_zip(archive)

        assert isinstance(sac, SAC)
        assert sac.channel == sac_channel

    def test_from_zip_no_segments_raises(self) -> None:
        with pytest.raises(ValueError, match="contains no SAC segments"):
            SAC.from_zip(_zip_of({}))

    def test_from_zip_multiple_segments_raises(self, assets: dict[str, Path]) -> None:
        sac_bytes = assets["orgfile"].read_bytes()
        archive = _zip_of({"segment_1.SAC": sac_bytes, "segment_2.SAC": sac_bytes})

        with pytest.raises(ValueError, match="2 segments") as excinfo:
            SAC.from_zip(archive)
        assert "SAC.all_from_zip()" in str(excinfo.value)

    def test_from_zip_non_zip_raises(self) -> None:
        with pytest.raises(ValueError, match="Not a valid zip archive"):
            SAC.from_zip(b"not a zip archive")

    def test_from_zip_corrupt_member_raises(self) -> None:
        archive = _zip_of({"segment.SAC": b"too short"})
        with pytest.raises(ValueError, match="Could not parse segment"):
            SAC.from_zip(archive)

    def test_all_from_zip_returns_all_segments(self, assets: dict[str, Path]) -> None:
        sac_bytes = assets["orgfile"].read_bytes()
        archive = _zip_of({"segment_1.SAC": sac_bytes, "segment_2.SAC": sac_bytes})

        segments = SAC.all_from_zip(archive)

        assert len(segments) == 2
        assert all(isinstance(segment, SAC) for segment in segments)

    def test_all_from_zip_empty_archive_returns_empty_list(self) -> None:
        assert SAC.all_from_zip(_zip_of({})) == []
