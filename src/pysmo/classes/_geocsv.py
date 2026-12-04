"""GeoCSV import classes compatible with pysmo types."""

from os import PathLike
from typing import Self

import numpy as np
import numpy.typing as npt
import pandas as pd
from attrs import cmp_using, define, field, setters, validators

from pysmo._types.seismogram import SeismogramEndtimeMixin
from pysmo.exceptions import MissingValueError
from pysmo.lib.converters import (
    to_ndarray,
    to_timedelta,
    to_utc_timestamp,
)
from pysmo.lib.identities import (
    ChannelIdentity,
    SensorIdentity,
    StationIdentity,
)
from pysmo.lib.io import (
    extract_geocsv_timeseries,
    merge_geocsv_timeseries,
    parse_geocsv,
    write_geocsv,
)
from pysmo.lib.validators import is_positive_timedelta
from pysmo.tools.web import fetch_geocsvseismogram
from pysmo.typing import PositiveTimedelta, UtcTimestamp

__all__ = ["GeoCsvSeismogram"]


@define(kw_only=True)
class GeoCsvSeismogram(SeismogramEndtimeMixin):
    r"""Import/export class for seismograms in the GeoCSV timeseries format.

    Reads a waveform from the timeseries flavour of
    [GeoCSV](https://ds.iris.edu/files/documents/GeoCSV.pdf) and exposes
    it as a [`Seismogram`][pysmo.Seismogram]-compatible object.

    This class is intended as a data-ingestion step. Once loaded, use
    [`clone_to_mini`][pysmo.functions.clone_to_mini] to convert the
    waveform to a [`MiniSeismogram`][pysmo.MiniSeismogram], which can then
    be passed to [`copy_from_mini`][pysmo.functions.copy_from_mini] to
    populate another object such as a [`SAC`][pysmo.classes.SAC] instance.
    Use [`write`][pysmo.classes.GeoCsvSeismogram.write] to serialise the
    instance back to a GeoCSV 2.0 file, or [`pysmo.lib.io.write_geocsv`][]
    to write one or more `Seismogram`-compatible objects in a single call.

    Examples:
        ```python
        >>> from pysmo.classes import GeoCsvSeismogram
        >>> text = '''\
        ... # dataset: GeoCSV 2.0
        ... # delimiter: ,
        ... # field_unit: UTC, Counts
        ... # field_type: datetime, INTEGER
        ... # SID: IU_ANMO_00_LHZ
        ... # sample_count: 3
        ... # sample_rate_hz: 1.0
        ... # start_time: 2010-02-27T06:30:00Z
        ... Time, Sample
        ... 2010-02-27T06:30:00Z, -47297
        ... 2010-02-27T06:30:01Z, -47298
        ... 2010-02-27T06:30:02Z, -47299'''
        >>> seismogram = GeoCsvSeismogram.from_text(text)
        >>> seismogram.sourceid
        'IU_ANMO_00_LHZ'
        >>> str(seismogram.channel)
        'IU.ANMO.00.LHZ'
        >>> seismogram.data
        array([-47297., -47298., -47299.])
        >>> seismogram.end_time
        Timestamp('2010-02-27 06:30:02+0000', tz='UTC')
        >>> import pathlib
        >>> seismogram.write("out.geocsv"); recovered = GeoCsvSeismogram.from_text(pathlib.Path("out.geocsv").read_text())
        >>> recovered.sourceid
        'IU_ANMO_00_LHZ'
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
        converter=to_ndarray,
        validator=validators.instance_of(np.ndarray),
        on_setattr=setters.pipe(setters.convert, setters.validate),
        eq=cmp_using(eq=np.array_equal),
    )
    """Seismogram data."""

    sourceid: str = field(
        validator=validators.instance_of(str),
        on_setattr=setters.validate,
    )
    """FDSN Source Identifier as carried in the GeoCSV `SID` header.

    Stored verbatim as parsed, e.g. `IU_ANMO_00_LHZ`, with no `FDSN:` URN
    prefix, and the channel is not split into band/source/subsource. This
    differs from [`MSeed.sourceid`][pysmo.classes.MSeed.sourceid], which
    keeps the full URN form. Setting
    [`channel`][pysmo.classes.GeoCsvSeismogram.channel] rebuilds it.
    """

    @property
    def channel(self) -> ChannelIdentity:
        """SEED identity of the channel, read from `sourceid`.

        Setting it rebuilds `sourceid`.

        Raises:
            MissingValueError: If `sourceid` is empty.
            ValueError: If `sourceid` does not have the form
                `NET_STA_LOC_CHA`.
        """
        if not self.sourceid:
            raise MissingValueError("GeoCSV seismogram has no SID.")
        parts = self.sourceid.split("_")
        if len(parts) != 4:
            raise ValueError(f"Cannot read a channel from SID {self.sourceid!r}.")
        network_code, station_code, location_code, channel_code = parts
        station = StationIdentity(network_code=network_code, code=station_code)
        sensor = SensorIdentity(station=station, code=location_code)
        return ChannelIdentity(sensor=sensor, code=channel_code)

    @channel.setter
    def channel(self, value: ChannelIdentity) -> None:
        station = value.sensor.station
        self.sourceid = (
            f"{station.network_code}_{station.code}_{value.sensor.code}_{value.code}"
        )

    @property
    def sample_count(self) -> int:
        """Number of samples, always equal to `len(data)`."""
        return len(self.data)

    @classmethod
    def from_text(cls, text: str) -> Self:
        """Create a new instance from a GeoCSV text body.

        The text may contain several timeseries datasets (the EarthScope
        dataselect service returns one dataset per contiguous segment);
        they are merged into a single continuous waveform.

        Args:
            text: GeoCSV text containing one or more timeseries datasets.

        Returns:
            A new GeoCsvSeismogram instance.

        Raises:
            ValueError: If the text contains no GeoCSV datasets, a dataset
                is not a valid timeseries, or the datasets cannot be merged
                into a continuous waveform (data gaps, differing channels
                or sample rates).
        """
        datasets = parse_geocsv(text)
        if not datasets:
            raise ValueError("No GeoCSV datasets found in text.")
        segment = merge_geocsv_timeseries(
            [extract_geocsv_timeseries(dataset) for dataset in datasets]
        )
        return cls(
            begin_time=segment.start_time,
            # integer ns keeps sub-microsecond precision the float form loses
            delta=pd.Timedelta(round(1_000_000_000 / segment.sample_rate_hz), "ns"),
            data=segment.data,
            sourceid=segment.sourceid,
        )

    @classmethod
    def fetch(
        cls,
        *,
        channel: ChannelIdentity,
        starttime: pd.Timestamp,
        endtime: pd.Timestamp,
    ) -> Self:
        """Fetch and parse a seismogram from EarthScope's FDSN dataselect service.

        For a window relative to a predicted phase arrival instead, compute
        the window yourself (e.g. with
        [`pysmo.tools.traveltime.travel_times`][], which shows exactly this
        in its own Examples) and pass the resulting `starttime`/`endtime`
        here.

        Args:
            channel: Channel to request.
            starttime: Start of the requested time window (UTC).
            endtime: End of the requested time window (UTC).

        Returns:
            A new GeoCsvSeismogram instance.

        Raises:
            ValueError: If no waveform data are returned for the given window,
                or the returned segments cannot be merged into a continuous
                trace (data gaps, differing channels or sample rates).
            urllib3.exceptions.ResponseError: If the dataselect web service
                returns an HTTP error.

        Examples:
            <!-- skip: start if(not run_real_web_requests) -->
            ```python
            >>> import pandas as pd
            >>> from pysmo.classes import GeoCsvSeismogram
            >>> from pysmo.lib.identities import (
            ...     ChannelIdentity,
            ...     SensorIdentity,
            ...     StationIdentity,
            ... )
            >>> channel = ChannelIdentity(
            ...     sensor=SensorIdentity(
            ...         station=StationIdentity(network_code="IU", code="ANMO"),
            ...         code="00",
            ...     ),
            ...     code="LHZ",
            ... )
            >>> seismogram = GeoCsvSeismogram.fetch(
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
        waveform_bytes = fetch_geocsvseismogram(
            channel=channel, starttime=starttime, endtime=endtime
        )
        if not waveform_bytes.strip():
            raise ValueError(
                "No waveform data returned for "
                + f"{channel} between {starttime} and "
                + f"{endtime}."
            )
        return cls.from_text(waveform_bytes.decode("utf-8"))

    def write(self, path: str | PathLike[str]) -> None:
        r"""Write this seismogram to a GeoCSV 2.0 file.

        Serialises the instance as a single GeoCSV 2.0 timeseries dataset.
        To write several seismograms into one multi-dataset file use
        [`pysmo.lib.io.write_geocsv`][] directly.

        Args:
            path: Destination file path. The file is written in UTF-8 text
                mode and any existing content is overwritten.

        Examples:
            ```python
            >>> import pathlib
            >>> from pysmo.classes import GeoCsvSeismogram
            >>> text = '''\
            ... # dataset: GeoCSV 2.0
            ... # delimiter: ,
            ... # field_unit: UTC, Counts
            ... # field_type: datetime, INTEGER
            ... # SID: IU_ANMO_00_LHZ
            ... # sample_count: 3
            ... # sample_rate_hz: 1.0
            ... # start_time: 2010-02-27T06:30:00Z
            ... Time, Sample
            ... 2010-02-27T06:30:00Z, -47297
            ... 2010-02-27T06:30:01Z, -47298
            ... 2010-02-27T06:30:02Z, -47299'''
            >>> seismogram = GeoCsvSeismogram.from_text(text)
            >>> seismogram.write("out.geocsv"); recovered = GeoCsvSeismogram.from_text(
            ...     pathlib.Path("out.geocsv").read_text()
            ... )
            >>> recovered.sourceid == seismogram.sourceid
            True
            >>>
            ```
        """
        write_geocsv(self, path)
