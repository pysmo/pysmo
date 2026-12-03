"""FDSN StationXML import class compatible with pysmo types."""

import warnings
from collections import defaultdict
from collections.abc import Iterable
from typing import Self

import pandas as pd
from attrs import converters, define, field, validators

from pysmo import (
    ChannelCode,
    MiniResponseStage,
    MiniStagedResponse,
    Sensor,
    channel_key,
)
from pysmo.exceptions import MissingValueError
from pysmo.lib.converters import to_azimuth, to_longitude, to_utc_timestamp
from pysmo.lib.io._stationxml import _RawStationEpoch, parse_stationxml
from pysmo.lib.protocols import satisfies_protocol
from pysmo.lib.validators import is_azimuth, is_dip, is_latitude, is_longitude
from pysmo.tools.web import fetch_stationxml

__all__ = ["StationXML", "resolve_epochs"]


def _matching_epochs(
    epochs: list[_RawStationEpoch],
    time: pd.Timestamp | None,
    *,
    network: str | None = None,
    station: str | None = None,
    location: str | None = None,
    channel: str | None = None,
) -> list[_RawStationEpoch]:
    if network is not None:
        epochs = [epoch for epoch in epochs if epoch.network == network]
    if station is not None:
        epochs = [epoch for epoch in epochs if epoch.station == station]
    if location is not None:
        epochs = [epoch for epoch in epochs if epoch.location == location]
    if channel is not None:
        epochs = [epoch for epoch in epochs if epoch.channel == channel]
    if time is not None:
        time = to_utc_timestamp(time)
        return [
            epoch
            for epoch in epochs
            if epoch.start_date <= time
            and (epoch.end_date is None or time < epoch.end_date)
        ]
    return [epoch for epoch in epochs if epoch.end_date is None]


@define(kw_only=True)
class _StationXMLStation:
    """A `Station` read from StationXML, with its codes as the document gives them."""

    network: str = field(validator=validators.instance_of(str))
    name: str = field(validator=validators.instance_of(str))
    latitude: float = field(converter=float, validator=is_latitude)
    longitude: float = field(converter=to_longitude, validator=is_longitude)
    elevation: float | None = field(default=None, converter=converters.optional(float))


@define(kw_only=True)
class _StationXMLSensor:
    """A `Sensor` read from StationXML, with its codes as the document gives them."""

    location: str = field(validator=validators.instance_of(str))
    station: _StationXMLStation
    latitude: float = field(converter=float, validator=is_latitude)
    longitude: float = field(converter=to_longitude, validator=is_longitude)
    elevation: float | None = field(default=None, converter=converters.optional(float))
    depth: float | None = field(default=None, converter=converters.optional(float))


