from __future__ import annotations

from typing import Protocol

from attrs import (
    Attribute,
    converters,
    define,
    field,
    resolve_types,
    setters,
    validators,
)

from pysmo.lib.converters import to_longitude
from pysmo.lib.identities import SensorIdentity, StationIdentity
from pysmo.lib.validators import is_latitude, is_longitude

from .location import Location

__all__ = ["MiniSensor", "MiniStation", "Sensor", "Station"]

# --8<-- [start:station-protocol]


class Station(Location, Protocol):
    """Protocol class to define the `Station` type.

    A seismic station: its [`identity`][pysmo.Station.identity], a nominal
    [`Location`][pysmo.Location], and an optional elevation. The sensors of a
    station may lie elsewhere.

    Two objects describe the same station when their identities are equal.
    """

    @property
    def identity(self) -> StationIdentity:
        """SEED identity of the station."""
        ...

    elevation: float | None
    """Elevation of the local ground surface at the station in metres."""


# --8<-- [end:station-protocol]

# --8<-- [start:sensor-protocol]


class Sensor(Location, Protocol):
    """Protocol class to define the `Sensor` type.

    A sensor of a [`Station`][pysmo.Station], with its own
    [`Location`][pysmo.Location], elevation, and depth. These may differ from
    the station's, for example for a sensor in a borehole or vault. Equal
    values on a sensor and its station mean that the two are at the same
    place, not that the sensor's values are taken from the station.

    Two objects describe the same sensor when their identities are equal. The
    station part of a sensor's identity is its station's identity.
    """

    @property
    def identity(self) -> SensorIdentity:
        """SEED identity of the sensor."""
        ...

    @property
    def station(self) -> Station:
        """Station the sensor belongs to."""
        ...

    elevation: float | None
    """Elevation of the sensor itself in metres. The local ground surface is at
    this elevation plus the depth.
    """

    depth: float | None
    """Depth below the local ground surface in metres, positive downwards."""


# --8<-- [end:sensor-protocol]


@define(kw_only=True)
class MiniStation:
    """Minimal implementation of the `Station` type.

    See [`Station`][pysmo.Station].

    Examples:
        ```python
        >>> from pysmo import MiniStation
        >>> from pysmo.lib.identities import StationIdentity
        >>> station = MiniStation(
        ...     identity=StationIdentity(network_code="BL", station_code="CACB"),
        ...     latitude=-21.680301,
        ...     longitude=-46.732601,
        ... )
        >>>
        ```
    """

    identity: StationIdentity = field(
        validator=validators.instance_of(StationIdentity),
        on_setattr=setters.validate,
    )
    """SEED identity of the station."""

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
    """Elevation of the local ground surface at the station in metres."""


def _identity_matches_station(
    instance: MiniSensor, attribute: Attribute[SensorIdentity], value: SensorIdentity
) -> None:
    # A station of the wrong type is reported by the station's own validator.
    station = instance.station
    if isinstance(station, MiniStation) and value.station != station.identity:
        raise ValueError(
            f"Sensor identity {value} does not belong to station "
            + f"{station.identity}."
        )


def _station_matches_identity(
    instance: MiniSensor, attribute: Attribute[MiniStation], value: MiniStation
) -> None:
    if (
        isinstance(instance.identity, SensorIdentity)
        and instance.identity.station != value.identity
    ):
        raise ValueError(
            f"Station {value.identity} does not match sensor identity "
            + f"{instance.identity}."
        )


@define(kw_only=True)
class MiniSensor:
    """Minimal implementation of the `Sensor` type.

    See [`Sensor`][pysmo.Sensor]. The station part of `identity` must equal
    the identity of `station`. This is checked when the sensor is created and
    when either attribute is set, but not when the station's own identity is
    changed afterwards.

    Examples:
        ```python
        >>> from pysmo import MiniSensor, MiniStation
        >>> from pysmo.lib.identities import SensorIdentity, StationIdentity
        >>> station = MiniStation(
        ...     identity=StationIdentity(network_code="IU", station_code="ANMO"),
        ...     latitude=34.9459,
        ...     longitude=-106.4572,
        ...     elevation=1850.0,
        ... )
        >>> sensor = MiniSensor(
        ...     identity=SensorIdentity(station=station.identity, location_code="00"),
        ...     station=station,
        ...     latitude=34.9461,
        ...     longitude=-106.4570,
        ...     elevation=1750.0,
        ...     depth=100.0,
        ... )
        >>>
        ```
    """

    identity: SensorIdentity = field(
        validator=[validators.instance_of(SensorIdentity), _identity_matches_station],
        on_setattr=setters.validate,
    )
    """SEED identity of the sensor."""

    station: MiniStation = field(
        validator=[validators.instance_of(MiniStation), _station_matches_identity],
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
    """Elevation of the sensor itself in metres. The local ground surface is at
    this elevation plus the depth.
    """

    depth: float | None = field(
        default=None,
        converter=converters.optional(float),
        validator=validators.optional(validators.instance_of(float)),
        on_setattr=setters.pipe(setters.convert, setters.validate),
    )
    """Depth below the local ground surface in metres, positive downwards."""


# Resolved here, while `__module__` still names this module: it is re-exported
# as `pysmo`, whose namespace lacks the identity classes.
resolve_types(MiniStation)
resolve_types(MiniSensor)
