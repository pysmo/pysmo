"""Tools for fetching seismological data from web services.

Thin wrappers around FDSN web services (EarthScope's, except `fetch_quakeml`,
which targets USGS since EarthScope retired its event service).
`fetch_stationxml`, `fetch_station_inventory`, `fetch_sacpz`,
`fetch_geocsvseismogram`, `fetch_sac`, `fetch_mseed`, and `fetch_quakeml`
return raw, unparsed responses, mostly a lower-level counterpart to a
class's own parsing entry point (e.g.
[`SAC.fetch`][pysmo.classes.SAC.fetch],
[`QuakeML.all_from_bytes`][pysmo.classes.QuakeML.all_from_bytes]), useful on
their own for saving a raw response to disk and deferring parsing to later,
without another network request.

Predicted arrival times, used to window these fetches, are computed
locally by [`pysmo.tools.traveltime`][] with no web service involved.
"""

from dataclasses import dataclass
from typing import Any, Literal, Self

import pandas as pd

from pysmo.lib.converters import to_utc_timestamp
from pysmo.lib.identities import ChannelIdentity
from pysmo.lib.io import (
    DEFAULT_REQUEST_RETRIES,
    DEFAULT_RETRY_DELAY_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    http_get,
)

__all__ = [
    "QuakeMLOrderBy",
    "fetch_geocsvseismogram",
    "fetch_mseed",
    "fetch_quakeml",
    "fetch_sac",
    "fetch_sacpz",
    "fetch_station_inventory",
    "fetch_stationxml",
]

type QuakeMLOrderBy = Literal["time", "time-asc", "magnitude", "magnitude-asc"]
"""Allowed `orderby` values for [`fetch_quakeml`][pysmo.tools.web.fetch_quakeml]."""


@dataclass(init=False)
class _ServiceDefaults:
    """Default web-service endpoints and HTTP retry policy.

    Mostly EarthScope's (`fdsnws-station`/`-dataselect`); `event_url` is
    USGS because EarthScope retired its `fdsnws-event` service.
    """

    def __new__(cls) -> Self:
        raise RuntimeError(
            "_ServiceDefaults is not meant to be instantiated. "
            + "Use _ServiceDefaults.<attribute> instead."
        )

    station_url: str = "https://service.earthscope.org/fdsnws/station/1/query"
    event_url: str = "https://earthquake.usgs.gov/fdsnws/event/1/query"
    dataselect_url: str = "https://service.earthscope.org/fdsnws/dataselect/1/query"
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    request_retries: int = DEFAULT_REQUEST_RETRIES
    retry_delay_seconds: int = DEFAULT_RETRY_DELAY_SECONDS


def _isoformat_or_none(value: pd.Timestamp | None) -> str | None:
    """Convert a timestamp to a UTC ISO 8601 string, passing `None` through."""
    return None if value is None else to_utc_timestamp(value).isoformat()


def _check_radial_search(
    *,
    latitude: float | None,
    longitude: float | None,
    minradius: float | None,
    maxradius: float | None,
) -> None:
    """Reject a radial search that gives a radius but no centre.

    Both FDSN services require `latitude` and `longitude` whenever
    `minradius`/`maxradius` is set; raising here gives a clearer message
    than the service's generic HTTP 400.
    """
    if (minradius is not None or maxradius is not None) and (
        latitude is None or longitude is None
    ):
        raise ValueError(
            "A radial search (minradius/maxradius) needs both latitude and "
            + "longitude to set the centre."
        )


def _channel_params(channel: ChannelIdentity) -> dict[str, str]:
    """FDSN query parameters selecting one channel."""
    sensor = channel.sensor
    return {
        "net": sensor.station.network_code,
        "sta": sensor.station.code,
        # FDSN web services select a blank location code with "--".
        "loc": sensor.code or "--",
        "cha": channel.code,
    }


