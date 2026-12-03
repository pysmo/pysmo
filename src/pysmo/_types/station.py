from __future__ import annotations

from typing import Protocol, Self

from attrs import Attribute, converters, define, field, setters, validators

from pysmo.lib.converters import to_longitude
from pysmo.lib.validators import is_latitude, is_longitude

from .location import Location

__all__ = [
    "Channel",
    "ChannelCode",
    "MiniChannel",
    "MiniChannelCode",
    "MiniSensor",
    "MiniSensorCode",
    "MiniStation",
    "MiniStationCode",
    "Sensor",
    "SensorCode",
    "Station",
    "StationCode",
    "channel_key",
    "instrument_key",
    "sensor_key",
    "station_key",
]

# --8<-- [start:station-protocol]


class StationCode(Protocol):
    """Protocol class to define the `StationCode` type.

    The codes that identify a seismic station, independent of its location.
    The codes of all code types are read-only, so implementations may derive
    them from other values.

    Two objects describe the same station when their
    [`station_key`][pysmo.station_key]s are equal. Implementations may hold
    codes as a file writes them (padded, or `"--"` for an empty location
    code), so codes and objects are not compared with `==`.
    """

    @property
    def network(self) -> str:
        """Network code, e.g. `IU`."""
        ...

    @property
    def name(self) -> str:
        """Station name, e.g. `ANMO`."""
        ...


class Station(Location, StationCode, Protocol):
    """Protocol class to define the `Station` type.

    A seismic station: the codes from [`StationCode`][pysmo.StationCode], a
    nominal [`Location`][pysmo.Location], and an optional elevation. The
    sensors of a station may lie elsewhere.
    """

    elevation: float | None
    """Station elevation in metres."""


# --8<-- [end:station-protocol]

# --8<-- [start:sensor-protocol]


class SensorCode(Protocol):
    """Protocol class to define the `SensorCode` type.

    The codes that identify a sensor: a location code and the station it
    belongs to. Two objects describe the same sensor when their
    [`sensor_key`][pysmo.sensor_key]s are equal.
    """

    @property
    def location(self) -> str:
        """Location code, e.g. `00`.

        It distinguishes the sensors of one station and may be empty.
        """
        ...

    @property
    def station(self) -> StationCode:
        """Codes of the station the sensor belongs to."""
        ...


class Sensor(Location, SensorCode, Protocol):
    """Protocol class to define the `Sensor` type.

    A sensor of a [`Station`][pysmo.Station], with its own
    [`Location`][pysmo.Location], elevation, and depth. These may differ from
    the station's, for example for a sensor in a borehole or vault. Equal
    values on a sensor and its station mean that the two are at the same
    place, not that the sensor's values are taken from the station.
    """

    @property
    def station(self) -> Station:
        """Station the sensor belongs to."""
        ...

    elevation: float | None
    """Elevation in metres."""

    depth: float | None
    """Depth below the local ground surface in metres, positive downwards."""


# --8<-- [end:sensor-protocol]

# --8<-- [start:channel-protocol]


class ChannelCode(Protocol):
    """Protocol class to define the `ChannelCode` type.

    The codes that identify a channel: a channel code and the sensor it
    belongs to. Two objects describe the same channel when their
    [`channel_key`][pysmo.channel_key]s are equal.
    """

    @property
    def channel(self) -> str:
        """Channel code, e.g. `BHZ`.

        A SEED channel code has three characters: band, instrument, and
        component.
        """
        ...

    @property
    def sensor(self) -> SensorCode:
        """Codes of the sensor the channel belongs to."""
        ...


class Channel(ChannelCode, Protocol):
    """Protocol class to define the `Channel` type.

    A channel of a [`Sensor`][pysmo.Sensor].

    `Channel` differs from [`ChannelCode`][pysmo.ChannelCode] only in the type
    of `sensor`, so only a type checker can tell the two apart. At runtime, a
    channel's sensor has a location if `hasattr(channel.sensor, "latitude")`.
    """

    @property
    def sensor(self) -> Sensor:
        """Sensor the channel belongs to."""
        ...


