"""miniSEED import/export class compatible with pysmo types."""

from os import PathLike
from typing import Self

import numpy as np
import numpy.typing as npt
import pandas as pd
import pymseed
from attrs import cmp_using, define, field, setters, validators
from pymseed.mstracelist import MS3TraceList, MS3TraceSeg

from pysmo import ChannelCode, SensorCode, channel_key
from pysmo._types.seismogram import SeismogramEndtimeMixin
from pysmo.lib.converters import to_timedelta, to_utc_timestamp
from pysmo.lib.io import write_mseed
from pysmo.lib.validators import is_positive_timedelta
from pysmo.tools.web import fetch_mseed
from pysmo.typing import PositiveTimedelta, UtcTimestamp

__all__ = ["MSeed"]


def _convert_mseed_data(value: object) -> npt.NDArray[np.float64]:
    """Coerce decoded samples to a `float64` array, always via a copy.

    `pymseed` yields whatever libmseed decoded (usually `int32` for
    STEIM-compressed data) as a zero-copy view into memory owned by the
    trace list. The copy both matches pysmo's floating-point `data`
    convention and detaches the array from that memory, which is freed when
    the trace list is closed.
    """
    return np.array(value, dtype=np.float64)


def _segments(tracelist: MS3TraceList) -> list[tuple[str, int, MS3TraceSeg]]:
    """Flatten a trace list into `(sourceid, publication_version, segment)` tuples."""
    return [
        (trace_id.sourceid, trace_id.pubversion, segment)
        for trace_id in tracelist
        for segment in trace_id
    ]


@define(kw_only=True, frozen=True)
class _SourceStationCode:
    """Station codes of an `MSeed`, kept as decoded, without validation."""

    network: str
    name: str


@define(kw_only=True, frozen=True)
class _SourceSensorCode:
    """Sensor codes of an `MSeed`, kept as decoded, without validation."""

    location: str
    station: _SourceStationCode