def fetch_stationxml(*, channel: ChannelIdentity) -> bytes:
    """Fetch raw StationXML response metadata bytes for a station/channel.

    A lower-level counterpart to
    [`StationXML.fetch`][pysmo.classes.StationXML.fetch]: returns the
    StationXML document unparsed and uninterpreted, covering every response
    epoch on record for the requested channel. Save it to disk to defer
    parsing to later (offline, without another network request) via
    [`StationXML.from_bytes`][pysmo.classes.StationXML.from_bytes] or
    [`StationXML.all_from_bytes`][pysmo.classes.StationXML.all_from_bytes].

    Args:
        channel: Channel to request.

    Returns:
        Raw StationXML document bytes.

    Raises:
        urllib3.exceptions.ResponseError: If the station web service returns
            an HTTP error, including a 404 when the channel is not found.

    Examples:
        <!-- skip: start if(not run_real_web_requests) -->
        ```python
        >>> from pathlib import Path
        >>> from pysmo.lib.identities import (
        ...     ChannelIdentity,
        ...     SensorIdentity,
        ...     StationIdentity,
        ... )
        >>> from pysmo.tools.web import fetch_stationxml
        >>> channel = ChannelIdentity(
        ...     sensor=SensorIdentity(
        ...         station=StationIdentity(network_code="IU", code="ANMO"),
        ...         code="00",
        ...     ),
        ...     code="BHZ",
        ... )
        >>> xml = fetch_stationxml(channel=channel)
        >>> _ = Path("ANMO.xml").write_bytes(xml)
        >>>
        ```
        <!-- skip: end -->
    """
    return http_get(
        _ServiceDefaults.station_url,
        {**_channel_params(channel), "level": "response", "nodata": "404"},
        timeout_seconds=_ServiceDefaults.timeout_seconds,
        request_retries=_ServiceDefaults.request_retries,
        retry_delay_seconds=_ServiceDefaults.retry_delay_seconds,
    )


def fetch_sacpz(*, channel: ChannelIdentity, time: pd.Timestamp | None = None) -> str:
    """Fetch raw SAC PZ response metadata text for a station/channel.

    Fetched from `fdsnws-station` with `level=response&format=sacpz`,
    EarthScope's designated replacement for the `irisws-sacpz` service.

    A lower-level counterpart to
    [`SacPZ.fetch`][pysmo.classes.SacPZ.fetch]: returns the response
    metadata unparsed and uninterpreted. Save it to disk to defer parsing
    to later (offline, without another network request) via
    [`SacPZ.from_text`][pysmo.classes.SacPZ.from_text] or
    [`SacPZ.all_from_text`][pysmo.classes.SacPZ.all_from_text].

    Args:
        channel: Channel to request.
        time: Timestamp used to select the response epoch server-side, so
            exactly one epoch is returned. If `None`, the web service
            defaults to the currently-open epoch.

    Returns:
        Raw SAC PZ text.

    Raises:
        urllib3.exceptions.ResponseError: If the web service returns an HTTP
            error, including a 404 when the channel is not found.

    Examples:
        <!-- skip: start if(not run_real_web_requests) -->
        ```python
        >>> from pathlib import Path
        >>> from pysmo.lib.identities import (
        ...     ChannelIdentity,
        ...     SensorIdentity,
        ...     StationIdentity,
        ... )
        >>> from pysmo.tools.web import fetch_sacpz
        >>> channel = ChannelIdentity(
        ...     sensor=SensorIdentity(
        ...         station=StationIdentity(network_code="IU", code="ANMO"),
        ...         code="00",
        ...     ),
        ...     code="BHZ",
        ... )
        >>> text = fetch_sacpz(channel=channel)
        >>> _ = Path("ANMO.pz").write_text(text)
        >>>
        ```
        <!-- skip: end -->
    """
    params: dict[str, Any] = {
        **_channel_params(channel),
        "level": "response",
        "format": "sacpz",
        "nodata": "404",
    }
    if time is not None:
        params["time"] = _isoformat_or_none(time)
    return http_get(
        _ServiceDefaults.station_url,
        params,
        timeout_seconds=_ServiceDefaults.timeout_seconds,
        request_retries=_ServiceDefaults.request_retries,
        retry_delay_seconds=_ServiceDefaults.retry_delay_seconds,
    ).decode("utf-8")