# --8<-- [end:channel-protocol]


def _location_code(code: str) -> str:
    code = code.strip()
    return "" if code == "--" else code


def station_key(station: StationCode) -> tuple[str, str]:
    """Return the normalised codes that identify a station.

    Surrounding whitespace is stripped from each code, and case is kept. Two
    objects describe the same station when their keys are equal, so compare
    keys, not the objects or their codes.

    Args:
        station: Station to identify.

    Returns:
        The network code and station name.

    Examples:
        ```python
        >>> from pysmo import MiniStationCode, station_key
        >>> station_key(MiniStationCode(network="IU", name="ANMO"))
        ('IU', 'ANMO')
        >>>
        ```
    """
    return station.network.strip(), station.name.strip()


def sensor_key(sensor: SensorCode) -> tuple[str, str, str]:
    """Return the normalised codes that identify a sensor.

    The codes are normalised as in [`station_key`][pysmo.station_key]. In
    addition, a location code of `"--"` becomes `""`, as does a blank one. Two
    objects describe the same sensor when their keys are equal.

    Args:
        sensor: Sensor to identify.

    Returns:
        The [`station_key`][pysmo.station_key] followed by the location code.

    Examples:
        ```python
        >>> from pysmo import MiniChannelCode, sensor_key
        >>> channel = MiniChannelCode.from_codes(
        ...     network="IU", name="ANMO", location="--", channel="BHZ"
        ... )
        >>> sensor_key(channel.sensor)
        ('IU', 'ANMO', '')
        >>>
        ```
    """
    network, name = station_key(sensor.station)
    return network, name, _location_code(sensor.location)


def channel_key(channel: ChannelCode) -> tuple[str, str, str, str]:
    """Return the normalised codes that identify a channel.

    The codes are normalised as in [`sensor_key`][pysmo.sensor_key]. Two
    objects describe the same channel when their keys are equal.

    Args:
        channel: Channel to identify.

    Returns:
        The [`sensor_key`][pysmo.sensor_key] followed by the channel code.

    Examples:
        ```python
        >>> from pysmo import MiniChannelCode, channel_key
        >>> channel = MiniChannelCode.from_codes(
        ...     network="IU", name="ANMO", location="00", channel="BHZ"
        ... )
        >>> channel_key(channel)
        ('IU', 'ANMO', '00', 'BHZ')
        >>>
        ```
    """
    network, name, location = sensor_key(channel.sensor)
    return network, name, location, channel.channel.strip()


def instrument_key(channel: ChannelCode) -> tuple[str, str, str, str]:
    """Return the normalised codes that identify the instrument of a channel.

    An instrument is identified by its sensor and the first two characters
    (band and instrument) of a SEED channel code. Channels of one instrument
    differ only in their component, so their instrument keys are equal. The
    rule is SEED's, so channel codes of other lengths are refused. The codes
    are normalised as in [`channel_key`][pysmo.channel_key].

    Args:
        channel: Channel whose instrument to identify.

    Returns:
        The [`sensor_key`][pysmo.sensor_key] followed by the band and
            instrument code.

    Raises:
        ValueError: If the channel code does not have three characters after
            surrounding whitespace is stripped.

    Examples:
        ```python
        >>> from pysmo import MiniChannelCode, instrument_key
        >>> east, north = (
        ...     MiniChannelCode.from_codes(
        ...         network="IU", name="ANMO", location="00", channel=code
        ...     )
        ...     for code in ("BHE", "BHN")
        ... )
        >>> instrument_key(east) == instrument_key(north)
        True
        >>> instrument_key(east)
        ('IU', 'ANMO', '00', 'BH')
        >>>
        ```
    """
    network, name, location, code = channel_key(channel)
    if len(code) != 3:
        raise ValueError(
            f"Channel code {code!r} does not have three characters, so it has "
            + "no instrument."
        )
    return network, name, location, code[:2]


