"""Predicted body-wave travel times.

[`travel_times`][pysmo.tools.traveltime.travel_times] is the default
source of predicted arrivals wherever pysmo needs them. It computes each
arrival by integrating a velocity model included with pysmo, on every
call rather than from precomputed tables. This is precise and fast enough
for simple tasks, but it does not scale to bulk work, and it covers only
the models in [`Model`][pysmo.tools.traveltime.Model] and the phases in
[`Phase`][pysmo.tools.traveltime.Phase].

[`travel_times`][pysmo.tools.traveltime.travel_times] can be substituted
with any function that takes the same arguments and returns the same
type. [`TravelTimeBackend`][pysmo.tools.traveltime.TravelTimeBackend]
describes that shape.

[`arrivals`][pysmo.tools.traveltime.arrivals] computes the same arrivals
with their ray parameter and incidence angle at the receiver.

Depth is in metres, epicentral distance in degrees, travel times are
[`pandas.Timedelta`][].

[`is_standard_phase`][pysmo.tools.traveltime.is_standard_phase] and
[`standard_phases`][pysmo.tools.traveltime.standard_phases] check phase
names against the IASPEI Standard Seismic Phase List. A standard name is
not necessarily one that can be computed.
"""

from collections.abc import Sequence
from functools import partial

import pandas as pd

from pysmo.tools.traveltime._phases import is_standard_phase, standard_phases
from pysmo.tools.traveltime._solver import solve
from pysmo.tools.traveltime._types import Arrival, Model, Phase, TravelTimeBackend

__all__ = [
    "Arrival",
    "Model",
    "Phase",
    "TravelTimeBackend",
    "arrivals",
    "builtin_backend",
    "is_standard_phase",
    "standard_phases",
    "travel_times",
]


def travel_times(
    *,
    depth: float,
    distance: float,
    phases: Sequence[Phase],
    model: Model = "iasp91",
) -> dict[str, pd.Timedelta]:
    """Predicted travel times for a source–receiver geometry.

    Computed by integrating an included velocity model.

    Args:
        depth: Source depth in metres, positive downwards.
        distance: Epicentral distance in degrees.
        phases: Phase names to compute.
        model: Velocity model.

    Returns:
        Mapping of phase name to travel time. Phases with no arrival at
        the given geometry are omitted.

    Raises:
        ValueError: If `model` is not a supported model, `phases` contains
            an unsupported phase name, `depth` is outside the surface to
            core–mantle boundary range, or `distance` is outside 0 to 180
            degrees.

    Note:
        Each phase is solved on a single turning branch. Where the model
        produces a travel-time triplication (mainly P and S at short
        distances for a shallow source), that branch need not be the
        first arrival.

    Examples:
        `P` and `S` for a 22.9 km deep source at 60°:

        ```python
        >>> from pysmo.tools.traveltime import travel_times
        >>> tt = travel_times(depth=22900.0, distance=60.0, phases=["P", "S"])
        >>> {phase: round(t.total_seconds(), 2) for phase, t in tt.items()}
        {'P': 604.65, 'S': 1096.55}
        >>>
        ```

        A phase-relative fetch window, via
        [`haversine`][pysmo.tools.azdist.haversine] and a class's
        `.fetch()` (e.g.
        [`GeoCsvSeismogram.fetch`][pysmo.classes.GeoCsvSeismogram.fetch]):

        ```python
        >>> import pandas as pd
        >>> from pysmo import MiniEvent, MiniStation
        >>> from pysmo.classes import GeoCsvSeismogram
        >>> from pysmo.lib.identities import (
        ...     ChannelIdentity,
        ...     SensorIdentity,
        ...     StationIdentity,
        ... )
        >>> from pysmo.tools.azdist import haversine
        >>> station = MiniStation(
        ...     identity=StationIdentity(network_code="IU", station_code="ANMO"),
        ...     latitude=34.945981, longitude=-106.457133,
        ... )
        >>> event = MiniEvent(
        ...     latitude=-36.122, longitude=-72.898, depth=22900.0,
        ...     time=pd.Timestamp("2010-02-27T06:34:11.53Z"),
        ... )
        >>> dist = haversine(event, station)
        >>> arrivals = travel_times(depth=event.depth, distance=dist, phases=["P"])
        >>> predicted_p = event.time + arrivals["P"]
        >>>
        ```

        <!-- skip: start if(not run_real_web_requests) -->
        ```python
        >>> channel = ChannelIdentity(
        ...     sensor=SensorIdentity(station=station.identity, location_code="00"),
        ...     channel_code="LHZ",
        ... )
        >>> seismogram = GeoCsvSeismogram.fetch(
        ...     channel=channel,
        ...     starttime=predicted_p - pd.Timedelta(minutes=2),
        ...     endtime=predicted_p + pd.Timedelta(minutes=8),
        ... )
        >>>
        ```
        <!-- skip: end -->
    """
    solved = arrivals(depth=depth, distance=distance, phases=phases, model=model)
    return {phase: arrival.time for phase, arrival in solved.items()}


