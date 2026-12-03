import pytest

from pysmo import MiniStation


class TestMiniStation:
    def test_create_instance(self) -> None:
        with pytest.raises(TypeError):
            MiniStation()  # type: ignore[call-arg]
        station = MiniStation(network="nt", name="stat", latitude=1.1, longitude=2.2)
        assert station.name == "stat"
        assert station.latitude == 1.1
        assert station.longitude == 2.2
        assert station.elevation is None

    def test_change_attributes(self, station: MiniStation) -> None:
        station.network = "n2"
        assert station.network == "n2"
        with pytest.raises(ValueError):
            station.elevation = "abc"  # type: ignore[assignment]
        station.elevation = 123
        assert station.elevation == 123
        assert isinstance(station.elevation, float)
        station.latitude = -90
        station.latitude = 90
        assert station.latitude == 90
        with pytest.raises(ValueError):
            station.latitude = -91
        with pytest.raises(ValueError):
            station.latitude = 91
        station.longitude = -180  # the antimeridian, canonicalised to +180
        assert station.longitude == 180
        with pytest.raises(ValueError):
            station.longitude = 181

    @pytest.mark.parametrize("field", ["network", "name"])
    @pytest.mark.parametrize("bad", ["", " IU", "IU "])
    def test_code_validation(self, station: MiniStation, field: str, bad: str) -> None:
        with pytest.raises(ValueError):
            setattr(station, field, bad)

    def test_no_upper_length_limit(self, station: MiniStation) -> None:
        station.network = "XXXXXXXX"
        station.name = "LONGNAME"
        assert station.network == "XXXXXXXX"