def _fetch_dataselect(
    *,
    channel: ChannelIdentity,
    starttime: pd.Timestamp,
    endtime: pd.Timestamp,
    response_format: str,
) -> bytes:
    """Fetch raw bytes from the FDSN dataselect service for a channel/window.

    Shared request plumbing for `fetch_geocsvseismogram`, `fetch_sac` and
    `fetch_mseed`; they differ only in the `format` value.
    """
    starttime = to_utc_timestamp(starttime)
    endtime = to_utc_timestamp(endtime)
    return http_get(
        _ServiceDefaults.dataselect_url,
        {
            **_channel_params(channel),
            "starttime": starttime.isoformat(),
            "endtime": endtime.isoformat(),
            "format": response_format,
        },
        timeout_seconds=_ServiceDefaults.timeout_seconds,
        request_retries=_ServiceDefaults.request_retries,
        retry_delay_seconds=_ServiceDefaults.retry_delay_seconds,
    )


def fetch_geocsvseismogram(
    *, channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
) -> bytes:
    """Fetch raw GeoCSV waveform bytes for a channel and time window.

    A lower-level counterpart to
    [`GeoCsvSeismogram.fetch`][pysmo.classes.GeoCsvSeismogram.fetch]:
    returns the waveform unparsed and uninterpreted. Save it to disk to
    defer parsing to later (offline, without another network request)
    via [`GeoCsvSeismogram.from_text`][pysmo.classes.GeoCsvSeismogram.from_text].

    Args:
        channel: Channel to request.
        starttime: Start of the requested time window (UTC).
        endtime: End of the requested time window (UTC).

    Returns:
        Raw GeoCSV document bytes.

    Raises:
        urllib3.exceptions.ResponseError: If the dataselect web service
            returns an HTTP error.

    Examples:
        <!-- skip: start if(not run_real_web_requests) -->
        ```python
        >>> import pandas as pd
        >>> from pathlib import Path
        >>> from pysmo.lib.identities import (
        ...     ChannelIdentity,
        ...     SensorIdentity,
        ...     StationIdentity,
        ... )
        >>> from pysmo.tools.web import fetch_geocsvseismogram
        >>> channel = ChannelIdentity(
        ...     sensor=SensorIdentity(
        ...         station=StationIdentity(network_code="IU", code="ANMO"),
        ...         code="00",
        ...     ),
        ...     code="LHZ",
        ... )
        >>> data = fetch_geocsvseismogram(
        ...     channel=channel,
        ...     starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
        ...     endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
        ... )
        >>> _ = Path("ANMO.geocsv").write_bytes(data)
        >>>
        ```
        <!-- skip: end -->
    """
    return _fetch_dataselect(
        channel=channel,
        starttime=starttime,
        endtime=endtime,
        response_format="geocsv",
    )


def fetch_sac(
    *, channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
) -> bytes:
    """Fetch a raw SAC zip archive for a channel and time window.

    A lower-level counterpart to [`SAC.fetch`][pysmo.classes.SAC.fetch]:
    returns the zip archive returned by the dataselect web service
    unparsed and uninterpreted, without extracting or reading any of its
    members. Save it to disk to defer parsing to later (offline, without another
    network request) via
    [`SAC.from_zip`][pysmo.classes.SAC.from_zip] or
    [`SAC.all_from_zip`][pysmo.classes.SAC.all_from_zip].

    Args:
        channel: Channel to request.
        starttime: Start of the requested time window (UTC).
        endtime: End of the requested time window (UTC).

    Returns:
        Raw zip archive bytes, as returned by the dataselect web service.

    Raises:
        urllib3.exceptions.ResponseError: If the dataselect web service
            returns an HTTP error.

    Examples:
        <!-- skip: start if(not run_real_web_requests) -->
        ```python
        >>> import pandas as pd
        >>> from pathlib import Path
        >>> from pysmo.lib.identities import (
        ...     ChannelIdentity,
        ...     SensorIdentity,
        ...     StationIdentity,
        ... )
        >>> from pysmo.tools.web import fetch_sac
        >>> channel = ChannelIdentity(
        ...     sensor=SensorIdentity(
        ...         station=StationIdentity(network_code="IU", code="ANMO"),
        ...         code="00",
        ...     ),
        ...     code="LHZ",
        ... )
        >>> data = fetch_sac(
        ...     channel=channel,
        ...     starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
        ...     endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
        ... )
        >>> _ = Path("ANMO.sac.zip").write_bytes(data)
        >>>
        ```
        <!-- skip: end -->
    """
    return _fetch_dataselect(
        channel=channel,
        starttime=starttime,
        endtime=endtime,
        response_format="sac.zip",
    )