def arrivals(
    *,
    depth: float,
    distance: float,
    phases: Sequence[Phase],
    model: Model = "iasp91",
) -> dict[str, Arrival]:
    """Predicted arrivals with ray parameter and incidence angle.

    Computes the same travel times as
    [`travel_times`][pysmo.tools.traveltime.travel_times], together with
    each arrival's ray parameter and incidence angle at the receiver.

    Args:
        depth: Source depth in metres, positive downwards.
        distance: Epicentral distance in degrees.
        phases: Phase names to compute.
        model: Velocity model.

    Returns:
        Mapping of phase name to arrival. Phases with no arrival at the
        given geometry are omitted.

    Raises:
        ValueError: If `model` is not a supported model, `phases` contains
            an unsupported phase name, `depth` is outside the surface to
            core–mantle boundary range, or `distance` is outside 0 to 180
            degrees.

    Examples:
        `P` for a 22.9 km deep source at 60°:

        ```python
        >>> from pysmo.tools.traveltime import arrivals
        >>> p = arrivals(depth=22900.0, distance=60.0, phases=["P"])["P"]
        >>> round(p.time.total_seconds(), 2)
        604.65
        >>> round(p.ray_parameter, 2), round(p.incidence, 1)
        (6.87, 21.0)
        >>>
        ```

        The incidence angle as input to
        [`rotate_to_lqt`][pysmo.tools.components.rotate_to_lqt]:

        ```python
        >>> import numpy as np
        >>> from pysmo import MiniSeismogram
        >>> from pysmo.tools.components import Components, rotate_to_lqt
        >>> z, n, e = (MiniSeismogram(data=np.zeros(100)) for _ in range(3))
        >>> l, q, t = rotate_to_lqt(
        ...     Components.from_zne(z, n, e), backazimuth=30.0, incidence=p.incidence
        ... )
        >>>
        ```
    """
    solved = solve(depth / 1000.0, distance, phases, model=model)
    return {
        phase: Arrival(
            time=pd.Timedelta(seconds=arrival.time),
            ray_parameter=arrival.ray_parameter,
            incidence=arrival.incidence,
        )
        for phase, arrival in solved.items()
    }


# `travel_times` is stricter than `TravelTimeBackend`: its `phases` is the
# `Phase` literal, not plain `str`, so it does not satisfy the protocol
# directly. An argument-free `partial` does, with no behaviour change:
# unknown phase names still raise from `travel_times`. Pickles as a
# reference to `travel_times` (a public, stable symbol), so a saved
# `PysmoProject` on the default backend unpickles as long as that exists.
builtin_backend: TravelTimeBackend = partial(travel_times)
"""[`travel_times`][pysmo.tools.traveltime.travel_times] as a plain
[`TravelTimeBackend`][pysmo.tools.traveltime.TravelTimeBackend]. The default
`travel_time_backend` for
[`PhaseWindow`][pysmo.tools.project.PhaseWindow]."""
