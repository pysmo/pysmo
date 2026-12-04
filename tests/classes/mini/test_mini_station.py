import pytest

from pysmo import MiniStation
from pysmo.lib.identities import StationIdentity


class TestMiniStation:
    def test_create_instance(self) -> None:
        with pytest.raises(TypeError):
            MiniStation()  # type: ignore[call-arg]
        identity = StationIdentity(network_code="nt", station_code="stat")
        station = MiniStation(identity=identity, latitude=1.1, longitude=2.2)
        assert station.identity == identity
        assert station.latitude == 1.1
        assert station.longitude == 2.2
        assert station.elevation is None

    def test_change_attributes(self, station: MiniStation) -> None:
        station.identity = StationIdentity(network_code="n2", station_code="ANMO")
        assert station.identity.network_code == "n2"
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

    def test_identity_type_checked(self, station: MiniStation) -> None:
        with pytest.raises(TypeError):
            station.identity = ("IU", "ANMO")  # type: ignore[assignment]