def _no_surrounding_whitespace(
    instance: object, attribute: Attribute[str], value: str
) -> None:
    if value != value.strip():
        raise ValueError(
            f"{attribute.name} must not have surrounding whitespace: {value!r}."
        )


# Minimal code validation, shared by all Mini classes in this module.
_code = validators.and_(
    validators.instance_of(str), _no_surrounding_whitespace, validators.min_len(1)
)
_location_code_validator = validators.and_(
    validators.instance_of(str), _no_surrounding_whitespace
)

_CODE_FIELD = {"code": True}
"""attrs field metadata marking a code, which `clone_to_mini` strips."""


@define(kw_only=True)
class MiniStationCode:
    """Minimal implementation of the `StationCode` type.

    See [`StationCode`][pysmo.StationCode].

    Examples:
        ```python
        >>> from pysmo import MiniStationCode
        >>> code = MiniStationCode(network="IU", name="ANMO")
        >>>
        ```
    """

    network: str = field(
        validator=_code, on_setattr=setters.validate, metadata=_CODE_FIELD
    )
    """Network code."""

    name: str = field(
        validator=_code, on_setattr=setters.validate, metadata=_CODE_FIELD
    )
    """Station name."""


@define(kw_only=True)
class MiniSensorCode:
    """Minimal implementation of the `SensorCode` type.

    See [`SensorCode`][pysmo.SensorCode].

    Examples:
        ```python
        >>> from pysmo import MiniSensorCode, MiniStationCode
        >>> station = MiniStationCode(network="IU", name="ANMO")
        >>> code = MiniSensorCode(location="00", station=station)
        >>>
        ```
    """

    location: str = field(
        default="",
        validator=_location_code_validator,
        on_setattr=setters.validate,
        metadata=_CODE_FIELD,
    )
    """Location code."""

    station: MiniStationCode = field(
        validator=validators.instance_of(MiniStationCode),
        on_setattr=setters.validate,
    )
    """Codes of the station the sensor belongs to."""


@define(kw_only=True)
class MiniChannelCode:
    """Minimal implementation of the `ChannelCode` type.

    See [`ChannelCode`][pysmo.ChannelCode].

    Examples:
        ```python
        >>> from pysmo import MiniChannelCode
        >>> code = MiniChannelCode.from_codes(
        ...     network="IU", name="ANMO", location="00", channel="BHZ"
        ... )
        >>> code.sensor.station.name
        'ANMO'
        >>>
        ```
    """

    channel: str = field(
        validator=_code, on_setattr=setters.validate, metadata=_CODE_FIELD
    )
    """Channel code."""

    sensor: MiniSensorCode = field(
        validator=validators.instance_of(MiniSensorCode),
        on_setattr=setters.validate,
    )
    """Codes of the sensor the channel belongs to."""

    @classmethod
    def from_codes(
        cls, *, network: str, name: str, location: str, channel: str
    ) -> Self:
        """Create a channel code together with its sensor and station codes.

        Args:
            network: Network code.
            name: Station name.
            location: Location code.
            channel: Channel code.

        Returns:
            A channel code whose sensor and station codes are new objects.
        """
        station = MiniStationCode(network=network, name=name)
        sensor = MiniSensorCode(location=location, station=station)
        return cls(channel=channel, sensor=sensor)


