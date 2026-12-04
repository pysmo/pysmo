"""Tests for pysmo.tools.project."""

import pickle
import sys
import threading
import time
import warnings
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import attrs
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from pysmo import (
    Event,
    MiniEvent,
    MiniSeismogram,
    MiniSensor,
    Seismogram,
    Sensor,
)
from pysmo.lib.identities import ChannelIdentity
from pysmo.tools.project import (
    FetchContext,
    PhaseWindow,
    ProjectEntry,
    PysmoProject,
    UnknownEntryDigest,
    WindowResult,
    build_entries,
)
from tests._identities import mini_sensor

# `identity_transform` returns the bare `Seismogram` protocol, so a project
# built with it in these tests is parameterised on `Seismogram`, not the
# `MiniSeismogram` default.
type ProjectT = PysmoProject[MiniSensor, MiniEvent, Seismogram]

FETCH_CALLS: list[tuple[str, pd.Timestamp, pd.Timestamp]] = []
FETCH_DATA_OVERRIDE: dict[str, list[float]] = {}


def fake_fetch_seismogram(
    channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
) -> Seismogram:
    """Module-level (not a closure) stand-in for a real network fetch."""
    name = channel.sensor.station.station_code
    FETCH_CALLS.append((name, starttime, endtime))
    data = FETCH_DATA_OVERRIDE.get(name, [1.0, 2.0, 3.0])
    return MiniSeismogram(
        begin_time=starttime, delta=pd.Timedelta(seconds=1), data=list(data)
    )


def other_fake_fetch_seismogram(
    channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
) -> Seismogram:
    """A second, distinct top-level fetch function for swap tests."""
    return fake_fetch_seismogram(channel, starttime, endtime)


def identity_transform[TSensor: Sensor, TEvent: Event](
    seismogram: Seismogram, context: FetchContext[TSensor, TEvent]
) -> Seismogram:
    """Module-level (not a closure) transform returning the seismogram unchanged."""
    return seismogram


def other_identity_transform[TSensor: Sensor, TEvent: Event](
    seismogram: Seismogram, context: FetchContext[TSensor, TEvent]
) -> Seismogram:
    """A second, distinct top-level transform function for swap tests."""
    return seismogram


def fake_travel_time_backend(
    *, depth: float, distance: float, phases: Sequence[str]
) -> dict[str, pd.Timedelta]:
    return {"P": pd.Timedelta(seconds=100.0), "S": pd.Timedelta(seconds=200.0)}


def phase_window(**kwargs: object) -> PhaseWindow:
    """A `PhaseWindow` on the fake backend, unless a kwarg overrides it."""
    kwargs.setdefault("travel_time_backend", fake_travel_time_backend)
    return PhaseWindow(**kwargs)  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def _reset_fetch_state() -> None:
    FETCH_CALLS.clear()
    FETCH_DATA_OVERRIDE.clear()


@pytest.fixture()
def project(
    sensor_anmo: MiniSensor, channel_anmo: ChannelIdentity, event_maule: MiniEvent
) -> ProjectT:
    return PysmoProject(
        entries=[
            ProjectEntry(sensor=sensor_anmo, channel=channel_anmo, event=event_maule)
        ],
        seismogram_transform=identity_transform,
        fetch_seismogram=fake_fetch_seismogram,
        window=phase_window(),
    )