def fetch_mseed(
    *, channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
) -> bytes:
    """Fetch raw miniSEED waveform bytes for a channel and time window.

    A lower-level counterpart to [`MSeed.fetch`][pysmo.classes.MSeed.fetch]:
    returns the miniSEED body returned by the dataselect web service
    unparsed and uninterpreted. Save it to disk to defer parsing to later (offline, without another
    network request) via
    [`MSeed.from_bytes`][pysmo.classes.MSeed.from_bytes] or
    [`MSeed.all_from_bytes`][pysmo.classes.MSeed.all_from_bytes].

    Args:
        channel: Channel to request.
        starttime: Start of the requested time window (UTC).
        endtime: End of the requested time window (UTC).

    Returns:
        Raw miniSEED bytes, as returned by the dataselect web service. An
        empty `bytes` object if the service reports no data for the window.

    Raises:
        urllib3.exceptions.ResponseError: If the dataselect web service
            returns an HTTP error.

    Examples:
        <!-- skip: start if(not run_real_web_requests) -->
        ```python
        >>> import pandas as pd
        >>> from pathlib import Path
        >>> from pysmo.lib.identities import (
        ...     ChannelIdentity,
        ...     SensorIdentity,
        ...     StationIdentity,
        ... )
        >>> from pysmo.tools.web import fetch_mseed
        >>> channel = ChannelIdentity(
        ...     sensor=SensorIdentity(
        ...         station=StationIdentity(network_code="IU", code="ANMO"),
        ...         code="00",
        ...     ),
        ...     code="LHZ",
        ... )
        >>> data = fetch_mseed(
        ...     channel=channel,
        ...     starttime=pd.Timestamp("2010-02-27T06:44:00Z"),
        ...     endtime=pd.Timestamp("2010-02-27T06:54:00Z"),
        ... )
        >>> _ = Path("ANMO.mseed").write_bytes(data)
        >>>
        ```
        <!-- skip: end -->
    """
    return _fetch_dataselect(
        channel=channel,
        starttime=starttime,
        endtime=endtime,
        response_format="miniseed",
    )


