# flake8: noqa: E402
"""Pysmo protocol classes and their minimal implementations.

--8<-- [start:in-the-box]
The [`pysmo`][] base namespace provides protocol classes used as type hints
and a minimal reference implementation ("Mini class") for each protocol.
The protocols define common seismological data structures such as locations,
seismic events, stations, and seismograms.

Each Mini class is a concrete [`attrs`][] class that implements exactly the
attributes required by its protocol. Mini classes are named by prefixing
"Mini" to the protocol name (e.g. [`MiniSeismogram`][pysmo.MiniSeismogram]
implements the [`Seismogram`][pysmo.Seismogram] protocol).
--8<-- [end:in-the-box]

Classes, functions, and other tools that operate on pysmo types are provided
by the [`pysmo.classes`][], [`pysmo.functions`][], and [`pysmo.tools`][]
subpackages.
"""

from importlib.metadata import version

from ._types import (
    Channel,
    ChannelCode,
    Event,
    Location,
    MiniChannel,
    MiniChannelCode,
    MiniEvent,
    MiniLocation,
    MiniOrientation,
    MiniResponse,
    MiniResponseStage,
    MiniSeismogram,
    MiniSensor,
    MiniSensorCode,
    MiniStagedResponse,
    MiniStation,
    MiniStationCode,
    Orientation,
    Response,
    ResponseStage,
    Seismogram,
    Sensor,
    SensorCode,
    StagedResponse,
    Station,
    StationCode,
    channel_key,
    instrument_key,
    sensor_key,
    station_key,
)
from ._utils import export_module_names

__version__ = version("pysmo")

type _BaseProto = (
    Seismogram
    | Station
    | StationCode
    | Sensor
    | SensorCode
    | Channel
    | ChannelCode
    | Event
    | Location
    | Orientation
    | Response
    | StagedResponse
    | ResponseStage
)
type _BaseMini = (
    MiniSeismogram
    | MiniStation
    | MiniStationCode
    | MiniSensor
    | MiniSensorCode
    | MiniChannel
    | MiniChannelCode
    | MiniEvent
    | MiniLocation
    | MiniOrientation
    | MiniResponse
    | MiniStagedResponse
    | MiniResponseStage
)


__all__ = [
    "Channel",
    "ChannelCode",
    "Event",
    "Location",
    "MiniChannel",
    "MiniChannelCode",
    "MiniEvent",
    "MiniLocation",
    "MiniOrientation",
    "MiniResponse",
    "MiniResponseStage",
    "MiniSeismogram",
    "MiniSensor",
    "MiniSensorCode",
    "MiniStagedResponse",
    "MiniStation",
    "MiniStationCode",
    "Orientation",
    "Response",
    "ResponseStage",
    "Seismogram",
    "Sensor",
    "SensorCode",
    "StagedResponse",
    "Station",
    "StationCode",
    "channel_key",
    "instrument_key",
    "sensor_key",
    "station_key",
]


export_module_names(globals(), __name__)
