"""Tests for project entry digests and the resolution context digest."""

import functools
import re
from pathlib import Path
from typing import Any

import attrs
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from pysmo import MiniEvent, MiniSeismogram, MiniSensor, Seismogram
from pysmo.lib.identities import ChannelIdentity
from pysmo.tools.project import (
    FetchContext,
    PhaseWindow,
    ProjectEntry,
    PysmoProject,
    callable_digest,
    entry_digest,
    resolution_context_digest,
)
from pysmo.tools.traveltime import travel_times
from tests._identities import mini_sensor


def dummy_func(x: Any) -> Any:
    return x


def dummy_transform(seis: Seismogram, ctx: FetchContext[Any, Any]) -> Seismogram:
    return seis


def dummy_fetch(
    channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
) -> Seismogram:
    return MiniSeismogram(begin_time=starttime, delta=pd.Timedelta(seconds=1), data=[])


def another_dummy_fetch(
    channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
) -> Seismogram:
    return MiniSeismogram(begin_time=starttime, delta=pd.Timedelta(seconds=1), data=[])


type ProjectT = PysmoProject[MiniSensor, MiniEvent, MiniSeismogram]


@attrs.define
class AttrsTransform:
    corner: float
    order: int = 4


@attrs.define
class AttrsFetcherWithPath:
    db_path: Path
    max_bytes: int | None = None

    def __call__(
        self, channel: ChannelIdentity, starttime: pd.Timestamp, endtime: pd.Timestamp
    ) -> Seismogram:
        return MiniSeismogram(
            begin_time=starttime, delta=pd.Timedelta(seconds=1), data=[]
        )


@attrs.define
class DuckEvent:
    latitude: float
    longitude: float
    depth: float
    time: pd.Timestamp


def _entry(
    *, location_code: str = "00", channel_code: str = "BHZ", **kwargs: Any
) -> ProjectEntry[MiniSensor, Any]:
    """An entry for a channel of IU.ANMO, with the given event or window."""
    sensor = mini_sensor(
        "IU", "ANMO", location_code, latitude=34.9459, longitude=-106.4571
    )
    channel = ChannelIdentity(sensor=sensor.identity, channel_code=channel_code)
    return ProjectEntry(sensor=sensor, channel=channel, **kwargs)


_MAULE = MiniEvent(
    latitude=-36.122,
    longitude=-72.898,
    depth=22900.0,
    time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
)

_T0 = pd.Timestamp("2020-01-01T00:00:00Z")
_T1 = pd.Timestamp("2020-01-01T00:10:00Z")