def fetch_quakeml(
    *,
    starttime: pd.Timestamp | None = None,
    endtime: pd.Timestamp | None = None,
    updatedafter: pd.Timestamp | None = None,
    minlatitude: float | None = None,
    maxlatitude: float | None = None,
    minlongitude: float | None = None,
    maxlongitude: float | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    minradius: float | None = None,
    maxradius: float | None = None,
    mindepth_km: float | None = None,
    maxdepth_km: float | None = None,
    minmagnitude: float | None = None,
    maxmagnitude: float | None = None,
    magnitudetype: str | None = None,
    eventtype: str | None = None,
    eventid: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
    orderby: QuakeMLOrderBy | None = None,
    catalog: str | None = None,
    contributor: str | None = None,
) -> bytes:
    """Fetch raw QuakeML 1.2 event metadata bytes from the USGS fdsnws-event service.

    A lower-level counterpart to
    [`QuakeML.all_from_query`][pysmo.classes.QuakeML.all_from_query]: returns
    the QuakeML document unparsed. All parameters are optional;
    `fetch_quakeml()` with no arguments is a valid "everything" request,
    bounded only by the service's own limits.

    Args:
        starttime: Keep events at or after this origin time (UTC).
        endtime: Keep events at or before this origin time (UTC).
        updatedafter: Keep events modified after this time (UTC).
        minlatitude: Southern edge of a bounding box, in degrees.
        maxlatitude: Northern edge of a bounding box, in degrees.
        minlongitude: Western edge of a bounding box, in degrees.
        maxlongitude: Eastern edge of a bounding box, in degrees.
        latitude: Centre latitude for a radial search, in degrees.
        longitude: Centre longitude for a radial search, in degrees.
        minradius: Inner radius for a radial search, in degrees.
        maxradius: Outer radius for a radial search, in degrees.
        mindepth_km: Minimum event depth, in **kilometres** (the
            fdsnws-event filter unit; the parsed
            [`QuakeML.depth`][pysmo.classes.QuakeML] is in metres).
        maxdepth_km: Maximum event depth, in **kilometres**.
        minmagnitude: Minimum event magnitude.
        maxmagnitude: Maximum event magnitude.
        magnitudetype: Magnitude type to filter on (e.g. `"Mw"`).
        eventtype: QuakeML event type, or a comma-separated list of them.
        eventid: Select a single event by the service's event id.
        limit: Maximum number of events to return.
        offset: Return events starting from this 1-based position.
        orderby: Sort order, one of `"time"`, `"time-asc"`, `"magnitude"`,
            `"magnitude-asc"`.
        catalog: Restrict to a named catalog.
        contributor: Restrict to a named contributor.

    Returns:
        Raw QuakeML 1.2 document bytes.

    Raises:
        ValueError: If `minradius`/`maxradius` is given without both
            `latitude` and `longitude`.
        urllib3.exceptions.ResponseError: If the event web service returns
            an HTTP error, including a 404 when no event matches.

    Examples:
        <!-- skip: start if(not run_real_web_requests) -->
        ```python
        >>> import pandas as pd
        >>> from pathlib import Path
        >>> from pysmo.tools.web import fetch_quakeml
        >>> xml = fetch_quakeml(
        ...     starttime=pd.Timestamp("2010-02-27T00:00:00Z"),
        ...     endtime=pd.Timestamp("2010-02-28T00:00:00Z"),
        ...     minmagnitude=8.0,
        ... )
        >>> _ = Path("maule.quakeml").write_bytes(xml)
        >>>
        ```
        <!-- skip: end -->
    """
    _check_radial_search(
        latitude=latitude,
        longitude=longitude,
        minradius=minradius,
        maxradius=maxradius,
    )
    params: dict[str, Any] = {"format": "xml", "nodata": "404"}
    params["starttime"] = _isoformat_or_none(starttime)
    params["endtime"] = _isoformat_or_none(endtime)
    params["updatedafter"] = _isoformat_or_none(updatedafter)
    params.update(
        {
            "minlatitude": minlatitude,
            "maxlatitude": maxlatitude,
            "minlongitude": minlongitude,
            "maxlongitude": maxlongitude,
            "latitude": latitude,
            "longitude": longitude,
            "minradius": minradius,
            "maxradius": maxradius,
            "mindepth": mindepth_km,
            "maxdepth": maxdepth_km,
            "minmagnitude": minmagnitude,
            "maxmagnitude": maxmagnitude,
            "magnitudetype": magnitudetype,
            "eventtype": eventtype,
            "eventid": eventid,
            "limit": limit,
            "offset": offset,
            "orderby": orderby,
            "catalog": catalog,
            "contributor": contributor,
        }
    )
    return http_get(
        _ServiceDefaults.event_url,
        {name: value for name, value in params.items() if value is not None},
        timeout_seconds=_ServiceDefaults.timeout_seconds,
        request_retries=_ServiceDefaults.request_retries,
        retry_delay_seconds=_ServiceDefaults.retry_delay_seconds,
    )