class TestProjectEntry:
    def test_defaults(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        assert entry.starttime is None
        assert entry.endtime is None
        assert entry.checksum is None

    def test_bare_entry_rejected(
        self, sensor_anmo: MiniSensor, channel_anmo: ChannelIdentity
    ) -> None:
        with pytest.raises(ValueError, match="window or an event"):
            ProjectEntry(sensor=sensor_anmo, channel=channel_anmo)

    def test_half_specified_window_rejected(
        self, sensor_anmo: MiniSensor, channel_anmo: ChannelIdentity
    ) -> None:
        with pytest.raises(ValueError, match="both starttime and endtime"):
            ProjectEntry(
                sensor=sensor_anmo,
                channel=channel_anmo,
                starttime="2024-01-01T00:00:00",
            )

    def test_reversed_window_rejected(
        self, sensor_anmo: MiniSensor, channel_anmo: ChannelIdentity
    ) -> None:
        with pytest.raises(ValueError, match="starttime must be before endtime"):
            ProjectEntry(
                sensor=sensor_anmo,
                channel=channel_anmo,
                starttime="2024-01-01T01:00:00",
                endtime="2024-01-01T00:00:00",
            )

    def test_reassigned_channel_must_match_sensor(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        with pytest.raises(ValueError, match="is not recorded by sensor"):
            entry.channel = channel_cacb
        assert entry.channel == channel_anmo

    def test_reassigned_sensor_must_match_channel(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        event_maule: MiniEvent,
    ) -> None:
        entry = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        with pytest.raises(ValueError, match="is not recorded by sensor"):
            entry.sensor = sensor_cacb
        assert entry.sensor is sensor_anmo

    def test_evolve_moves_entry_to_another_sensor(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        moved = attrs.evolve(entry, sensor=sensor_cacb, channel=channel_cacb)
        assert moved.channel == channel_cacb

    def test_string_and_datetime_converted_to_utc_timestamp(
        self, sensor_anmo: MiniSensor, channel_anmo: ChannelIdentity
    ) -> None:
        entry = ProjectEntry(
            sensor=sensor_anmo,
            channel=channel_anmo,
            starttime="2024-01-01T00:00:00",
            endtime="2024-01-01T00:01:00",
        )
        assert entry.starttime == pd.Timestamp("2024-01-01T00:00:00Z")
        assert entry.endtime == pd.Timestamp("2024-01-01T00:01:00Z")
        assert entry.starttime.tz is not None


class TestQuerySurface:
    def test_channels_and_events_distinct_first_seen(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
        event_other: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                ),
                ProjectEntry(
                    sensor=sensor_cacb, channel=channel_cacb, event=event_maule
                ),
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_other
                ),
            ],
            seismogram_transform=identity_transform,
        )
        assert project.channels == [channel_anmo, channel_cacb]
        assert project.sensors == [sensor_anmo, sensor_cacb]
        assert project.events == [event_maule, event_other]

    def test_sensors_are_identified_by_identity(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
        event_other: MiniEvent,
    ) -> None:
        # Same identity, different object and location: one sensor to the project.
        moved = mini_sensor("IU", "ANMO", "00", latitude=35.0, longitude=-106.0)
        assert moved != sensor_anmo
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                ),
                ProjectEntry(sensor=moved, channel=channel_anmo, event=event_other),
            ],
            fetch_seismogram=fake_fetch_seismogram,
            seismogram_transform=identity_transform,
            window=phase_window(),
        )
        assert project.sensors == [sensor_anmo]
        assert project.channels == [channel_anmo]
        assert project.channels_for(event_other) == [channel_anmo]
        assert project.events_for(channel_anmo) == [event_maule, event_other]
        assert project.seismogram(channel_anmo, event_other) is not None

    def test_events_excludes_eventless_entries(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                ),
                ProjectEntry[MiniSensor, MiniEvent](
                    sensor=sensor_anmo,
                    channel=channel_anmo,
                    starttime="2024-01-01T00:00:00Z",
                    endtime="2024-01-01T00:01:00Z",
                ),
            ],
            seismogram_transform=identity_transform,
        )
        assert project.events == [event_maule]

    def test_events_for_includes_none_for_eventless_entry(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                ),
                ProjectEntry[MiniSensor, MiniEvent](
                    sensor=sensor_anmo,
                    channel=channel_anmo,
                    starttime="2024-01-01T00:00:00Z",
                    endtime="2024-01-01T00:01:00Z",
                ),
            ],
            seismogram_transform=identity_transform,
        )
        assert project.events_for(channel_anmo) == [event_maule, None]

    def test_channels_for_none_returns_eventless_channels(
        self, sensor_anmo: MiniSensor, channel_anmo: ChannelIdentity
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry[MiniSensor, MiniEvent](
                    sensor=sensor_anmo,
                    channel=channel_anmo,
                    starttime="2024-01-01T00:00:00Z",
                    endtime="2024-01-01T00:01:00Z",
                ),
            ],
            seismogram_transform=identity_transform,
        )
        assert project.channels_for(None) == [channel_anmo]

    def test_name_defaults_to_none(self) -> None:
        project: ProjectT = PysmoProject()
        assert project.name is None

    @given(st.text())
    def test_name_accepts_any_str(self, name: str) -> None:
        project: ProjectT = PysmoProject(name=name)
        assert project.name == name

    @given(
        st.one_of(
            st.integers(),
            st.floats(allow_nan=False),
            st.binary(),
            st.lists(st.text()),
        )
    )
    def test_name_rejects_non_str(self, value: object) -> None:
        with pytest.raises(TypeError):
            PysmoProject(name=value)  # type: ignore[arg-type]