class TestEntryDigest:
    def test_identical_natural_keys_produce_equal_digest(self) -> None:
        t = pd.Timestamp("2010-02-27T06:34:11.53Z")
        event1 = MiniEvent(latitude=-36.122, longitude=-72.898, depth=22900.0, time=t)
        event2 = MiniEvent(latitude=-36.122, longitude=-72.898, depth=22900.0, time=t)

        entry1 = _entry(event=event1)
        entry2 = _entry(event=event2)

        assert entry1.digest == entry2.digest
        assert entry1.digest_components == entry2.digest_components
        assert entry_digest(entry1) == entry1.digest

    def test_channel_must_belong_to_sensor(self) -> None:
        entry = _entry(starttime=_T0, endtime=_T1)
        other = mini_sensor("IU", "COLA", "00", latitude=64.9, longitude=-147.8)
        with pytest.raises(ValueError, match="is not recorded by sensor"):
            ProjectEntry(
                sensor=other, channel=entry.channel, starttime=_T0, endtime=_T1
            )

    def test_digest_is_memoised_and_reset_on_field_change(self) -> None:
        entry = _entry(starttime=_T0, endtime=_T1)
        first = entry.digest
        assert entry.digest is first  # same object: memoised, not recomputed

        entry.endtime = pd.Timestamp("2020-01-01T00:20:00Z")
        assert entry.digest != first  # components changed, cache recomputed

        before_checksum = entry.digest
        entry.checksum = "sha256:deadbeef"
        assert entry.digest == before_checksum  # checksum is not digest-relevant

    def test_digest_recomputes_when_a_nested_field_is_mutated(self) -> None:
        event = MiniEvent(
            latitude=-36.122,
            longitude=-72.898,
            depth=22900.0,
            time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
        )
        entry = _entry(event=event)
        before = entry.digest

        entry.event = event
        event.latitude = 0.0  # mutate the nested event, not the field
        assert entry.digest != before

    def test_digest_is_stable(self) -> None:
        # Changing this digest invalidates every digest users have stored.
        assert _entry(event=_MAULE).digest == (
            "v2:100c83a083853b626a10e990aaa7f98fb0a8b98d68975aa2b3331e29484cfa82"
        )

    def test_digest_format(self) -> None:
        entry = _entry(event=_MAULE)
        assert re.match(r"^v2:[0-9a-f]{64}$", entry.digest) is not None
        assert entry.digest.startswith("v2:")
        assert len(entry.digest) == 67

    def test_lat_lon_jitter_tolerance(self) -> None:
        t = pd.Timestamp("2010-02-27T06:34:11.53Z")
        base_event = MiniEvent(
            latitude=-36.1220, longitude=-72.8980, depth=22900.0, time=t
        )
        # Nudge within precision (< 5e-5 deg): rounds to same 4 decimal places
        nudged_event = MiniEvent(
            latitude=-36.12204, longitude=-72.89803, depth=22900.0, time=t
        )
        # Nudge beyond precision: changes 4th decimal place
        past_event = MiniEvent(
            latitude=-36.1221, longitude=-72.8980, depth=22900.0, time=t
        )

        base_entry = _entry(event=base_event)
        assert base_entry.digest == _entry(event=nudged_event).digest
        assert base_entry.digest != _entry(event=past_event).digest

    def test_depth_jitter_tolerance(self) -> None:
        t = pd.Timestamp("2010-02-27T06:34:11.53Z")
        base_event = MiniEvent(
            latitude=-36.1220, longitude=-72.8980, depth=10000.0, time=t
        )
        # Nudge within 50 m quantum: rounds to 10000.0
        nudged_event = MiniEvent(
            latitude=-36.1220, longitude=-72.8980, depth=10040.0, time=t
        )
        # Nudge past quantum: rounds to 10100.0
        past_event = MiniEvent(
            latitude=-36.1220, longitude=-72.8980, depth=10060.0, time=t
        )

        base_entry = _entry(event=base_event)
        assert base_entry.digest == _entry(event=nudged_event).digest
        assert base_entry.digest != _entry(event=past_event).digest

    def test_origin_time_nudged_by_one_nanosecond_changes_digest(self) -> None:
        t0 = pd.Timestamp("2010-02-27T06:34:11.530000000Z")
        t1 = pd.Timestamp("2010-02-27T06:34:11.530000001Z")
        event0 = MiniEvent(
            latitude=-36.1220, longitude=-72.8980, depth=22900.0, time=t0
        )
        event1 = MiniEvent(
            latitude=-36.1220, longitude=-72.8980, depth=22900.0, time=t1
        )

        assert _entry(event=event0).digest != _entry(event=event1).digest

    def test_location_code_canonicalisation(self) -> None:
        e_blank = _entry(location_code="", event=_MAULE)
        e_padded = _entry(location_code="  ", event=_MAULE)
        e_dashes = _entry(location_code="--", event=_MAULE)
        e_spaced_zero = _entry(location_code=" 0 ", event=_MAULE)
        e_zero_zero = _entry(location_code="00", event=_MAULE)

        assert e_blank.digest == e_padded.digest == e_dashes.digest
        assert e_blank.digest_components["channel"]["location_code"] == ""
        assert e_spaced_zero.digest_components["channel"]["location_code"] == "0"
        assert e_zero_zero.digest != e_blank.digest
        assert e_zero_zero.digest != e_spaced_zero.digest

    def test_eventless_entry_with_explicit_window(self) -> None:
        t0 = pd.Timestamp("2020-01-01T00:00:00Z")
        t1 = pd.Timestamp("2020-01-01T01:00:00Z")
        t2 = pd.Timestamp("2020-01-01T02:00:00Z")

        entry1 = _entry(starttime=t0, endtime=t1)
        entry2 = _entry(starttime=t0, endtime=t2)

        assert entry1.digest_components["event"] is None
        assert entry1.digest_components["window"] == {
            "starttime_ns": t0.value,
            "endtime_ns": t1.value,
        }
        assert entry1.digest != entry2.digest

    def test_integer_coordinates_match_float_equivalents(self) -> None:
        t = pd.Timestamp("2020-01-01T00:00:00Z")
        float_event = MiniEvent(latitude=12.0, longitude=34.0, depth=10000.0, time=t)
        # A duck-typed Event exposing integer coordinates.
        int_event = DuckEvent(latitude=12, longitude=34, depth=10000, time=t)

        assert _entry(event=float_event).digest == _entry(event=int_event).digest

    def test_negative_zero_normalisation(self) -> None:
        t = pd.Timestamp("2020-01-01T00:00:00Z")
        event_neg = MiniEvent(latitude=-0.0, longitude=-0.0, depth=-0.0, time=t)
        event_pos = MiniEvent(latitude=0.0, longitude=0.0, depth=0.0, time=t)

        entry_neg = _entry(event=event_neg)
        entry_pos = _entry(event=event_pos)

        assert entry_neg.digest == entry_pos.digest
        assert entry_neg.digest_components["event"] == {
            "latitude": 0.0,
            "longitude": 0.0,
            "depth_m": 0.0,
            "time_ns": t.value,
        }


