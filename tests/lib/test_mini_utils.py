from pysmo import (
    Channel,
    ChannelCode,
    Event,
    Location,
    MiniChannel,
    MiniChannelCode,
    MiniEvent,
    MiniLocation,
    MiniOrientation,
    MiniSeismogram,
    MiniSensor,
    MiniSensorCode,
    MiniStation,
    MiniStationCode,
    Orientation,
    Seismogram,
    SensorCode,
    Station,
    StationCode,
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


def test_proto2mini_code_protocols_are_one_to_many() -> None:
    """Each full Mini class also satisfies its level's code protocol."""
    from pysmo.lib.mini_utils import proto2mini

    assert set(proto2mini(StationCode)) == {MiniStation, MiniStationCode}
    assert set(proto2mini(SensorCode)) == {MiniSensor, MiniSensorCode}
    assert set(proto2mini(ChannelCode)) == {MiniChannel, MiniChannelCode}


def test_proto2mini_channel_matches_by_name_only() -> None:
    """Channel and ChannelCode have the same member names, so the name-based
    check also matches MiniChannelCode to Channel. Only a type checker sees
    the difference in `sensor`."""
    from pysmo.lib.mini_utils import proto2mini

    assert set(proto2mini(Channel)) == {MiniChannel, MiniChannelCode}


def test_matching_pysmo_types_codes_only_channel_matches_channel() -> None:
    """The reverse of the above: a codes-only channel also matches Channel."""
    from pysmo.lib.mini_utils import matching_pysmo_types

    code = MiniChannelCode.from_codes(
        network="IU", name="ANMO", location="00", channel="BHZ"
    )
    assert set(matching_pysmo_types(code)) == {Channel, ChannelCode}
    assert not hasattr(code.sensor, "latitude")


def test_matching_pysmo_types_ministation_includes_stationcode() -> None:
    from pysmo.lib.mini_utils import matching_pysmo_types

    station = MiniStation(network="BL", name="CACB", latitude=-21.68, longitude=-46.73)
    assert set(matching_pysmo_types(station)) == {Station, StationCode, Location}


def test_matching_pysmo_types_ministationcode_is_stationcode_only() -> None:
    from pysmo.lib.mini_utils import matching_pysmo_types

    code = MiniStationCode(network="BL", name="CACB")
    assert set(matching_pysmo_types(code)) == {StationCode}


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