@define(kw_only=True)
class MSeed(SeismogramEndtimeMixin):
    """Import/export class for one contiguous miniSEED trace segment.

    Wraps EarthScope's `pymseed` and exposes a single regularly-sampled
    segment as a [`Seismogram`][pysmo.Seismogram]-compatible object. The
    `pymseed` trace-list hierarchy is flattened at read time: each
    contiguous segment becomes one `MSeed`.

    miniSEED carries no station location and no event data, only channel
    codes, timing and samples. `MSeed` is therefore a
    [`ChannelCode`][pysmo.ChannelCode], but not a
    [`Channel`][pysmo.Channel]: its `channel` and `sensor` are derived from
    `sourceid`, and so are the convenience properties `network`, `name`, and
    `location`. `sourceid` is the single authoritative value for the codes,
    so relabelling means setting `sourceid`. For a `Channel`, build a
    [`MiniChannel`][pysmo.MiniChannel] (or fetch a
    [`StationXML`][pysmo.classes.StationXML]) separately and combine.

    Use [`from_file`][pysmo.classes.MSeed.from_file] /
    [`from_bytes`][pysmo.classes.MSeed.from_bytes] to read a single
    segment, their `all_*` counterparts to read every segment, and
    [`fetch`][pysmo.classes.MSeed.fetch] to read directly from the
    EarthScope dataselect web service. Use
    [`write`][pysmo.classes.MSeed.write] to serialise back to a miniSEED
    file, or [`pysmo.lib.io.write_mseed`][] to write several segments in a
    single call.

    Examples:
        ```python
        >>> from pysmo.classes import MSeed
        >>> seismogram = MSeed.from_file("example.mseed")
        >>> seismogram.sourceid
        'FDSN:IU_ANMO_00_B_H_Z'
        >>> seismogram.network, seismogram.name, seismogram.location, seismogram.channel
        ('IU', 'ANMO', '00', 'BHZ')
        >>>
        ```
    """

    begin_time: UtcTimestamp = field(
        converter=to_utc_timestamp,
        on_setattr=setters.convert,
    )
    """Seismogram begin time."""

    delta: PositiveTimedelta = field(
        converter=to_timedelta,
        validator=is_positive_timedelta,
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Seismogram sampling interval."""

    data: npt.NDArray[np.floating] = field(
        converter=_convert_mseed_data,
        validator=validators.instance_of(np.ndarray),
        on_setattr=setters.pipe(setters.convert, setters.validate),
        eq=cmp_using(eq=np.array_equal),
    )
    """Seismogram data, always `float64`."""

    sourceid: str = field(
        validator=validators.instance_of(str),
        on_setattr=setters.validate,
    )
    """FDSN Source Identifier this segment was read from.

    The full URN form as carried in miniSEED and returned by `pymseed`,
    e.g. `FDSN:IU_ANMO_00_B_H_Z`; the `FDSN:` prefix is kept and the
    channel is split into band/source/subsource. This differs from
    [`GeoCsvSeismogram.sourceid`][pysmo.classes.GeoCsvSeismogram.sourceid],
    which keeps the shorter GeoCSV `SID` header form. This is parse-time
    metadata and is not updated when other attributes change.
    """

    publication_version: int = field(converter=int)
    """miniSEED publication (quality) version this segment was read from."""

    @property
    def network(self) -> str:
        """Network code, derived from `sourceid` (read-only)."""
        return pymseed.sourceid2nslc(self.sourceid)[0]

    @property
    def name(self) -> str:
        """Station code, derived from `sourceid` (read-only)."""
        return pymseed.sourceid2nslc(self.sourceid)[1]

    @property
    def location(self) -> str:
        """Location code, derived from `sourceid` (read-only)."""
        return pymseed.sourceid2nslc(self.sourceid)[2]

    @property
    def channel(self) -> str:
        """Channel code, derived from `sourceid` (read-only)."""
        return pymseed.sourceid2nslc(self.sourceid)[3]

    @property
    def sensor(self) -> SensorCode:
        """Codes of the sensor, derived from `sourceid` (read-only)."""
        # A new object on each access: unlike SAC, `seis.sensor is seis.sensor` is False.
        network, name, location, _ = pymseed.sourceid2nslc(self.sourceid)
        station = _SourceStationCode(network=network, name=name)
        return _SourceSensorCode(location=location, station=station)

    @property
    def sample_count(self) -> int:
        """Number of samples, always equal to `len(data)`."""
        return len(self.data)

    @classmethod
    def _from_segment(
        cls, sourceid: str, publication_version: int, segment: MS3TraceSeg
    ) -> Self:
        return cls(
            begin_time=pd.Timestamp(segment.starttime, unit="ns", tz="UTC"),
            delta=pd.Timedelta(seconds=1.0 / segment.samprate),
            data=segment.np_datasamples,
            sourceid=sourceid,
            publication_version=publication_version,
        )

    @classmethod
    def _all_from_tracelist(cls, tracelist: MS3TraceList) -> list[Self]:
        return [cls._from_segment(*entry) for entry in _segments(tracelist)]

    @classmethod
    def _one_from_tracelist(cls, tracelist: MS3TraceList, source: str) -> Self:
        segments = cls._all_from_tracelist(tracelist)
        if len(segments) == 1:
            return segments[0]
        if not segments:
            raise ValueError(f"No miniSEED data found in {source}.")
        segment_lines = "\n".join(
            f"  {'.'.join(channel_key(s))}  {s.begin_time} -- {s.end_time}"
            for s in segments
        )
        raise ValueError(
            f"{source} holds {len(segments)} contiguous segments; "
            + "MSeed.from_bytes()/from_file() requires exactly one. Use "
            + "MSeed.all_from_bytes()/all_from_file() instead. Segments found:\n"
            + f"{segment_lines}"
        )

    @classmethod
    def from_file(cls, filename: str | PathLike[str]) -> Self:
        """Create an instance from a miniSEED file with exactly one contiguous segment.

        Args:
            filename: Path to the miniSEED file to read.

        Returns:
            A new MSeed instance.

        Raises:
            ValueError: If the file holds zero, or more than one, contiguous
                segment (a data gap, or more than one channel).
            pymseed.MiniSEEDError: If the file cannot be read as miniSEED.
        """
        with MS3TraceList.from_file(filename, unpack_data=True) as tracelist:
            return cls._one_from_tracelist(tracelist, f"file {filename!r}")

    @classmethod
    def all_from_file(cls, filename: str | PathLike[str]) -> list[Self]:
        """Create one instance per contiguous segment in a miniSEED file.

        Args:
            filename: Path to the miniSEED file to read.

        Returns:
            One MSeed instance per contiguous segment, grouped by source
            identifier and ordered by time within each. Empty if the file
            holds no data.

        Raises:
            pymseed.MiniSEEDError: If the file cannot be read as miniSEED.
        """
        with MS3TraceList.from_file(filename, unpack_data=True) as tracelist:
            return cls._all_from_tracelist(tracelist)

    @classmethod
    def from_bytes(cls, data: bytes) -> Self:
        """Create an instance from miniSEED bytes with exactly one contiguous segment.

        Args:
            data: Raw miniSEED bytes.

        Returns:
            A new MSeed instance.

        Raises:
            ValueError: If the data holds zero, or more than one, contiguous
                segment (a data gap, or more than one channel).
            pymseed.MiniSEEDError: If the data cannot be read as miniSEED.
        """
        with MS3TraceList.from_buffer(data, unpack_data=True) as tracelist:
            return cls._one_from_tracelist(tracelist, "the given bytes")

    @classmethod
    def all_from_bytes(cls, data: bytes) -> list[Self]:
        """Create one instance per contiguous segment in miniSEED bytes.

        Args:
            data: Raw miniSEED bytes.

        Returns:
            One MSeed instance per contiguous segment, grouped by source
            identifier and ordered by time within each. Empty if the data
            holds no segments.

        Raises:
            pymseed.MiniSEEDError: If the data cannot be read as miniSEED.
        """
        with MS3TraceList.from_buffer(data, unpack_data=True) as tracelist:
            return cls._all_from_tracelist(tracelist)

    @classmethod
    def fetch(
        cls, *, channel: ChannelCode, starttime: pd.Timestamp, endtime: pd.Timestamp
    ) -> Self:
        """Fetch and parse a seismogram from EarthScope's FDSN dataselect service.

        For a window relative to a predicted phase arrival instead, compute
        the window yourself (e.g. with
        [`pysmo.tools.traveltime.travel_times`][], which shows exactly this
        in its own Examples) and pass the resulting `starttime`/`endtime`
        here.

        To fetch once and interpret later (e.g. offline, or without
        repeating the network request), use
        [`pysmo.tools.web.fetch_mseed`][] and
        [`from_bytes`][pysmo.classes.MSeed.from_bytes] /
        [`all_from_bytes`][pysmo.classes.MSeed.all_from_bytes] directly
        instead.

        Args:
            channel: Codes of the channel to request.
            starttime: Start of the requested time window (UTC).
            endtime: End of the requested time window (UTC).

        Returns:
            A new MSeed instance.

        Raises:
            ValueError: If no waveform data are returned for the given
                window, or more than one contiguous segment is returned
                (a data gap, or a wildcarded channel/location code matching
                more than one channel).
            urllib3.exceptions.ResponseError: If the dataselect web service
                returns an HTTP error.

        Examples:
            <!-- skip: start if(not run_real_web_requests) -->
            ```python
            >>> import pandas as pd
            >>> from pysmo import MiniChannelCode
            >>> from pysmo.classes import MSeed
            >>> channel = MiniChannelCode.from_codes(
            ...     network="IU", name="ANMO", location="00", channel="LHZ"
            ... )
            >>> seismogram = MSeed.fetch(
            ...     channel=channel,
            ...     starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
            ...     endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
            ... )
            >>>
            ```
            <!-- skip: end -->
        """
        starttime = to_utc_timestamp(starttime)
        endtime = to_utc_timestamp(endtime)
        waveform_bytes = fetch_mseed(
            channel=channel, starttime=starttime, endtime=endtime
        )
        if not waveform_bytes:
            raise ValueError(
                "No waveform data returned for "
                + f"{'.'.join(channel_key(channel))} between {starttime} and "
                + f"{endtime}."
            )
        return cls.from_bytes(waveform_bytes)

    def write(self, path: str | PathLike[str]) -> None:
        """Write this seismogram to a miniSEED file.

        Samples are written as `float64` (uncompressed) and the
        publication version is set to 1; `sourceid` and timing are
        preserved, `publication_version` is not. For STEIM integer
        compression, or to write several seismograms into one file, use
        [`pysmo.lib.io.write_mseed`][] directly.

        Args:
            path: Destination file path. Any existing content is
                overwritten.
        """
        write_mseed([(self, self)], path)
