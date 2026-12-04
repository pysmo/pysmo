"""SEED identities of stations, sensors, and channels.

SEED names a station by a network code and a station code, a sensor by the
station and a location code, and a channel by the sensor and a channel code.
The identity classes in this module hold these codes. They nest like the
things they name: a [`ChannelIdentity`][pysmo.lib.identities.ChannelIdentity]
holds a [`SensorIdentity`][pysmo.lib.identities.SensorIdentity], which
holds a [`StationIdentity`][pysmo.lib.identities.StationIdentity].

An identity is normalised when it is built:

- Surrounding whitespace is stripped from every code.
- An empty, blank, or `"--"` location code becomes `""`.
- Case is preserved.

Two identities are therefore equal when they name the same thing, however a
file wrote the codes. The network, station, and channel codes must not be
empty. Code lengths are not checked.

Identities are frozen and hashable, so they can be used as dictionary keys. A
code is changed with [`attrs.evolve`][], which returns a new, normalised
identity.

`str()` gives the dotted SEED label, such as `IU.ANMO.00.BHZ`. An empty
location code keeps its dot: `IU.ANMO..BHZ`.

Examples:
    ```python
    >>> import attrs
    >>> from pysmo.lib.identities import (
    ...     ChannelIdentity,
    ...     SensorIdentity,
    ...     StationIdentity,
    ... )
    >>> station = StationIdentity(network_code="IU", station_code="ANMO")
    >>> sensor = SensorIdentity(station=station, location_code="--")
    >>> channel = ChannelIdentity(sensor=sensor, channel_code=" BHZ")
    >>> str(channel)
    'IU.ANMO..BHZ'
    >>> channel.sensor.location_code
    ''
    >>> str(attrs.evolve(channel, channel_code="BHN"))
    'IU.ANMO..BHN'
    >>>
    ```
"""

from __future__ import annotations

from attrs import field, frozen, validators

__all__ = ["ChannelIdentity", "SensorIdentity", "StationIdentity"]


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _location_code(value: object) -> object:
    value = _strip(value)
    return "" if value == "--" else value


_required_code = validators.and_(validators.instance_of(str), validators.min_len(1))


@frozen(kw_only=True)
class StationIdentity:
    """SEED identity of a station.

    Examples:
        ```python
        >>> from pysmo.lib.identities import StationIdentity
        >>> station = StationIdentity(network_code="IU", station_code="ANMO")
        >>> str(station)
        'IU.ANMO'
        >>>
        ```
    """

    network_code: str = field(converter=_strip, validator=_required_code)
    """Network code, e.g. `IU`."""

    station_code: str = field(converter=_strip, validator=_required_code)
    """Station code, e.g. `ANMO`."""

    def __str__(self) -> str:
        """Dotted label, e.g. `IU.ANMO`."""
        return f"{self.network_code}.{self.station_code}"


@frozen(kw_only=True)
class SensorIdentity:
    """SEED identity of a sensor: its station and a location code.

    Examples:
        ```python
        >>> from pysmo.lib.identities import SensorIdentity, StationIdentity
        >>> sensor = SensorIdentity(
        ...     station=StationIdentity(network_code="IU", station_code="ANMO"),
        ...     location_code="00",
        ... )
        >>> str(sensor)
        'IU.ANMO.00'
        >>>
        ```
    """

    station: StationIdentity = field(validator=validators.instance_of(StationIdentity))
    """Identity of the station the sensor belongs to."""

    location_code: str = field(
        default="", converter=_location_code, validator=validators.instance_of(str)
    )
    """Location code, e.g. `00`, which distinguishes the sensors of a station.

    It may be empty.
    """

    def __str__(self) -> str:
        """Dotted label, e.g. `IU.ANMO.00`, or `IU.ANMO.` for an empty location code."""
        return f"{self.station}.{self.location_code}"


@frozen(kw_only=True)
class ChannelIdentity:
    """SEED identity of a channel: its sensor and a channel code.

    Examples:
        ```python
        >>> from pysmo.lib.identities import ChannelIdentity
        >>> channel = ChannelIdentity.from_codes("IU", "ANMO", "00", "BHZ")
        >>> str(channel)
        'IU.ANMO.00.BHZ'
        >>>
        ```
    """

    sensor: SensorIdentity = field(validator=validators.instance_of(SensorIdentity))
    """Identity of the sensor that records the channel."""

    channel_code: str = field(converter=_strip, validator=_required_code)
    """Channel code, e.g. `BHZ`.

    A SEED channel code has three characters: band, instrument, and component.
    """

    @classmethod
    def from_codes(
        cls,
        network_code: str,
        station_code: str,
        location_code: str,
        channel_code: str,
    ) -> ChannelIdentity:
        """Build a channel identity and its parent identities from four SEED codes.

        Args:
            network_code: Network code, e.g. `IU`.
            station_code: Station code, e.g. `ANMO`.
            location_code: Location code, e.g. `00`.
            channel_code: Channel code, e.g. `BHZ`.

        Returns:
            The channel identity.

        Examples:
            ```python
            >>> from pysmo.lib.identities import ChannelIdentity
            >>> channel = ChannelIdentity.from_codes("IU", "ANMO", "00", "BHZ")
            >>> channel.sensor.station.station_code
            'ANMO'
            >>>
            ```
        """
        station = StationIdentity(network_code=network_code, station_code=station_code)
        sensor = SensorIdentity(station=station, location_code=location_code)
        return cls(sensor=sensor, channel_code=channel_code)

    def __str__(self) -> str:
        """Dotted label, e.g. `IU.ANMO.00.BHZ`."""
        return f"{self.sensor}.{self.channel_code}"