class TestFetchAll:
    def test_fetches_every_entry_including_eventless(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                ),
                ProjectEntry[MiniSensor, MiniEvent](
                    sensor=sensor_cacb,
                    channel=channel_cacb,
                    starttime="2024-01-01T00:00:00Z",
                    endtime="2024-01-01T00:01:00Z",
                ),
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        results = project.fetch_all()
        assert len(results) == 2
        assert len(FETCH_CALLS) == 2
        assert FETCH_CALLS[0][0] == "ANMO"
        assert FETCH_CALLS[1][0] == "CACB"


class TestSeismogramCaching:
    def test_repeated_call_uses_cache(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project.seismogram(channel_anmo, event_maule)
        project.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 1

    def test_cache_hit_does_not_re_resolve_the_window(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        calls = {"n": 0}
        base = phase_window()

        def counting_window(
            entry: ProjectEntry[MiniSensor, MiniEvent],
        ) -> WindowResult:
            calls["n"] += 1
            return base(entry)

        project: ProjectT = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=counting_window,
        )
        project.seismogram(channel_anmo, event_maule)
        project.seismogram(channel_anmo, event_maule)
        assert calls["n"] == 1

    def test_distinct_entries_produce_distinct_cache_entries(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        other_channel = attrs.evolve(channel_anmo, channel_code="LHN")
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                ),
                ProjectEntry(
                    sensor=sensor_anmo, channel=other_channel, event=event_maule
                ),
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        project.seismogram(channel_anmo, event_maule)
        project.seismogram(other_channel, event_maule)
        assert len(FETCH_CALLS) == 2

    def test_event_derived_and_explicit_window_entries_not_merged(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        predicted = event_maule.time + pd.Timedelta(seconds=100.0)
        explicit_start = predicted + pd.Timedelta(minutes=-2)
        explicit_end = predicted + pd.Timedelta(minutes=8)

        event_entry = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        explicit_entry = ProjectEntry[MiniSensor, MiniEvent](
            sensor=sensor_anmo,
            channel=channel_anmo,
            starttime=explicit_start,
            endtime=explicit_end,
        )
        project = PysmoProject(
            entries=[event_entry, explicit_entry],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        project._fetch(event_entry)
        project._fetch(explicit_entry)
        assert len(FETCH_CALLS) == 2

    def test_entries_with_the_same_identity_share_one_fetch(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        # Two entries with the same identity (same channel and event) share a
        # single fetch and result.
        entry_a = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        entry_b = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        project = PysmoProject(
            entries=[entry_a, entry_b],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        assert project._fetch(entry_a) is project._fetch(entry_b)
        assert len(FETCH_CALLS) == 1

    def test_same_explicit_window_different_events_not_merged(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
        event_other: MiniEvent,
    ) -> None:
        # Two entries sharing a channel and an identical explicit window but
        # carrying different events stay distinct: a transform reading
        # context.entry.event must not get one event's result for the other.
        t0 = pd.Timestamp("2020-01-01T00:00:00Z")
        t1 = pd.Timestamp("2020-01-01T00:10:00Z")
        entry_a = ProjectEntry(
            sensor=sensor_anmo,
            channel=channel_anmo,
            event=event_maule,
            starttime=t0,
            endtime=t1,
        )
        entry_b = ProjectEntry(
            sensor=sensor_anmo,
            channel=channel_anmo,
            event=event_other,
            starttime=t0,
            endtime=t1,
        )
        seen_events: list[object] = []

        def tag_transform(
            seismogram: Seismogram, context: FetchContext[MiniSensor, MiniEvent]
        ) -> Seismogram:
            seen_events.append(context.entry.event)
            return seismogram

        project = PysmoProject(
            entries=[entry_a, entry_b],
            seismogram_transform=tag_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        project._fetch(entry_a)
        project._fetch(entry_b)
        assert len(FETCH_CALLS) == 2
        assert seen_events == [event_maule, event_other]


class TestSeismogramErrors:
    def test_no_match_raises_key_error(
        self, project: ProjectT, sensor_cacb: MiniSensor, channel_cacb: ChannelIdentity
    ) -> None:
        with pytest.raises(KeyError):
            project.seismogram(channel_cacb)

    def test_duplicate_match_raises_value_error(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo,
                    channel=channel_anmo,
                    event=event_maule,
                    starttime="2024-01-01T00:00:00Z",
                    endtime="2024-01-01T00:01:00Z",
                ),
                ProjectEntry(
                    sensor=sensor_anmo,
                    channel=channel_anmo,
                    event=event_maule,
                    starttime="2024-06-01T00:00:00Z",
                    endtime="2024-06-01T00:01:00Z",
                ),
            ],
            seismogram_transform=identity_transform,
        )
        with pytest.raises(ValueError, match="More than one entry"):
            project.seismogram(channel_anmo, event_maule)


class TestCacheInvalidation:
    def test_window_reassignment_triggers_refetch(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project.seismogram(channel_anmo, event_maule)
        project.window = phase_window(phase="S")
        project.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 2
        assert FETCH_CALLS[0][1] != FETCH_CALLS[1][1]

    def test_window_field_change_triggers_refetch(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project.seismogram(channel_anmo, event_maule)
        project.window = phase_window(pre_pick=pd.Timedelta(minutes=-1))
        project.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 2

    def test_fetch_seismogram_change_triggers_refetch(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project.seismogram(channel_anmo, event_maule)
        project.fetch_seismogram = other_fake_fetch_seismogram
        project.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 2

    def test_transform_change_triggers_refetch(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project.seismogram(channel_anmo, event_maule)
        project.seismogram_transform = other_identity_transform
        project.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 2

    def test_unrelated_reassignment_of_same_value_does_not_refetch(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project.seismogram(channel_anmo, event_maule)
        project.window = phase_window()  # equal to the value it already was
        project.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 1

    def test_equal_but_distinct_object_does_not_refetch(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project.seismogram(channel_anmo, event_maule)
        # A fresh PhaseWindow with equal fields -- exercises the `==` branch,
        # not the `is` identity short-circuit.
        replacement = phase_window()
        assert project.window == replacement
        assert project.window is not replacement
        project.window = replacement
        project.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 1

    def test_clear_cache_bumps_generation(self, project: ProjectT) -> None:
        assert project._cache_generation == 0
        project.clear_cache()
        project.clear_cache()
        assert project._cache_generation == 2

    @given(st.text())
    def test_renaming_does_not_clear_cache(self, new_name: str) -> None:
        fetch_count = 0

        def counting_fetch(
            channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
        ) -> Seismogram:
            nonlocal fetch_count
            fetch_count += 1
            return MiniSeismogram(
                begin_time=starttime, delta=pd.Timedelta(seconds=1), data=[1.0, 2.0]
            )

        sensor = mini_sensor(
            "IU", "ANMO", "00", latitude=34.945981, longitude=-106.457133
        )
        channel = ChannelIdentity(sensor=sensor.identity, channel_code="LHZ")
        event = MiniEvent(
            latitude=-36.122,
            longitude=-72.898,
            depth=22900.0,
            time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
        )
        project: ProjectT = PysmoProject(
            entries=[ProjectEntry(sensor=sensor, channel=channel, event=event)],
            seismogram_transform=identity_transform,
            fetch_seismogram=counting_fetch,  # type: ignore[arg-type]
            window=phase_window(),
        )
        project.seismogram(channel, event)
        assert len(project._cache) == 1
        assert project._cache_generation == 0
        assert fetch_count == 1

        project.name = new_name
        assert len(project._cache) == 1
        assert project._cache_generation == 0

        project.seismogram(channel, event)
        assert fetch_count == 1  # no re-fetch: cache still intact


class TestSeismogramsFor:
    def test_one_result_per_channel_in_order(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_cacb, channel=channel_cacb, event=event_maule
                ),
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                ),
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        results = project.seismograms_for(event_maule)
        assert len(results) == 2
        assert FETCH_CALLS[0][0] == "CACB"
        assert FETCH_CALLS[1][0] == "ANMO"

    def test_no_matching_entries_returns_empty(
        self, project: ProjectT, event_other: MiniEvent
    ) -> None:
        assert project.seismograms_for(event_other) == []


class TestGet:
    def test_get_happy_path(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry = project.entries[0]
        result = project.get(entry.digest)
        assert len(FETCH_CALLS) == 1
        assert FETCH_CALLS[0][0] == "ANMO"
        assert list(result.data) == [1.0, 2.0, 3.0]

    def test_get_cold_miss_and_subsequent_cached(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry1 = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        entry2 = ProjectEntry(
            sensor=sensor_cacb, channel=channel_cacb, event=event_maule
        )
        project = PysmoProject(
            entries=[entry1, entry2],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )

        # Cold project, fetch only entry1 by identity
        r1 = project.get(entry1.digest)
        assert len(FETCH_CALLS) == 1
        assert FETCH_CALLS[0][0] == "ANMO"

        # Subsequent call uses cache
        r1_again = project.get(entry1.digest)
        assert len(FETCH_CALLS) == 1
        assert r1 == r1_again

        # Fetching entry2 fetches only entry2
        _ = project.get(entry2.digest)
        assert len(FETCH_CALLS) == 2
        assert FETCH_CALLS[1][0] == "CACB"

    def test_get_unknown_digest_raises(self, project: ProjectT) -> None:
        fake_id = "v1:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        with pytest.raises(UnknownEntryDigest) as exc_info:
            project.get(fake_id)
        assert exc_info.value.digest == fake_id
        assert isinstance(exc_info.value, LookupError)
        # Subclasses KeyError so one `except KeyError` also covers
        # PysmoProject.seismogram's unknown-channel/event case.
        assert isinstance(exc_info.value, KeyError)
        assert fake_id in str(exc_info.value)

    def test_get_multiple_matches_raises_value_error(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry1 = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        entry2 = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        project = PysmoProject(
            entries=[entry1, entry2],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        assert entry1.digest == entry2.digest
        with pytest.raises(ValueError, match="More than one entry resolves to digest"):
            project.get(entry1.digest)


class TestPickling:
    def test_cache_empty_after_round_trip_but_entries_survive(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        project.seismogram(channel_anmo, event_maule)
        assert len(project._cache) == 1

        project.clear_cache()
        assert project._cache_generation == 1

        restored: ProjectT = pickle.loads(pickle.dumps(project))
        assert len(restored._cache) == 0
        assert restored._cache_generation == 0
        assert isinstance(restored._lock, type(threading.Lock()))

        restored.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 2

    def test_equality_ignores_cache_state(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entries = [
            ProjectEntry(sensor=sensor_anmo, channel=channel_anmo, event=event_maule)
        ]
        used = PysmoProject(
            entries=entries,
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        unused = PysmoProject(
            entries=entries,
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        used.seismogram(channel_anmo, event_maule)  # populates used._cache only

        assert used == unused

    def test_format_version_mismatch_raises_on_unpickle(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        state = project.__getstate__()
        state["_format_version"] = 999
        with pytest.raises(
            ValueError, match=r"state format v999; this pysmo .* uses v5"
        ):
            project.__setstate__(state)

    def test_missing_format_version_defaults_to_zero_and_raises(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        state = project.__getstate__()
        del state["_format_version"]
        with pytest.raises(ValueError, match=r"state format v0; this pysmo .* uses v5"):
            project.__setstate__(state)

    @given(st.text() | st.none())
    def test_name_round_trips_through_pickle(self, name: str | None) -> None:
        project: ProjectT = PysmoProject(name=name)
        restored: ProjectT = pickle.loads(pickle.dumps(project))
        assert restored.name == name

    def test_missing_name_in_state_dict_restores_with_none(self) -> None:
        project: ProjectT = PysmoProject()
        state = project.__getstate__()
        del state["name"]
        restored = PysmoProject.__new__(PysmoProject)
        restored.__setstate__(state)
        assert restored.name is None

    @given(st.text(), st.text())
    def test_equality_with_name(self, name_a: str, name_b: str) -> None:
        sensor = mini_sensor(
            "IU", "ANMO", "00", latitude=34.945981, longitude=-106.457133
        )
        channel = ChannelIdentity(sensor=sensor.identity, channel_code="LHZ")
        event = MiniEvent(
            latitude=-36.122,
            longitude=-72.898,
            depth=22900.0,
            time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
        )
        entries = [ProjectEntry(sensor=sensor, channel=channel, event=event)]
        p_a1 = PysmoProject(name=name_a, entries=entries)
        p_a2 = PysmoProject(name=name_a, entries=entries)
        p_b = PysmoProject(name=name_b, entries=entries)
        p_none = PysmoProject(name=None, entries=entries)

        assert p_a1 == p_a2
        if name_a == name_b:
            assert p_a1 == p_b
        else:
            assert p_a1 != p_b
        assert p_a1 != p_none


class TestThreadSafety:
    def test_concurrent_calls_converge_on_one_cached_result(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        def slow_fetch_seismogram(
            channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
        ) -> Seismogram:
            time.sleep(0.01)  # widen the race window between threads
            return fake_fetch_seismogram(channel, starttime, endtime)

        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=slow_fetch_seismogram,
            window=phase_window(),
        )
        results: list[Seismogram] = []
        results_lock = threading.Lock()

        def worker() -> None:
            result = project.seismogram(channel_anmo, event_maule)
            with results_lock:
                results.append(result)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert len(results) == 8
        assert all(result is results[0] for result in results)
        assert len(project._cache) == 1

    def test_parameter_change_mid_fetch_returns_result_uncached(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        fetch_started = threading.Event()
        may_finish = threading.Event()

        def blocking_fetch(
            channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
        ) -> Seismogram:
            fetch_started.set()
            may_finish.wait(timeout=5)
            return fake_fetch_seismogram(channel, starttime, endtime)

        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=blocking_fetch,
            window=phase_window(),
        )
        results: list[Seismogram] = []

        def worker() -> None:
            results.append(project.seismogram(channel_anmo, event_maule))

        thread = threading.Thread(target=worker)
        thread.start()
        assert fetch_started.wait(timeout=5)
        project.window = phase_window(phase="S")  # clears cache, bumps generation
        may_finish.set()
        thread.join(timeout=5)

        assert len(results) == 1  # the in-flight fetch still returned a result
        assert project._cache == {}  # but it was not cached under the stale key

        project.seismogram(channel_anmo, event_maule)
        assert len(FETCH_CALLS) == 2  # so the next call re-fetches


class TestChecksum:
    def test_checksum_set_on_first_fetch(
        self,
        project: ProjectT,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry = project.entries[0]
        assert entry.checksum is None
        project.seismogram(channel_anmo, event_maule)
        assert entry.checksum is not None
        assert entry.checksum.startswith("sha256:")

    def test_checksum_survives_pickling_but_cache_does_not(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        project.seismogram(channel_anmo, event_maule)
        original_checksum = project.entries[0].checksum

        restored: ProjectT = pickle.loads(pickle.dumps(project))
        assert restored.entries[0].checksum == original_checksum
        assert len(restored._cache) == 0

    @pytest.mark.parametrize("policy", ["warn", "raise", "ignore"])
    def test_mismatch_policy(
        self,
        policy: Literal["warn", "raise", "ignore"],
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        project = PysmoProject(
            entries=[entry],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
            on_checksum_mismatch=policy,
        )
        project.seismogram(channel_anmo, event_maule)
        original_checksum = entry.checksum

        FETCH_DATA_OVERRIDE[channel_anmo.sensor.station.station_code] = [9.0, 9.0, 9.0]
        project.clear_cache()

        if policy == "warn":
            with pytest.warns(UserWarning, match="no longer matches"):
                project.seismogram(channel_anmo, event_maule)
        elif policy == "raise":
            with pytest.raises(ValueError, match="no longer matches"):
                project.seismogram(channel_anmo, event_maule)
        else:
            project.seismogram(channel_anmo, event_maule)

        assert entry.checksum == original_checksum

    def test_warning_stacklevel_points_at_seismogram_caller(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        project = PysmoProject(
            entries=[entry],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        project.seismogram(channel_anmo, event_maule)
        FETCH_DATA_OVERRIDE[channel_anmo.sensor.station.station_code] = [9.0, 9.0, 9.0]
        project.clear_cache()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            project.seismogram(channel_anmo, event_maule)
            call_lineno = sys._getframe().f_lineno - 1
        assert caught[0].filename == __file__
        assert caught[0].lineno == call_lineno

    def test_warning_stacklevel_points_at_seismograms_for_caller(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entry = ProjectEntry(
            sensor=sensor_anmo, channel=channel_anmo, event=event_maule
        )
        project = PysmoProject(
            entries=[entry],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        project.seismogram(channel_anmo, event_maule)
        FETCH_DATA_OVERRIDE[channel_anmo.sensor.station.station_code] = [9.0, 9.0, 9.0]
        project.clear_cache()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            project.seismograms_for(event_maule)
            call_lineno = sys._getframe().f_lineno - 1
        assert caught[0].filename == __file__
        assert caught[0].lineno == call_lineno


def test_default_fetch_seismogram_uses_miniseed(
    monkeypatch: pytest.MonkeyPatch,
    sensor_anmo: MiniSensor,
    channel_anmo: ChannelIdentity,
    event_maule: MiniEvent,
    reference_event_assets: dict[str, Path],
) -> None:
    fields_seen: dict[str, object] = {}

    def fake_http_get(url: str, fields: dict[str, object], **kwargs: object) -> bytes:
        fields_seen.update(fields)
        return reference_event_assets["mseed_bhz"].read_bytes()

    monkeypatch.setattr("pysmo.tools.web.http_get", fake_http_get)

    project = PysmoProject(
        entries=[
            ProjectEntry(sensor=sensor_anmo, channel=channel_anmo, event=event_maule)
        ],
        window=phase_window(),
    )
    seismogram = project.seismogram(channel_anmo, event_maule)

    assert fields_seen["format"] == "miniseed"
    assert isinstance(seismogram, MiniSeismogram)
    assert len(seismogram.data) > 0


@pytest.mark.real_web_request
def test_default_fetch_seismogram_live(
    sensor_anmo: MiniSensor, channel_anmo: ChannelIdentity, event_maule: MiniEvent
) -> None:
    project = PysmoProject(
        entries=[
            ProjectEntry(sensor=sensor_anmo, channel=channel_anmo, event=event_maule)
        ],
        seismogram_transform=identity_transform,
    )
    seismogram = project.seismogram(channel_anmo, event_maule)
    assert len(seismogram.data) > 0


class TestProjectResolutionContextDigest:
    def test_digest_stable_across_fetch_seismogram_swap(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        d1 = project.resolution_context_digest

        project.fetch_seismogram = other_fake_fetch_seismogram
        assert project.resolution_context_digest == d1

    def test_digest_changes_on_window_swap(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(phase="P"),
        )
        d1 = project.resolution_context_digest

        project.window = phase_window(phase="S")
        assert project.resolution_context_digest != d1

    def test_digest_changes_on_transform_swap(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=[
                ProjectEntry(
                    sensor=sensor_anmo, channel=channel_anmo, event=event_maule
                )
            ],
            seismogram_transform=identity_transform,
            fetch_seismogram=fake_fetch_seismogram,
            window=phase_window(),
        )
        d1 = project.resolution_context_digest

        project.seismogram_transform = other_identity_transform
        assert project.resolution_context_digest != d1


class TestBuildEntries:
    def test_full_cross_product_when_no_predicate(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
        event_other: MiniEvent,
    ) -> None:
        entries = build_entries(
            [(sensor_anmo, channel_anmo), (sensor_cacb, channel_cacb)],
            [event_maule, event_other],
        )
        assert len(entries) == 4
        # channels-outer, events-inner
        assert [(e.channel, e.event) for e in entries] == [
            (channel_anmo, event_maule),
            (channel_anmo, event_other),
            (channel_cacb, event_maule),
            (channel_cacb, event_other),
        ]

    def test_predicate_filters_pairs(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entries = build_entries(
            [(sensor_anmo, channel_anmo), (sensor_cacb, channel_cacb)],
            [event_maule],
            lambda s, e: s.identity.station.network_code == "IU",
        )
        assert [e.channel for e in entries] == [channel_anmo]

    def test_empty_inputs(
        self, sensor_anmo: MiniSensor, channel_anmo: ChannelIdentity
    ) -> None:
        assert build_entries([(sensor_anmo, channel_anmo)], []) == []

    def test_accepts_generators(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        entries = build_entries(
            (pair for pair in [(sensor_anmo, channel_anmo)]),
            (e for e in [event_maule]),
        )
        assert len(entries) == 1

    def test_project_from_build_entries(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=build_entries([(sensor_anmo, channel_anmo)], [event_maule]),
            seismogram_transform=identity_transform,
        )
        assert project.events == [event_maule]
        assert project.channels == [channel_anmo]

    def test_incremental_growth_keeps_warm_cache(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=build_entries([(sensor_anmo, channel_anmo)], [event_maule]),
            fetch_seismogram=fake_fetch_seismogram,
            seismogram_transform=identity_transform,
            window=phase_window(),
        )
        first = project.seismogram(channel_anmo, event_maule)

        project.entries.extend(
            build_entries([(sensor_cacb, channel_cacb)], [event_maule])
        )

        assert project.seismogram(channel_anmo, event_maule) is first
        second = project.seismogram(channel_cacb, event_maule)
        assert second is not first

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda entries, extra: entries.append(extra),
            lambda entries, extra: entries.extend([extra]),
            lambda entries, extra: entries.insert(0, extra),
            lambda entries, extra: entries.__setitem__(
                slice(1, 1), [extra]
            ),  # splice, keep both originals
            lambda entries, extra: entries.reverse(),
            lambda entries, extra: entries.sort(key=lambda e: e.channel.channel_code),
        ],
    )
    def test_in_place_entries_mutation_never_stales_the_cache(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
        mutate: "object",
    ) -> None:
        project = PysmoProject(
            entries=build_entries(
                [(sensor_anmo, channel_anmo), (sensor_cacb, channel_cacb)],
                [event_maule],
            ),
            fetch_seismogram=fake_fetch_seismogram,
            seismogram_transform=identity_transform,
            window=phase_window(),
        )
        anmo_result = project.seismogram(channel_anmo, event_maule)
        cacb_result = project.seismogram(channel_cacb, event_maule)
        FETCH_CALLS.clear()

        # a fresh, non-colliding entry (event-less window on ANMO)
        extra = ProjectEntry[MiniSensor, MiniEvent](
            sensor=sensor_anmo,
            channel=channel_anmo,
            starttime="2024-01-01T00:00:00Z",
            endtime="2024-01-01T00:01:00Z",
        )
        mutate(project.entries, extra)  # type: ignore[operator]

        # every entry still present resolves from cache, no re-fetch
        assert project.seismogram(channel_anmo, event_maule) is anmo_result
        assert project.seismogram(channel_cacb, event_maule) is cacb_result
        assert FETCH_CALLS == []

    def test_removing_an_entry_orphans_its_cached_result(
        self,
        sensor_anmo: MiniSensor,
        channel_anmo: ChannelIdentity,
        sensor_cacb: MiniSensor,
        channel_cacb: ChannelIdentity,
        event_maule: MiniEvent,
    ) -> None:
        project = PysmoProject(
            entries=build_entries(
                [(sensor_anmo, channel_anmo), (sensor_cacb, channel_cacb)],
                [event_maule],
            ),
            fetch_seismogram=fake_fetch_seismogram,
            seismogram_transform=identity_transform,
            window=phase_window(),
        )
        project.fetch_all()

        del project.entries[0]  # drop the ANMO entry

        with pytest.raises(KeyError):
            project.seismogram(channel_anmo, event_maule)
        # the surviving entry is untouched
        assert project.seismogram(channel_cacb, event_maule) is not None


def _mini_seismogram_transform[TSensor: Sensor, TEvent: Event](
    seismogram: Seismogram, context: FetchContext[TSensor, TEvent]
) -> MiniSeismogram:
    return MiniSeismogram(
        begin_time=seismogram.begin_time,
        delta=seismogram.delta,
        data=seismogram.data,
    )


def _static_typing_checks(
    events: list[MiniEvent], channels: list[tuple[MiniSensor, ChannelIdentity]]
) -> None:
    """Compile-time only (pytest-mypy): generic parameters infer from construction.

    Never called — mypy fails the run if any assignment below widens. No
    annotations on `entries` / `project`: inference alone must produce the
    concrete parameters, including `TSeismogram` from the default transform.
    """
    entries = build_entries(channels, events)
    entries_typed: list[ProjectEntry[MiniSensor, MiniEvent]] = entries

    project = PysmoProject(entries=entries)
    project_typed: PysmoProject[MiniSensor, MiniEvent, MiniSeismogram] = project

    narrowed_events: list[MiniEvent] = project.events
    narrowed_sensors: list[MiniSensor] = project.sensors
    fetched: list[MiniSeismogram] = project.seismograms_for(events[0])
    custom = PysmoProject(
        entries=entries, seismogram_transform=_mini_seismogram_transform
    )
    custom_typed: PysmoProject[MiniSensor, MiniEvent, MiniSeismogram] = custom
    _ = (
        entries_typed,
        project_typed,
        narrowed_events,
        narrowed_sensors,
        fetched,
        custom_typed,
    )
