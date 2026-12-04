from pysmo import (
    Event,
    Location,
    MiniEvent,
    MiniLocation,
    MiniOrientation,
    MiniSeismogram,
    MiniSensor,
    MiniStation,
    Orientation,
    Seismogram,
    Sensor,
    Station,
)


def test_proto2mini() -> None:
    from pysmo.lib.mini_utils import proto2mini

    assert set(proto2mini(Location)) == {
        MiniLocation,
        MiniEvent,
        MiniStation,
        MiniSensor,
    }


def test_proto2mini_covers_disjoint_protocols() -> None:
    """proto2mini must include Minis for each protocol independently.

    Seismogram and Station are disjoint — no Mini satisfies both — so the
    results must be the union of each individual call.
    """
    from pysmo.lib.mini_utils import proto2mini

    seismogram_minis = set(proto2mini(Seismogram))
    station_minis = set(proto2mini(Station))

    assert MiniSeismogram in seismogram_minis
    assert MiniStation in station_minis
    # Sanity check they are indeed disjoint
    assert seismogram_minis.isdisjoint(station_minis)


def test_get_flattened_types_union() -> None:
    """_get_flattened_types must flatten a union into all its members."""
    from pysmo.lib.mini_utils import _get_flattened_types

    type SeismogramOrStation = Seismogram | Station

    result = _get_flattened_types(SeismogramOrStation)
    assert Seismogram in result
    assert Station in result
    assert len(result) == 2


def test_proto2mini_no_duplicates_overlapping_protocols() -> None:
    """Minis satisfying multiple protocols in a union must appear only once."""
    from pysmo.lib.mini_utils import proto2mini

    # MiniEvent satisfies both Location and Event.
    # Passing a union alias exercises the deduplication path in proto2mini.
    type LocOrEvent = Location | Event

    result = proto2mini(LocOrEvent)  # type: ignore[arg-type]
    assert result.count(MiniEvent) == 1


def test_matching_pysmo_types() -> None:
    from pysmo.lib.mini_utils import matching_pysmo_types

    assert set(matching_pysmo_types(MiniEvent)) == {Location, Event}


def test_proto2mini_orientation() -> None:
    from pysmo.lib.mini_utils import matching_pysmo_types, proto2mini

    assert proto2mini(Orientation) == (MiniOrientation,)
    assert matching_pysmo_types(MiniOrientation) == (Orientation,)


def test_proto2mini_sensor_matches_station_by_name() -> None:
    """A Sensor has every member name of a Station, so the name-based check
    matches MiniSensor to Station too."""
    from pysmo.lib.mini_utils import matching_pysmo_types, proto2mini

    assert set(proto2mini(Station)) == {MiniStation, MiniSensor}
    assert set(proto2mini(Sensor)) == {MiniSensor}
    assert set(matching_pysmo_types(MiniSensor)) == {Location, Sensor, Station}
    assert set(matching_pysmo_types(MiniStation)) == {Location, Station}


def test_matching_pysmo_types_is_name_only_not_access() -> None:
    """A member whose getter raises still counts as present (name-based check).

    Mirrors `SacStation` on a SAC file with no station coordinates: it
    structurally matches `Station`/`Location` even though reading `latitude`
    raises.
    """
    from pysmo.lib.mini_utils import matching_pysmo_types

    class BrokenLocation:
        @property
        def latitude(self) -> float:
            raise TypeError("no coordinates")

        @property
        def longitude(self) -> float:
            raise TypeError("no coordinates")

    assert Location in matching_pysmo_types(BrokenLocation())
