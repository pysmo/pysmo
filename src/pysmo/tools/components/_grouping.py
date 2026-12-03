"""Grouping of component records by instrument."""

from collections.abc import Callable, Hashable, Iterable
from typing import Any, overload

from pysmo import ChannelCode, Orientation, Seismogram, channel_key, instrument_key

__all__ = ["group_by_instrument"]


@overload
def group_by_instrument[T: Seismogram](
    records: Iterable[tuple[T, ChannelCode, Orientation]],
) -> dict[tuple[str, str, str, str], list[tuple[T, Orientation]]]: ...


@overload
def group_by_instrument[T: Seismogram, K: Hashable](
    records: Iterable[tuple[T, ChannelCode, Orientation]],
    *,
    key: Callable[[ChannelCode], K],
) -> dict[K, list[tuple[T, Orientation]]]: ...


def group_by_instrument[T: Seismogram](
    records: Iterable[tuple[T, ChannelCode, Orientation]],
    *,
    key: Callable[[ChannelCode], Hashable] = instrument_key,
) -> dict[Any, list[tuple[T, Orientation]]]:
    """Group component records by the instrument that recorded them.

    Each record is a seismogram with its channel and orientation. Records
    whose channels have the same `key` form one group, returned as the
    (seismogram, orientation) pairs that
    [`Components`][pysmo.tools.components.Components] takes. Groups and the
    pairs within them keep the order of `records`.

    The default key, [`instrument_key`][pysmo.instrument_key], applies the
    SEED rule and refuses channel codes that do not have three characters.
    Channels named differently, for example of nodal or DAS data, are
    grouped with a `key` of their own.

    A channel and its orientation may be one object, as for a
    [`StationXML`][pysmo.classes.StationXML] epoch, or two, as for the
    `channel` and `orientation` of a [`SAC`][pysmo.classes.SAC] file.

    Args:
        records: (seismogram, channel, orientation) records.
        key: Returns the key of the group a channel belongs to.

    Returns:
        The (seismogram, orientation) pairs of each group, keyed by `key`.

    Raises:
        ValueError: If two records have the same
            [`channel_key`][pysmo.channel_key], whatever the `key`. Errors
            raised by `key` itself are passed on, such as the `ValueError`
            from [`instrument_key`][pysmo.instrument_key] for a channel code
            that does not have three characters.

    Examples:
        Two instruments at one sensor, a broadband (`BH?`) with three
        components and a high-gain (`HH?`) with one:

        ```python
        >>> import numpy as np
        >>> import pandas as pd
        >>> from pysmo import MiniChannelCode, MiniSeismogram
        >>> from pysmo.tools.components import (
        ...     Components,
        ...     group_by_instrument,
        ...     zne_orientations,
        ... )
        >>>
        >>> def record(code, orientation):
        ...     channel = MiniChannelCode.from_codes(
        ...         network="IU", name="ANMO", location="00", channel=code
        ...     )
        ...     seismogram = MiniSeismogram(
        ...         begin_time=pd.Timestamp("2020-01-01", tz="UTC"),
        ...         delta=pd.Timedelta(seconds=0.05),
        ...         data=np.random.default_rng(0).normal(size=100),
        ...     )
        ...     return seismogram, channel, orientation
        ...
        >>> z, n, e = zne_orientations()
        >>> records = [
        ...     record("BHZ", z), record("BHN", n), record("BHE", e), record("HHZ", z)
        ... ]
        >>> groups = group_by_instrument(records)
        >>> {key[-1]: len(pairs) for key, pairs in groups.items()}
        {'BH': 3, 'HH': 1}
        >>> components = Components(groups[("IU", "ANMO", "00", "BH")])
        >>>
        ```

        A SAC file provides its channel and orientation as two views:

        ```python
        >>> from pysmo.classes import SAC
        >>> sac = SAC.from_file("example.sac")
        >>> list(group_by_instrument([(sac.seismogram, sac.channel, sac.orientation)]))
        [('IU', 'ANMO', '00', 'BH')]
        >>>
        ```

        Channels with one-character codes, grouped by sensor:

        ```python
        >>> from pysmo import sensor_key
        >>> records = [record("Z", z), record("N", n), record("E", e)]
        >>> groups = group_by_instrument(
        ...     records, key=lambda channel: sensor_key(channel.sensor)
        ... )
        >>> {group: len(pairs) for group, pairs in groups.items()}
        {('IU', 'ANMO', '00'): 3}
        >>>
        ```
    """
    groups: dict[Any, list[tuple[T, Orientation]]] = {}
    seen: set[tuple[str, str, str, str]] = set()
    for seismogram, channel, orientation in records:
        group = key(channel)
        codes = channel_key(channel)
        if codes in seen:
            raise ValueError(f"More than one record for channel {'.'.join(codes)}.")
        seen.add(codes)
        groups.setdefault(group, []).append((seismogram, orientation))
    return groups
