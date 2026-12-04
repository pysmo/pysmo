from datetime import UTC

import attrs
import numpy.testing as npt
import pandas as pd
import pytest

from pysmo import (
    MiniResponseStage,
    MiniSeismogram,
    MiniSensor,
    MiniStagedResponse,
    MiniStation,
)
from pysmo.classes import SAC
from tests._identities import mini_sensor


class TestUtilsFunctions:
    def test_clone_to_mini(
        self, sac_instance: SAC, mini_seismogram: MiniSeismogram
    ) -> None:
        from pysmo.functions import clone_to_mini

        # clone miniseis
        mini_clone = clone_to_mini(MiniSeismogram, mini_seismogram)
        assert mini_clone.begin_time == mini_seismogram.begin_time
        assert mini_clone.delta == mini_seismogram.delta
        npt.assert_equal(mini_clone.data, mini_seismogram.data)

        # clone sac with updated begin_time
        now = pd.Timestamp.now(UTC)
        mini_clone = clone_to_mini(
            MiniSeismogram, sac_instance.seismogram, update={"begin_time": now}
        )
        assert mini_clone.begin_time == now
        assert mini_clone.delta == sac_instance.seismogram.delta
        npt.assert_equal(mini_clone.data, sac_instance.seismogram.data)

        # try wrong type
        with pytest.raises(AttributeError):
            mini_clone = clone_to_mini(MiniStation, mini_seismogram)  # type: ignore

    def test_clone_to_mini_source_missing_factory_field(self) -> None:
        """A source lacking a factory-defaulted field gets the factory's value, not a Factory object."""
        from types import SimpleNamespace

        from pysmo.functions import clone_to_mini

        # no `data` attribute; MiniSeismogram.data has factory=lambda: np.array([])
        source = SimpleNamespace(
            begin_time=pd.Timestamp("2020-01-01", tz=UTC),
            delta=pd.Timedelta(seconds=1),
        )
        clone = clone_to_mini(MiniSeismogram, source)  # type: ignore[type-var]
        assert len(clone.data) == 0

    def test_copy_from_mini(self, sac_instance: SAC) -> None:
        from pysmo.functions import clone_to_mini, copy_from_mini

        mini_station = clone_to_mini(MiniStation, sac_instance.station)
        assert mini_station.latitude == sac_instance.station.latitude
        mini_station.latitude /= 2
        assert mini_station.latitude != sac_instance.station.latitude
        copy_from_mini(mini_station, sac_instance.station)
        assert mini_station.latitude == sac_instance.station.latitude

        copy_from_mini(mini_station, sac_instance.station, update={"latitude": 0})
        assert sac_instance.station.latitude == 0

        with pytest.raises(AttributeError):
            copy_from_mini(mini_station, sac_instance.seismogram)  # type: ignore

    def test_clone_to_mini_clones_nested_types(self, sac_instance: SAC) -> None:
        from pysmo.functions import clone_to_mini

        sensor = clone_to_mini(MiniSensor, sac_instance.sensor)
        assert isinstance(sensor.station, MiniStation)
        assert sensor.identity == sac_instance.sensor.identity
        sensor.station.elevation = 0.0
        assert sac_instance.station.elevation != 0.0

    def test_clone_to_mini_keeps_normalised_identities(self) -> None:
        from pysmo.classes import StationXML
        from pysmo.functions import clone_to_mini

        xml = b"""<?xml version="1.0"?>
<FDSNStationXML xmlns="http://www.fdsn.org/xml/station/1">
  <Network code="IU ">
    <Station code=" ANMO">
      <Latitude>34.9</Latitude><Longitude>-106.5</Longitude>
      <Channel code=" BHZ" locationCode="--" startDate="2000-01-01T00:00:00">
        <Latitude>34.95</Latitude><Longitude>-106.46</Longitude>
      </Channel>
    </Station>
  </Network>
</FDSNStationXML>
"""
        epoch = StationXML.from_bytes(xml)
        sensor = clone_to_mini(MiniSensor, epoch.sensor)
        assert str(sensor.identity) == "IU.ANMO."
        assert sensor.station.identity == sensor.identity.station

    def test_mini_to_mini_round_trip(self) -> None:
        from pysmo.functions import clone_to_mini, copy_from_mini

        sensor = mini_sensor("IU", "ANMO", "00", latitude=5, longitude=6)
        sensor.depth = 10
        clone = clone_to_mini(MiniSensor, sensor)
        assert clone == sensor
        assert clone.station is not sensor.station

        target = mini_sensor("IU", "COLA", "10", latitude=9, longitude=9)
        copy_from_mini(sensor, target)
        assert target == sensor

    def test_copy_from_mini_copies_list_items(self) -> None:
        from pysmo.functions import copy_from_mini

        def response(numerator: list[float]) -> MiniStagedResponse:
            stage = MiniResponseStage(
                input_sample_rate=40.0, decimation_factor=1, numerator=numerator
            )
            return MiniStagedResponse(
                poles=[],
                zeros=[],
                overall_sensitivity=1.0,
                reference_sensitivity=1.0,
                input_units="m/s",
                stages=[stage],
            )

        source, target = response([1.0]), response([2.0])
        copy_from_mini(source, target)
        assert target.stages == source.stages
        assert target.stages[0] is not source.stages[0]

    def test_clone_to_mini_clones_list_items(self) -> None:
        from pysmo.functions import clone_to_mini

        stage = MiniResponseStage(
            input_sample_rate=40.0, decimation_factor=1, numerator=[1.0]
        )
        response = MiniStagedResponse(
            poles=[],
            zeros=[],
            overall_sensitivity=1.0,
            reference_sensitivity=1.0,
            input_units="m/s",
            stages=[stage],
        )
        clone = clone_to_mini(MiniStagedResponse, response)
        assert clone.stages == response.stages
        assert clone.stages[0] is not stage

    def test_copy_from_mini_copies_into_nested_objects(self, sac_instance: SAC) -> None:
        from pysmo.functions import clone_to_mini, copy_from_mini

        sensor = clone_to_mini(MiniSensor, sac_instance.sensor)
        sensor.identity = attrs.evolve(sensor.identity, location_code="10")
        # SAC sensor and station share one location, and the sensor is written last.
        sensor.latitude = 12.5
        station_view = sac_instance.station
        copy_from_mini(sensor, sac_instance.sensor)
        assert sac_instance.sensor.station is station_view
        assert sac_instance.native.khole == "10"
        assert sac_instance.native.stla == 12.5
