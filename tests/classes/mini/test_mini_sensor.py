import attrs
import pytest

from pysmo import MiniSensor, MiniStation, MiniStationCode, sensor_key


class TestMiniSensor:
    def test_location_is_required(self, station: MiniStation) -> None:
        with pytest.raises(TypeError):
            MiniSensor(location="00", station=station)  # type: ignore[call-arg]

    def test_create_instance(self, station: MiniStation) -> None:
        sensor = MiniSensor(
            location="10",
            station=station,
            latitude=34.95,
            longitude=-106.46,
            elevation=1700,
            depth=100,
        )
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

    def test_location_codes(self, sensor: MiniSensor) -> None:
        with pytest.raises(ValueError):
            attrs.evolve(sensor, location="  ")
        dashes = attrs.evolve(sensor, location="--")
        assert dashes.location == "--"
        assert sensor_key(dashes) == ("IU", "ANMO", "")

    def test_value_equality(self, sensor: MiniSensor) -> None:
        assert attrs.evolve(sensor) == sensor
        assert attrs.evolve(sensor, location="10") != sensor

    def test_unhashable(self, sensor: MiniSensor) -> None:
        with pytest.raises(TypeError):
            hash(sensor)

    def test_station_type_checked(self) -> None:
        code = MiniStationCode(network="IU", name="ANMO")
        with pytest.raises(TypeError):
            MiniSensor(
                location="00",
                station=code,  # type: ignore[arg-type]
                latitude=1,
                longitude=2,
            )