class TestCallableDigest:
    def test_top_level_function(self) -> None:
        cid = callable_digest(dummy_func)
        assert cid == f"func:{dummy_func.__module__}:{dummy_func.__qualname__}"

    def test_functools_partial(self) -> None:
        p1 = functools.partial(travel_times, model="ak135")
        p2 = functools.partial(travel_times, model="ak135")
        p3 = functools.partial(travel_times, model="iasp91")

        cid1 = callable_digest(p1)
        cid2 = callable_digest(p2)
        cid3 = callable_digest(p3)

        assert cid1 == cid2
        assert cid1 != cid3
        assert cid1.startswith("partial:func:")
        assert "ak135" in cid1

    def test_attrs_instance(self) -> None:
        inst1 = AttrsTransform(corner=1.0, order=4)
        inst2 = AttrsTransform(corner=1.0, order=4)
        inst3 = AttrsTransform(corner=2.0, order=4)

        cid1 = callable_digest(inst1)
        cid2 = callable_digest(inst2)
        cid3 = callable_digest(inst3)

        assert cid1 == cid2
        assert cid1 != cid3
        assert cid1.startswith("attrs:")

    def test_attrs_instance_with_path_field(self) -> None:
        inst1 = AttrsFetcherWithPath(db_path=Path("/data/archive.sqlite"))
        inst2 = AttrsFetcherWithPath(db_path=Path("/data/archive.sqlite"))
        inst3 = AttrsFetcherWithPath(db_path=Path("/data/other.sqlite"))

        assert callable_digest(inst1) == callable_digest(inst2)
        assert callable_digest(inst1) != callable_digest(inst3)
        assert callable_digest(inst1).startswith("attrs:")

    def test_attrs_instance_with_nested_callable_field(self) -> None:
        # PhaseWindow holds `travel_time_backend` as a functools.partial,
        # which `_prepare_json_value` cannot reduce; the attrs branch must
        # recurse into it.
        base = PhaseWindow()
        assert callable_digest(base) == callable_digest(PhaseWindow())
        swapped = PhaseWindow(
            travel_time_backend=functools.partial(travel_times, model="ak135")
        )
        assert callable_digest(swapped) != callable_digest(base)
        assert callable_digest(base).startswith("attrs:")

    def test_unsupported_callables_raise_type_error(self) -> None:
        # Lambda
        with pytest.raises(TypeError, match="Closures and lambdas are not supported"):
            callable_digest(lambda x: x)

        # Local function / closure
        def local_fn() -> None:
            pass

        with pytest.raises(TypeError, match="Closures and lambdas are not supported"):
            callable_digest(local_fn)

        # Class itself
        with pytest.raises(TypeError, match="Classes are not supported"):
            callable_digest(AttrsTransform)

        # Bound method
        class Plain:
            def method(self) -> None:
                pass

        obj = Plain()
        with pytest.raises(TypeError, match="bound method"):
            callable_digest(obj.method)

        # Non-callable non-attrs
        with pytest.raises(TypeError, match="must be a top-level function"):
            callable_digest("not-a-callable")


class TestResolutionContextDigest:
    def test_format_and_stability(self) -> None:
        project: ProjectT = PysmoProject()
        digest = resolution_context_digest(project)
        assert re.match(r"^rc2:[0-9a-f]{64}$", digest) is not None
        assert digest.startswith("rc2:")
        assert len(digest) == 68

    def test_digest_changes_on_relevant_parameters(self) -> None:
        p1: ProjectT = PysmoProject(window=PhaseWindow(phase="P"))
        d1 = resolution_context_digest(p1)

        p2: ProjectT = PysmoProject(window=PhaseWindow(phase="S"))
        assert resolution_context_digest(p2) != d1

        p3: ProjectT = PysmoProject(
            window=PhaseWindow(pre_pick=pd.Timedelta(minutes=-3))
        )
        assert resolution_context_digest(p3) != d1

        p4: ProjectT = PysmoProject(
            window=PhaseWindow(post_pick=pd.Timedelta(minutes=10))
        )
        assert resolution_context_digest(p4) != d1

        p5: ProjectT = PysmoProject(
            window=PhaseWindow(
                travel_time_backend=functools.partial(travel_times, model="ak135")
            )
        )
        assert resolution_context_digest(p5) != d1

        p6: PysmoProject[MiniSensor, MiniEvent, Seismogram] = PysmoProject(
            seismogram_transform=dummy_transform
        )
        assert resolution_context_digest(p6) != d1

    def test_digest_excludes_fetch_seismogram(self) -> None:
        p1: ProjectT = PysmoProject(fetch_seismogram=dummy_fetch)
        p2: ProjectT = PysmoProject(fetch_seismogram=another_dummy_fetch)
        assert resolution_context_digest(p1) == resolution_context_digest(p2)

    @given(st.text() | st.none(), st.text() | st.none())
    def test_digest_excludes_name(self, name_a: str | None, name_b: str | None) -> None:
        p1: ProjectT = PysmoProject(name=name_a)
        p2: ProjectT = PysmoProject(name=name_b)
        assert resolution_context_digest(p1) == resolution_context_digest(p2)