@define(kw_only=True)
class MiniStation:
    """Minimal implementation of the `Station` type.

    See [`Station`][pysmo.Station].

    Examples:
        ```python
        >>> from pysmo import MiniStation
        >>> station = MiniStation(
        ...     network="BL",
        ...     name="CACB",
        ...     latitude=-21.680301,
        ...     longitude=-46.732601,
        ... )
        >>>
        ```
    """

    network: str = field(
        validator=_code, on_setattr=setters.validate, metadata=_CODE_FIELD
    )
    """Network code."""

    name: str = field(
        validator=_code, on_setattr=setters.validate, metadata=_CODE_FIELD
    )
    """Station name."""

    latitude: float = field(
        converter=float,
        validator=is_latitude,
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Station latitude from -90 to 90 degrees."""

    longitude: float = field(
        converter=to_longitude,
        validator=is_longitude,
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Station longitude from -180 to 180 degrees (-180 is stored as +180)."""

    elevation: float | None = field(
        default=None,
        converter=converters.optional(float),
        validator=validators.optional(validators.instance_of(float)),
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Station elevation in metres."""


@define(kw_only=True)
class MiniSensor:
    """Minimal implementation of the `Sensor` type.

    See [`Sensor`][pysmo.Sensor].

    Examples:
        ```python
        >>> from pysmo import MiniSensor, MiniStation
        >>> station = MiniStation(
        ...     network="IU", name="ANMO", latitude=34.9459, longitude=-106.4572
        ... )
        >>> sensor = MiniSensor(
        ...     location="00",
        ...     station=station,
        ...     latitude=34.9461,
        ...     longitude=-106.4570,
        ...     depth=100.0,
        ... )
        >>>
        ```
    """

    location: str = field(
        default="",
        validator=_location_code_validator,
        on_setattr=setters.validate,
        metadata=_CODE_FIELD,
    )
    """Location code."""

    station: MiniStation = field(
        validator=validators.instance_of(MiniStation),
        on_setattr=setters.validate,
    )
    """Station the sensor belongs to."""

    latitude: float = field(
        converter=float,
        validator=is_latitude,
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Sensor latitude from -90 to 90 degrees."""

    longitude: float = field(
        converter=to_longitude,
        validator=is_longitude,
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Sensor longitude from -180 to 180 degrees (-180 is stored as +180)."""

    elevation: float | None = field(
        default=None,
        converter=converters.optional(float),
        validator=validators.optional(validators.instance_of(float)),
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Sensor elevation in metres."""

    depth: float | None = field(
        default=None,
        converter=converters.optional(float),
        validator=validators.optional(validators.instance_of(float)),
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Depth below the local ground surface in metres, positive downwards."""


@define(kw_only=True)
class MiniChannel:
    """Minimal implementation of the `Channel` type.

    See [`Channel`][pysmo.Channel].

    Examples:
        ```python
        >>> from pysmo import MiniChannel
        >>> channel = MiniChannel.from_codes(
        ...     network="IU",
        ...     name="ANMO",
        ...     location="00",
        ...     channel="BHZ",
        ...     latitude=34.9459,
        ...     longitude=-106.4572,
        ...     elevation=1820.0,
        ... )
        >>> channel.sensor.station.name
        'ANMO'
        >>>
        ```
    """

    channel: str = field(
        validator=_code, on_setattr=setters.validate, metadata=_CODE_FIELD
    )
    """Channel code."""

    sensor: MiniSensor = field(
        validator=validators.instance_of(MiniSensor), on_setattr=setters.validate
    )
    """Sensor the channel belongs to."""

    @classmethod
    def from_codes(
        cls,
        *,
        network: str,
        name: str,
        location: str,
        channel: str,
        latitude: float,
        longitude: float,
        elevation: float | None = None,
    ) -> Self:
        """Create a channel together with its sensor and station.

        The station and the sensor are given the same latitude, longitude,
        and elevation. Each stores its own copy, so changing the station's
        afterwards leaves the sensor's unchanged.

        Args:
            network: Network code.
            name: Station name.
            location: Location code.
            channel: Channel code.
            latitude: Latitude of station and sensor in degrees.
            longitude: Longitude of station and sensor in degrees.
            elevation: Elevation of station and sensor in metres.

        Returns:
            A channel whose sensor and station are new objects.
        """
        station = MiniStation(
            network=network,
            name=name,
            latitude=latitude,
            longitude=longitude,
            elevation=elevation,
        )
        sensor = MiniSensor(
            location=location,
            station=station,
            latitude=latitude,
            longitude=longitude,
            elevation=elevation,
        )
        return cls(channel=channel, sensor=sensor)