@define(kw_only=True)
class StationXML:
    r"""Import class for FDSN StationXML station metadata.

    Reads one `<Channel>` epoch from a
    [FDSN StationXML](http://www.fdsn.org/xml/station/) document and exposes
    it as a [`Channel`][pysmo.Channel]- and
    [`Orientation`][pysmo.Orientation]-compatible object: the channel code,
    its [`sensor`][pysmo.classes.StationXML.sensor] and station, the channel
    orientation, the epoch's validity window, and (when the document was
    fetched at `level=response`) the instrument
    [`response`][pysmo.classes.StationXML.response].

    The sensor takes the channel's location, elevation, and depth. The
    station takes the station's location and elevation, or the channel's
    location where the station has none.

    A document commonly covers a channel's full history, i.e. several
    epochs. [`from_bytes`][pysmo.classes.StationXML.from_bytes] narrows to
    one (matching a time, or the currently-open one);
    [`all_from_bytes`][pysmo.classes.StationXML.all_from_bytes] returns every
    epoch found. Accessing
    [`response`][pysmo.classes.StationXML.response] raises for an epoch
    parsed from a `level=channel` / `level=station` document (e.g. a bulk
    inventory fetched with
    [`pysmo.tools.web.fetch_station_inventory`][]); guard it with
    [`has_response`][pysmo.classes.StationXML.has_response].
    [`fetch`][pysmo.classes.StationXML.fetch] always populates it.

    Examples:
        ??? quote "example_stationxml.xml"
            ```xml
            --8<-- "docs/snippets/xml/example_stationxml.xml"
            ```

        ```python
        >>> from pathlib import Path
        >>> from pysmo.classes import StationXML
        >>> from pysmo import channel_key
        >>> epoch = StationXML.from_bytes(Path("example_stationxml.xml").read_bytes())
        >>> channel_key(epoch)
        ('IU', 'ANMO', '00', 'BHZ')
        >>> epoch.response.input_units
        'm/s'
        >>>
        ```
    """

    channel: str = field(validator=validators.instance_of(str))
    """Channel code (empty for a `level=station` epoch)."""

    sensor: Sensor = field(validator=satisfies_protocol(Sensor))
    """Sensor the channel belongs to.

    For an epoch read from a document, the sensor and its station hold the
    codes exactly as the document gives them.
    """

    start_date: pd.Timestamp = field(converter=to_utc_timestamp)
    """Start of this metadata epoch."""

    end_date: pd.Timestamp | None = field(
        default=None, converter=converters.optional(to_utc_timestamp)
    )
    """End of this metadata epoch, or `None` if still open."""

    _azimuth: float | None = field(
        default=None,
        alias="azimuth",
        converter=converters.optional(to_azimuth),
        validator=validators.optional(is_azimuth),
    )
    """Backing store for [`azimuth`][pysmo.classes.StationXML.azimuth];
    `None` when the source document carried no `<Azimuth>`."""

    _dip: float | None = field(
        default=None,
        alias="dip",
        converter=converters.optional(float),
        validator=validators.optional(is_dip),
    )
    """Backing store for [`dip`][pysmo.classes.StationXML.dip]; `None` when
    the source document carried no `<Dip>`."""

    _response: MiniStagedResponse | None = field(
        default=None,
        alias="response",
        repr=lambda value: "None" if value is None else "<MiniStagedResponse>",
    )
    """Backing store for [`response`][pysmo.classes.StationXML.response];
    `None` when the source document carried no `<Response>`."""

    @property
    def azimuth(self) -> float:
        """Channel azimuth in degrees clockwise from north, in [0, 360).

        Raises:
            MissingValueError: If the channel has no `<Azimuth>`, as for an
                epoch parsed from a `level=station` document.
        """
        if self._azimuth is None:
            raise MissingValueError(f"{self._nslc} has no <Azimuth>.")
        return self._azimuth

    @azimuth.setter
    def azimuth(self, value: float) -> None:
        self._azimuth = value

    @property
    def dip(self) -> float:
        """Channel dip in degrees down from horizontal, from -90 to 90.

        Raises:
            MissingValueError: If the channel has no `<Dip>`, as for an epoch
                parsed from a `level=station` document.
        """
        if self._dip is None:
            raise MissingValueError(f"{self._nslc} has no <Dip>.")
        return self._dip

    @dip.setter
    def dip(self, value: float) -> None:
        self._dip = value

    @property
    def network(self) -> str:
        """Network code of the station (read-only)."""
        return self.sensor.station.network

    @property
    def name(self) -> str:
        """Station name (read-only)."""
        return self.sensor.station.name

    @property
    def location(self) -> str:
        """Location code of the sensor (read-only)."""
        return self.sensor.location

    @property
    def _nslc(self) -> str:
        return ".".join(channel_key(self))

    @property
    def has_response(self) -> bool:
        """Whether this epoch carries an instrument response.

        Guard [`response`][pysmo.classes.StationXML.response] with this when
        an epoch might have come from a `level=channel` / `level=station`
        document (e.g. a bulk inventory).
        """
        return self._response is not None

    @property
    def response(self) -> MiniStagedResponse:
        """This epoch's instrument response.

        Satisfies [`Response`][pysmo.Response] and
        [`StagedResponse`][pysmo.StagedResponse] (`stages` is empty for a
        document with no digital decimation stages).

        Raises:
            MissingValueError: If this epoch was parsed from a document with
                no `<Response>`. Check
                [`has_response`][pysmo.classes.StationXML.has_response]
                first, or fetch at `level=response`
                ([`StationXML.fetch`][pysmo.classes.StationXML.fetch]).
        """
        if self._response is None:
            raise MissingValueError(
                f"{self._nslc} was "
                + "parsed from a document with no <Response>; fetch it at "
                + "level=response."
            )
        return self._response

    @classmethod
    def from_bytes(
        cls,
        xml: bytes,
        *,
        time: pd.Timestamp | None = None,
        network: str | None = None,
        station: str | None = None,
        location: str | None = None,
        channel: str | None = None,
        strict: bool = True,
    ) -> Self:
        """Create a new instance from a StationXML document, selecting one epoch.

        A document is not guaranteed to cover a single channel: a bulk or
        wildcard query can cover several networks and stations, each with
        every location/channel combination and its own epoch history.
        `network`/`station`/`location`/`channel` narrow to one before `time`
        is applied; without them, a document covering more than one raises
        the same "more than one epoch" error as an ambiguous `time`.

        Args:
            xml: Raw StationXML document bytes.
            time: Timestamp used to select the epoch. If `None`, the
                currently-open epoch (no end date) is selected.
            network: Network code to narrow to, if `xml` covers more than one.
            station: Station code to narrow to, if `xml` covers more than one.
            location: Location code to narrow to, if `xml` covers more than one.
            channel: Channel code to narrow to, if `xml` covers more than one.
            strict: If `True` (default), any unrepresentable epoch in `xml`
                fails the call. If `False`, such epochs are skipped (with a
                `UserWarning`) before narrowing, so a bad *other* epoch
                doesn't block selecting the one asked for.

        Returns:
            A new StationXML instance for the epoch active at `time` (or
            currently open, if `time` is `None`).

        Raises:
            ValueError: If, after narrowing, zero or more than one epoch
                matches `time` (or "currently open", if `time` is `None`).

        Tip: See Also
            [`StationXML.all_from_bytes`][pysmo.classes.StationXML.all_from_bytes]:
            Parse every epoch in the document without narrowing to one.
        """
        matches = _matching_epochs(
            parse_stationxml(xml, strict=strict),
            time,
            network=network,
            station=station,
            location=location,
            channel=channel,
        )
        if len(matches) != 1:
            raise ValueError(
                "Expected exactly one epoch in the given StationXML at "
                + f"{'the currently open epoch' if time is None else time}"
                + f"{f', network {network!r}' if network is not None else ''}"
                + f"{f', station {station!r}' if station is not None else ''}"
                + f"{f', location {location!r}' if location is not None else ''}"
                + f"{f', channel {channel!r}' if channel is not None else ''}, "
                + f"found {len(matches)}."
            )
        return cls._from_raw(matches[0])

    @classmethod
    def all_from_bytes(cls, xml: bytes, *, strict: bool = True) -> list[Self]:
        """Create one instance per `<Channel>` epoch in a StationXML document.

        Unlike [`from_bytes`][pysmo.classes.StationXML.from_bytes], this does
        not narrow: a document covering a channel's full history returns
        several, each with its own codes, `start_date`, and `end_date`.

        Args:
            xml: Raw StationXML document bytes.
            strict: If `True` (default), a single unrepresentable epoch
                fails the whole parse. If `False`, unrepresentable epochs
                are skipped and a `UserWarning` reports how many — useful
                for a bulk `level=response` inventory where one channel's
                unsupported response encoding should not discard the rest.

        Returns:
            One StationXML instance per representable epoch, in document order.
        """
        return cls._instances_from_raw(
            parse_stationxml(xml, strict=strict), strict=strict
        )

    @classmethod
    def _instances_from_raw(
        cls, raws: list[_RawStationEpoch], *, strict: bool
    ) -> list[Self]:
        """Build instances from parsed epochs, applying the strictness boundary.

        `parse_stationxml` skips XML that will not parse; this skips an epoch
        that parses but fails `StationXML` or nested-response validation (an
        out-of-range coordinate, a zero sensitivity, an invalid digital stage).
        """
        instances: list[Self] = []
        skipped: list[str] = []
        for raw in raws:
            try:
                instances.append(cls._from_raw(raw))
            except (ValueError, TypeError) as error:
                if strict:
                    raise
                skipped.append(
                    f"{raw.network}.{raw.station}.{raw.location}.{raw.channel} "
                    + f"@ {raw.start_date} ({error})"
                )
        if skipped:
            warnings.warn(
                f"Skipped {len(skipped)} unrepresentable StationXML epoch(s); "
                + f"first: {skipped[0]}",
                UserWarning,
                stacklevel=3,
            )
        return instances

    @classmethod
    def fetch(cls, *, channel: ChannelCode, time: pd.Timestamp | None = None) -> Self:
        """Fetch one channel's response epoch from EarthScope's FDSN station service.

        Fetches the full response history for the channel in one
        `level=response` request and narrows client-side to the epoch active
        at `time` (or the currently-open one). To fetch once and interpret
        later, use [`pysmo.tools.web.fetch_stationxml`][] with
        [`from_bytes`][pysmo.classes.StationXML.from_bytes] /
        [`all_from_bytes`][pysmo.classes.StationXML.all_from_bytes].

        Args:
            channel: Codes of the channel to request.
            time: Timestamp used to select the epoch. If `None`, the
                currently-open epoch is selected.

        Returns:
            A new StationXML instance with `response` populated.

        Raises:
            ValueError: If zero or more than one epoch matches `time`, or if
                the fetched document carries no `<Response>`.
            urllib3.exceptions.ResponseError: If the station web service
                returns an HTTP error.

        Examples:
            <!-- skip: start if(not run_real_web_requests) -->
            ```python
            >>> from pysmo import MiniChannelCode
            >>> from pysmo.classes import StationXML
            >>> channel = MiniChannelCode.from_codes(
            ...     network="IU", name="ANMO", location="00", channel="BHZ"
            ... )
            >>> epoch = StationXML.fetch(channel=channel)
            >>> epoch.has_response
            True
            >>>
            ```
            <!-- skip: end -->
        """
        epoch = cls.from_bytes(fetch_stationxml(channel=channel), time=time)
        if not epoch.has_response:
            raise ValueError(
                "fetched StationXML at level=response but it carried no "
                + "<Response> element."
            )
        return epoch

    @classmethod
    def _from_raw(cls, raw: _RawStationEpoch) -> Self:
        response = None
        if raw.response is not None:
            response = MiniStagedResponse(
                poles=raw.response.poles,
                zeros=raw.response.zeros,
                overall_sensitivity=(
                    raw.response.normalization_factor * raw.response.sensitivity_value
                ),
                reference_sensitivity=raw.response.sensitivity_value,
                input_units=raw.response.sensitivity_input_units,
                stages=[
                    MiniResponseStage(
                        input_sample_rate=stage.input_sample_rate,
                        decimation_factor=stage.decimation_factor,
                        numerator=stage.numerator,
                        denominator=stage.denominator,
                        correction=stage.correction,
                    )
                    for stage in raw.response.digital_stages
                ],
            )
        station = _StationXMLStation(
            network=raw.network,
            name=raw.station,
            latitude=raw.station_latitude,
            longitude=raw.station_longitude,
            elevation=raw.station_elevation,
        )
        sensor = _StationXMLSensor(
            location=raw.location,
            station=station,
            latitude=raw.latitude,
            longitude=raw.longitude,
            elevation=raw.elevation,
            depth=raw.depth,
        )
        return cls(
            channel=raw.channel,
            sensor=sensor,
            azimuth=raw.azimuth,
            dip=raw.dip,
            start_date=raw.start_date,
            end_date=raw.end_date,
            response=response,
        )