def fetch_station_inventory(
    *,
    network_code: str,
    station_code: str = "*",
    location_code: str = "*",
    channel_code: str,
    starttime: pd.Timestamp | None = None,
    endtime: pd.Timestamp | None = None,
    updatedafter: pd.Timestamp | None = None,
    minlatitude: float | None = None,
    maxlatitude: float | None = None,
    minlongitude: float | None = None,
    maxlongitude: float | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    minradius: float | None = None,
    maxradius: float | None = None,
    includerestricted: bool | None = None,
    matchtimeseries: bool | None = None,
) -> bytes:
    """Fetch raw FDSN StationXML inventory bytes from EarthScope's fdsnws-station.

    A bulk, query-style counterpart to
    [`fetch_stationxml`][pysmo.tools.web.fetch_stationxml] (which is
    single-station and `level=response`). Returns a `level=channel`
    document covering every `<Channel>` epoch matching the query; parse it
    with [`StationXML.all_from_bytes`][pysmo.classes.StationXML.all_from_bytes]
    and narrow in memory (the results carry no `response`).

    `network_code` and `channel_code` are required (a query without them
    attempts to download the entire global inventory); `station_code` and
    `location_code` default to the FDSN "any" wildcard. Selection strings are
    sent verbatim, so the service's native comma-lists and `*` / `?`
    wildcards work (`network_code="IU,II"`, `channel_code="BH?"`).

    Args:
        network_code: Network code(s); comma-list and `*` / `?` wildcards
            allowed.
        station_code: Station code(s), defaulting to all.
        location_code: SEED location code(s), defaulting to all.
        channel_code: Channel code(s); comma-list and wildcards allowed.
        starttime: Keep metadata epochs intersecting at or after this time
            (UTC). Does not collapse to one epoch per channel.
        endtime: Keep metadata epochs intersecting at or before this time (UTC).
        updatedafter: Keep metadata modified after this time (UTC).
        minlatitude: Southern edge of a bounding box, in degrees.
        maxlatitude: Northern edge of a bounding box, in degrees.
        minlongitude: Western edge of a bounding box, in degrees.
        maxlongitude: Eastern edge of a bounding box, in degrees.
        latitude: Centre latitude for a radial search, in degrees.
        longitude: Centre longitude for a radial search, in degrees.
        minradius: Inner radius for a radial search, in degrees.
        maxradius: Outer radius for a radial search, in degrees.
        includerestricted: Include metadata for restricted stations
            (service default is `True`).
        matchtimeseries: Limit to metadata with recoverable timeseries data
            (service default is `False`; data-centre-dependent, can be slow).

    Returns:
        Raw StationXML document bytes.

    Raises:
        ValueError: If `minradius`/`maxradius` is given without both
            `latitude` and `longitude`.
        urllib3.exceptions.ResponseError: If the station web service returns
            an HTTP error, including a 404 when nothing matches.

    Examples:
        <!-- skip: start if(not run_real_web_requests) -->
        ```python
        >>> from pathlib import Path
        >>> from pysmo.tools.web import fetch_station_inventory
        >>> xml = fetch_station_inventory(
        ...     network_code="IU", station_code="ANMO", channel_code="BHZ"
        ... )
        >>> _ = Path("iu_anmo.xml").write_bytes(xml)
        >>>
        ```
        <!-- skip: end -->
    """
    _check_radial_search(
        latitude=latitude,
        longitude=longitude,
        minradius=minradius,
        maxradius=maxradius,
    )
    params: dict[str, Any] = {
        "format": "xml",
        "nodata": "404",
        "level": "channel",
        "net": network_code,
        "sta": station_code,
        "loc": location_code,
        "cha": channel_code,
    }
    params["starttime"] = _isoformat_or_none(starttime)
    params["endtime"] = _isoformat_or_none(endtime)
    params["updatedafter"] = _isoformat_or_none(updatedafter)
    params.update(
        {
            "minlatitude": minlatitude,
            "maxlatitude": maxlatitude,
            "minlongitude": minlongitude,
            "maxlongitude": maxlongitude,
            "latitude": latitude,
            "longitude": longitude,
            "minradius": minradius,
            "maxradius": maxradius,
        }
    )
    for name, value in (
        ("includerestricted", includerestricted),
        ("matchtimeseries", matchtimeseries),
    ):
        if value is not None:
            params[name] = "true" if value else "false"
    return http_get(
        _ServiceDefaults.station_url,
        {name: value for name, value in params.items() if value is not None},
        timeout_seconds=_ServiceDefaults.timeout_seconds,
        request_retries=_ServiceDefaults.request_retries,
        retry_delay_seconds=_ServiceDefaults.retry_delay_seconds,
    )
