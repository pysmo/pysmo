import attrs
import pytest

from pysmo import MiniSensor, MiniStation
from pysmo.lib.identities import SensorIdentity, StationIdentity


class TestMiniSensor:
    def test_location_is_required(self, station: MiniStation) -> None:
        with pytest.raises(TypeError):
            MiniSensor(  # type: ignore[call-arg]
                identity=SensorIdentity(station=station.identity), station=station
            )

    def test_create_instance(self, station: MiniStation) -> None:
        sensor = MiniSensor(
            identity=SensorIdentity(station=station.identity, location_code="10"),
            station=station,
            latitude=34.95,
            longitude=-106.46,
            elevation=1700,
            depth=100,
        )
        assert sensor.identity.location_code == "10"
        assert sensor.latitude == 34.95
        assert sensor.longitude == -106.46
        assert sensor.elevation == 1700.0
        assert sensor.depth == 100.0

    def test_independent_of_station_location(
        self, station: MiniStation, sensor: MiniSensor
    ) -> None:
        station.latitude = 35.0
        assert sensor.latitude == 34.95

    def test_change_attributes(self, sensor: MiniSensor) -> None:
        sensor.longitude = -180  # the antimeridian, canonicalised to +180
        assert sensor.longitude == 180
        sensor.elevation = 1600
        assert sensor.elevation == 1600.0
        sensor.elevation = None
        assert sensor.elevation is None

    @pytest.mark.parametrize(
        ("field", "value"),
        [("latitude", 91), ("latitude", -91), ("longitude", 181), ("depth", "x")],
    )
    def test_setters_validate(
        self, sensor: MiniSensor, field: str, value: float
    ) -> None:
        with pytest.raises(ValueError):
            setattr(sensor, field, value)

    def test_identity_must_match_station(self, station: MiniStation) -> None:
        other = StationIdentity(network_code="IU", station_code="COLA")
        with pytest.raises(ValueError, match="does not belong"):
            MiniSensor(
                identity=SensorIdentity(station=other),
                station=station,
                latitude=1,
                longitude=2,
            )

    def test_setting_identity_or_station_is_checked(self, sensor: MiniSensor) -> None:
        other = StationIdentity(network_code="IU", station_code="COLA")
        with pytest.raises(ValueError, match="does not belong"):
            sensor.identity = SensorIdentity(station=other)
        with pytest.raises(ValueError, match="does not match"):
            sensor.station = MiniStation(identity=other, latitude=1, longitude=2)
        sensor.identity = attrs.evolve(sensor.identity, location_code="10")
        assert sensor.identity.location_code == "10"

    def test_value_equality(self, sensor: MiniSensor) -> None:
        assert attrs.evolve(sensor) == sensor
        assert attrs.evolve(sensor, latitude=0) != sensor

    def test_unhashable(self, sensor: MiniSensor) -> None:
        with pytest.raises(TypeError):
            hash(sensor)

    def test_station_type_checked(self, station: MiniStation) -> None:
        with pytest.raises(TypeError):
            MiniSensor(
                identity=SensorIdentity(station=station.identity),
                station=station.identity,  # type: ignore[arg-type]
                latitude=1,
                longitude=2,
            )
