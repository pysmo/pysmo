"""The ProjectEntry class and the build_entries helper."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import pandas as pd
from attrs import Attribute, converters, define, field, setters, validators

from pysmo import Event, Sensor
from pysmo.lib.converters import to_utc_timestamp
from pysmo.lib.identities import ChannelIdentity

from ._digest import components_digest, entry_digest_components

__all__ = ["ProjectEntry", "build_entries"]


def _sensor_matches_channel(
    instance: ProjectEntry[Any, Any], attribute: Attribute[Any], value: Sensor
) -> None:
    channel = instance.channel
    if isinstance(channel, ChannelIdentity) and channel.sensor != value.identity:
        raise ValueError(
            f"ProjectEntry channel {channel} is not recorded by sensor "
            + f"{value.identity}."
        )


def _channel_matches_sensor(
    instance: ProjectEntry[Any, Any],
    attribute: Attribute[ChannelIdentity],
    value: ChannelIdentity,
) -> None:
    if value.sensor != instance.sensor.identity:
        raise ValueError(
            f"ProjectEntry channel {value} is not recorded by sensor "
            + f"{instance.sensor.identity}."
        )


@define(kw_only=True)
class ProjectEntry[TSensor: Sensor, TEvent: Event = Event]:
    """One channel/event selection within a `PysmoProject`.

    Pairs a channel with either an event (for a phase-arrival-relative
    window, resolved at fetch time) or an explicit absolute time window, or
    both; an explicit window always takes precedence over one derived from
    `event`. See
    [`PysmoProject`][pysmo.tools.project.PysmoProject] for how the window is
    actually resolved.

    At least one of (`event`, an explicit `starttime`/`endtime` pair) is
    required; a lone `starttime` or `endtime`, or a `starttime` at or after
    `endtime`, raises `ValueError` at construction. So does a `channel` whose
    sensor identity is not the identity of `sensor`, also when either is set
    later. Moving an entry to another sensor therefore changes both at once,
    with [`attrs.evolve`][].

    Generic over the sensor and event types it was built with, so a
    [`PysmoProject`][pysmo.tools.project.PysmoProject] built from a list of
    entries keeps those concrete types (e.g. `project.events` comes back as
    `list[QuakeML]`, not `list[Event]`). An event-less entry leaves `TEvent`
    at its default, [`Event`][pysmo.Event]. A list mixing event-bearing and
    event-less entries has no single inferred element type, so annotate it
    (`list[ProjectEntry[MySensor, MyEvent]]`) or reach for
    [`build_entries`][pysmo.tools.project.build_entries], which produces a
    homogeneous list.
    """

    sensor: TSensor = field(validator=_sensor_matches_channel)
    """Sensor that records the channel, which gives the location used to
    derive a window from `event`."""

    channel: ChannelIdentity = field(
        validator=[validators.instance_of(ChannelIdentity), _channel_matches_sensor]
    )
    """Channel to fetch waveform data for."""

    event: TEvent | None = None
    """Event for deriving a phase-arrival-relative window (if no explicit times)."""

    starttime: pd.Timestamp | None = field(
        default=None,
        converter=converters.optional(to_utc_timestamp),
        on_setattr=setters.convert,
    )
    """Explicit start of the fetch window (UTC).

    Overrides `event` when set together with `endtime`.
    """

    endtime: pd.Timestamp | None = field(
        default=None,
        converter=converters.optional(to_utc_timestamp),
        on_setattr=setters.convert,
    )
    """Explicit end of the fetch window (UTC).

    Overrides `event` when set together with `starttime`.
    """

    _digest_cache: tuple[dict[str, Any], str] | None = field(
        init=False, default=None, eq=False, repr=False
    )
    """Memoised (`digest_components`, `digest`) pair, reused only while the
    components still compare equal. Mutating a nested `event` therefore
    invalidates it, as does reassigning a top-level field."""

    checksum: str | None = field(default=None)
    """Checksum of the fetched seismogram, set on first fetch; `None` until then.

    A mismatch on a later fetch means the underlying archive data changed
    since this entry was first fetched; see
    [`PysmoProject.on_checksum_mismatch`][pysmo.tools.project.PysmoProject.on_checksum_mismatch]
    for how that is reported. Deliberately mutated by
    [`PysmoProject`][pysmo.tools.project.PysmoProject] as a side effect of
    fetching, so it is captured the next time the containing project is
    pickled; this is what makes it a durable reproducibility pin rather
    than a one-session-only check.

    Because this field is mutated in place, a `ProjectEntry` shared across
    two different `PysmoProject` instances (e.g. reused deliberately in an
    iterative workflow, or accidentally via a shared `entries` list) has its
    checksum set/checked by *whichever* project fetches it first; the
    entry doesn't belong to one project. Sharing entries across projects is
    fine; sharing them without being aware their checksum state is joint,
    not per-project, is the surprise to avoid.
    """

    @property
    def digest_components(self) -> dict[str, Any]:
        """This entry's normalised natural key as a nested dict, before hashing.

        Examples:
            >>> import pandas as pd
            >>> from pysmo import MiniEvent, MiniSensor, MiniStation
            >>> from pysmo.lib.identities import (
            ...     ChannelIdentity,
            ...     SensorIdentity,
            ...     StationIdentity,
            ... )
            >>> from pysmo.tools.project import ProjectEntry
            >>> station = MiniStation(
            ...     identity=StationIdentity(network_code="IU", station_code="ANMO"),
            ...     latitude=34.9459,
            ...     longitude=-106.4571,
            ... )
            >>> sensor = MiniSensor(
            ...     identity=SensorIdentity(
            ...         station=station.identity, location_code="00"
            ...     ),
            ...     station=station,
            ...     latitude=34.9459,
            ...     longitude=-106.4571,
            ... )
            >>> event = MiniEvent(
            ...     latitude=-36.122,
            ...     longitude=-72.898,
            ...     depth=22900.0,
            ...     time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
            ... )
            >>> entry = ProjectEntry(
            ...     sensor=sensor,
            ...     channel=ChannelIdentity(sensor=sensor.identity, channel_code="BHZ"),
            ...     event=event,
            ... )
            >>> components = entry.digest_components
            >>> components["schema"]
            'v2'
            >>> components["channel"]["station_code"]
            'ANMO'
        """
        return entry_digest_components(self)

    @property
    def digest(self) -> str:
        """Stable digest string for this entry, computed without fetching.

        Derived from the natural key: `'v2:'` and a sha256 hexdigest. Persisting
        it and passing it to
        [`PysmoProject.get`][pysmo.tools.project.PysmoProject.get] retrieves
        the entry's seismogram later.

        Examples:
            >>> import pandas as pd
            >>> from pysmo import MiniEvent, MiniSensor, MiniStation
            >>> from pysmo.lib.identities import (
            ...     ChannelIdentity,
            ...     SensorIdentity,
            ...     StationIdentity,
            ... )
            >>> from pysmo.tools.project import ProjectEntry
            >>> station = MiniStation(
            ...     identity=StationIdentity(network_code="IU", station_code="ANMO"),
            ...     latitude=34.9459,
            ...     longitude=-106.4571,
            ... )
            >>> sensor = MiniSensor(
            ...     identity=SensorIdentity(
            ...         station=station.identity, location_code="00"
            ...     ),
            ...     station=station,
            ...     latitude=34.9459,
            ...     longitude=-106.4571,
            ... )
            >>> event = MiniEvent(
            ...     latitude=-36.122,
            ...     longitude=-72.898,
            ...     depth=22900.0,
            ...     time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
            ... )
            >>> entry = ProjectEntry(
            ...     sensor=sensor,
            ...     channel=ChannelIdentity(sensor=sensor.identity, channel_code="BHZ"),
            ...     event=event,
            ... )
            >>> entry.digest.startswith("v2:")
            True
            >>> len(entry.digest)
            67
        """
        components = entry_digest_components(self)
        cached = self._digest_cache
        if cached is None or cached[0] != components:
            cached = (components, components_digest(components))
            object.__setattr__(self, "_digest_cache", cached)
        return cached[1]

    def __attrs_post_init__(self) -> None:
        """Reject a half-specified, reversed, or absent window."""
        if (self.starttime is None) != (self.endtime is None):
            raise ValueError(
                "ProjectEntry needs both starttime and endtime, or neither."
            )
        if (
            self.starttime is not None
            and self.endtime is not None
            and self.starttime >= self.endtime
        ):
            raise ValueError("ProjectEntry starttime must be before endtime.")
        if self.event is None and self.starttime is None:
            raise ValueError(
                "ProjectEntry needs an explicit starttime/endtime window or an "
                + "event to derive one from."
            )


def build_entries[TSensor: Sensor, TEvent: Event](
    channels: Iterable[tuple[TSensor, ChannelIdentity]],
    events: Iterable[TEvent],
    predicate: Callable[[TSensor, TEvent], bool] | None = None,
) -> list[ProjectEntry[TSensor, TEvent]]:
    """Build project entries from a filtered cross product of channels and events.

    One [`ProjectEntry`][pysmo.tools.project.ProjectEntry] per (channel,
    event) pair for which `predicate` returns `True`, or every pair if
    `predicate` is `None`. `channels` and `events` are expected to be
    already narrowed to the working set; this function pairs, it does not
    narrow or transform.

    Args:
        channels: The channels to pair, already narrowed, each given as its
            sensor and its identity (e.g. `(epoch.sensor, epoch.channel)` for
            a [`StationXML`][pysmo.classes.StationXML] epoch).
        events: The events to pair, already narrowed.
        predicate: Optional `(sensor, event) -> bool` deciding which pairs
            become entries. Called eagerly and not stored, so a lambda or
            closure is fine. The dominant use is a distance cutoff, e.g.
            `lambda s, e: haversine(e, s.station) <= 95.0`, which measures to
            the station, as [`PhaseWindow`][pysmo.tools.project.PhaseWindow]
            does.

    Returns:
        One `ProjectEntry` per surviving pair, channels-outer / events-inner.
    """
    channels = list(channels)
    events = list(events)
    return [
        ProjectEntry(sensor=sensor, channel=channel, event=event)
        for sensor, channel in channels
        for event in events
        if predicate is None or predicate(sensor, event)
    ]