def resolve_epochs(
    epochs: Iterable[StationXML], time: pd.Timestamp
) -> list[StationXML]:
    """Collapse channel epochs to the one per channel valid at a given time.

    Groups `epochs` by [`channel_key`][pysmo.channel_key] and, within each
    group, keeps the single epoch whose `[start_date, end_date)` window
    covers `time` (an epoch with no `end_date` is still open and covers any
    time at or after its `start_date`). A channel with no covering epoch was
    not recording then, and is dropped.

    Args:
        epochs: Channel epochs, e.g. from
            [`StationXML.all_from_bytes`][pysmo.classes.StationXML.all_from_bytes].
        time: The time each channel's metadata is resolved at (UTC).

    Returns:
        One `StationXML` per channel that has a covering epoch, in first-seen
        order.

    Raises:
        ValueError: If a channel has more than one epoch covering `time`
            (overlapping validity windows, i.e. an invalid inventory).
    """
    time = to_utc_timestamp(time)
    grouped: dict[tuple[str, str, str, str], list[StationXML]] = defaultdict(list)
    for epoch in epochs:
        grouped[channel_key(epoch)].append(epoch)

    resolved: list[StationXML] = []
    for key, group in grouped.items():
        covering = [
            epoch
            for epoch in group
            if epoch.start_date <= time
            and (epoch.end_date is None or time < epoch.end_date)
        ]
        if not covering:
            continue
        if len(covering) > 1:
            raise ValueError(
                f"{'.'.join(key)} has {len(covering)} epochs covering {time}."
            )
        resolved.append(covering[0])
    return resolved
