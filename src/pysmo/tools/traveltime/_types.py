"""Type aliases and the backend protocol shared across the travel-time tools."""

from collections.abc import Mapping, Sequence
from typing import Literal, Protocol

import pandas as pd
from attrs import define

type Model = Literal["iasp91", "ak135"]
"""A velocity model included with pysmo."""

type Wave = Literal["P", "S"]
"""The body-wave type a slowness profile is built for."""

type Phase = Literal["P", "S", "PcP", "ScS", "PcS", "ScP"]
"""A phase name the built-in solver computes.

A small subset of the standard names
[`is_standard_phase`][pysmo.tools.traveltime.is_standard_phase] recognises.
"""


@define(frozen=True)
class Arrival:
    """A predicted arrival of one phase.

    Returned by [`arrivals`][pysmo.tools.traveltime.arrivals].
    """

    time: pd.Timedelta
    """Travel time from the source."""

    ray_parameter: float
    """Ray parameter, in seconds per degree of epicentral distance."""

    incidence: float
    """Incidence angle at the receiver, in degrees from the vertical.

    The true incidence in the model, from the ray parameter and the
    model's surface velocity of the arriving wave type (P for PcP and
    ScP, S for ScS and PcS). The apparent incidence measured at the free
    surface differs from it.
    """


class TravelTimeBackend(Protocol):
    """The shape of a replacement travel-time function.

    Any callable of the form
    `(*, depth, distance, phases) -> Mapping[str, pd.Timedelta]` qualifies.
    `depth` is in metres (positive down), `distance` in epicentral
    degrees, `phases` a sequence of phase names, not restricted to the
    built-in set. The result maps each phase that has an arrival at the
    given geometry to its travel time, omitting the rest.
    """

    def __call__(
        self, *, depth: float, distance: float, phases: Sequence[str]
    ) -> Mapping[str, pd.Timedelta]:
        """Return travel times for a source–receiver geometry."""
        ...
