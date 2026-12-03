"""The ProjectEntry class and the build_entries helper."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import pandas as pd
from attrs import converters, define, field, setters

from pysmo import Channel, Event
from pysmo.lib.converters import to_utc_timestamp

from ._identity import entry_identity_components, identity_digest

__all__ = ["ProjectEntry", "build_entries"]


@define(kw_only=True)
class ProjectEntry[TChannel: Channel, TEvent: Event = Event]:
    """One channel/event selection within a `PysmoProject`.

    Pairs a channel with either an event (for a phase-arrival-relative
    window, resolved at fetch time) or an explicit absolute time window, or
    both; an explicit window always takes precedence over one derived from
    `event`. See
    [`PysmoProject`][pysmo.tools.project.PysmoProject] for how the window is
    actually resolved.

    At least one of (`event`, an explicit `starttime`/`endtime` pair) is
    required; a lone `starttime` or `endtime`, or a `starttime` at or after
    `endtime`, raises `ValueError` at construction.

    Generic over the channel and event types it was built with, so a
    [`PysmoProject`][pysmo.tools.project.PysmoProject] built from a list of
    entries keeps those concrete types (e.g. `project.events` comes back as
    `list[QuakeML]`, not `list[Event]`). An event-less entry leaves `TEvent`
    at its default, [`Event`][pysmo.Event]. A list mixing event-bearing and
    event-less entries has no single inferred element type, so annotate it
    (`list[ProjectEntry[MyChannel, MyEvent]]`) or reach for
    [`build_entries`][pysmo.tools.project.build_entries], which produces a
    homogeneous list.
    """

    channel: TChannel
    """Channel to fetch waveform data for.

    The project identifies it by its [`channel_key`][pysmo.channel_key], so
    two objects with the same codes are the same channel to the project.
    """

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

    _identity_cache: tuple[dict[str, Any], str] | None = field(
        init=False, default=None, eq=False, repr=False
    )
    """Memoised (`identity_components`, `identity`) pair, reused only while the
    components still compare equal. Mutating a nested `channel` or `event`
    therefore invalidates it, as does reassigning the top-level field."""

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
    def identity_components(self) -> dict[str, Any]:
        """This entry's normalised natural key as a nested dict, before hashing.

        Examples:
            >>> import pandas as pd
            >>> from pysmo import MiniChannel, MiniEvent
            >>> from pysmo.tools.project import ProjectEntry
            >>> channel = MiniChannel.from_codes(
            ...     network="IU",
            ...     name="ANMO",
            ...     location="00",
            ...     channel="BHZ",
            ...     latitude=34.9459,
            ...     longitude=-106.4571,
            ... )
            >>> event = MiniEvent(
            ...     latitude=-36.122,
            ...     longitude=-72.898,
            ...     depth=22900.0,
            ...     time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
            ... )
            >>> entry = ProjectEntry(channel=channel, event=event)
            >>> components = entry.identity_components
            >>> components["schema"]
            'v2'
            >>> components["channel"]["name"]
            'ANMO'
        """
        return entry_identity_components(self)

    @property
    def identity(self) -> str:
        """Stable identity string for this entry, computed without fetching.

        Derived from the natural key: `'v2:'` and a sha256 hexdigest. Persisting
        it and passing it to
        [`PysmoProject.get`][pysmo.tools.project.PysmoProject.get] retrieves
        the entry's seismogram later.

        Examples:
            >>> import pandas as pd
            >>> from pysmo import MiniChannel, MiniEvent
            >>> from pysmo.tools.project import ProjectEntry
            >>> channel = MiniChannel.from_codes(
            ...     network="IU",
            ...     name="ANMO",
            ...     location="00",
            ...     channel="BHZ",
            ...     latitude=34.9459,
            ...     longitude=-106.4571,
            ... )
            >>> event = MiniEvent(
            ...     latitude=-36.122,
            ...     longitude=-72.898,
            ...     depth=22900.0,
            ...     time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
            ... )
            >>> entry = ProjectEntry(channel=channel, event=event)
            >>> entry.identity.startswith("v2:")
            True
            >>> len(entry.identity)
            67
        """
        components = entry_identity_components(self)
        cached = self._identity_cache
        if cached is None or cached[0] != components:
            cached = (components, identity_digest(components))
            object.__setattr__(self, "_identity_cache", cached)
        return cached[1]

    def __attrs_post_init__(self) -> None:
        """Reject a half-specified, reversed, or (event-less) absent window."""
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


def build_entries[TChannel: Channel, TEvent: Event](
    channels: Iterable[TChannel],
    events: Iterable[TEvent],
    predicate: Callable[[TChannel, TEvent], bool] | None = None,
) -> list[ProjectEntry[TChannel, TEvent]]:
    """Build project entries from a filtered cross product of channels and events.

    One [`ProjectEntry`][pysmo.tools.project.ProjectEntry] per (channel,
    event) pair for which `predicate` returns `True`, or every pair if
    `predicate` is `None`. `channels` and `events` are expected to be
    already narrowed to the working set; this function pairs, it does not
    narrow or transform.

    Args:
        channels: The channels to pair, already narrowed.
        events: The events to pair, already narrowed.
        predicate: Optional `(channel, event) -> bool` deciding which pairs
            become entries. Called eagerly and not stored, so a lambda or
            closure is fine. The dominant use is a distance cutoff, e.g.
            `lambda c, e: haversine(e, c.sensor.station) <= 95.0`, which
            measures to the station, as
            [`PhaseWindow`][pysmo.tools.project.PhaseWindow] does.

    Returns:
        One `ProjectEntry` per surviving pair, channels-outer / events-inner.
    """
    channels = list(channels)
    events = list(events)
    return [
        ProjectEntry(channel=channel, event=event)
        for channel in channels
        for event in events
        if predicate is None or predicate(channel, event)
    ]
