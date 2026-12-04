"""SAC PZ (pole-zero) import class compatible with pysmo types."""

import warnings
from typing import Self

import pandas as pd
from attrs import converters, define, field, validators

from pysmo.exceptions import MissingValueError
from pysmo.lib.converters import to_complex_list, to_utc_timestamp
from pysmo.lib.identities import (
    ChannelIdentity,
    SensorIdentity,
    StationIdentity,
)
from pysmo.lib.io._sacpz import _RawSacPzResponse, parse_sacpz
from pysmo.lib.validators import is_nonzero
from pysmo.tools.web import fetch_sacpz
from pysmo.typing import NonZeroNumber

__all__ = ["SacPZ"]


@define(kw_only=True)
class SacPZ:
    r"""Import class for SAC PZ (pole-zero) files.

    Reads an analog instrument response from a
    [SAC PZ](https://ds.iris.edu/files/sac-manual/commands/transfer.html)
    file (as produced by e.g. EarthScope's fdsnws-station service) and
    exposes it as a [`Response`][pysmo.Response]-compatible object. `SacPZ` only ever
    satisfies [`Response`][pysmo.Response], never
    [`StagedResponse`][pysmo.StagedResponse]; the SAC PZ format has no
    digital-stage fields to parse.

    Examples:
        ```python
        >>> from pysmo.classes import SacPZ
        >>> text = '''\
        ... * NETWORK   (KNETWK): IU
        ... * STATION    (KSTNM): ANMO
        ... * LOCATION   (KHOLE): 00
        ... * CHANNEL   (KCMPNM): BHZ
        ... * START             : 2018-07-09T20:45:00
        ... * END               :
        ... * INPUT UNIT        : M
        ... ZEROS 2
        ... \t+0.000000e+00\t+0.000000e+00
        ... \t+0.000000e+00\t+0.000000e+00
        ... POLES 1
        ... \t-1.000000e-02\t+0.000000e+00
        ... CONSTANT 1.0e+09
        ... '''
        >>> response = SacPZ.from_text(text)
        >>> str(response.channel)
        'IU.ANMO.00.BHZ'
        >>>
        ```
    """

    poles: list[complex] = field(converter=to_complex_list)
    """Response poles.

    See [`Response.poles`][pysmo.Response.poles] for more details.
    """

    zeros: list[complex] = field(converter=to_complex_list)
    """Response zeros.

    See [`Response.zeros`][pysmo.Response.zeros] for more details.
    """

    overall_sensitivity: NonZeroNumber = field(converter=float, validator=is_nonzero)
    """Total system sensitivity (the SAC PZ file's `CONSTANT`).

    See [`Response.overall_sensitivity`][pysmo.Response.overall_sensitivity]
    for more details.
    """

    reference_sensitivity: NonZeroNumber | None = field(
        default=None,
        converter=converters.optional(float),
        validator=validators.optional(is_nonzero),
    )
    """Total system sensitivity at the reference frequency, `A0` excluded
    (the SAC PZ file's `SENSITIVITY` header, if present).

    See
    [`Response.reference_sensitivity`][pysmo.Response.reference_sensitivity]
    for more details.
    """

    input_units: str = field(validator=validators.instance_of(str))
    """Physical units produced by removing this response via full spectral
    deconvolution, not necessarily via the sensitivity-only path; see
    [`remove_response`][pysmo.tools.signal.remove_response] for why.

    See [`Response.input_units`][pysmo.Response.input_units] for more details.
    """

    _network_code: str = field(
        alias="network_code", validator=validators.instance_of(str)
    )
    _station_code: str = field(
        alias="station_code", validator=validators.instance_of(str)
    )
    _location_code: str = field(
        alias="location_code", validator=validators.instance_of(str)
    )
    _channel_code: str = field(
        alias="channel_code", validator=validators.instance_of(str)
    )

    start_date: pd.Timestamp = field(converter=to_utc_timestamp)
    """Start of the epoch this response applies to."""

    end_date: pd.Timestamp | None = field(
        default=None, converter=converters.optional(to_utc_timestamp)
    )
    """End of the epoch this response applies to, or `None` if still open."""

    @property
    def channel(self) -> ChannelIdentity:
        """SEED identity of the channel, from the file's comment header.

        Raises:
            MissingValueError: If the header has no network, station, or
                channel code.
        """
        codes = {
            "network": self._network_code,
            "station": self._station_code,
            "channel": self._channel_code,
        }
        if missing := [name for name, code in codes.items() if not code.strip()]:
            raise MissingValueError(
                f"SAC PZ header has no {' or '.join(missing)} code."
            )
        station = StationIdentity(
            network_code=self._network_code, code=self._station_code
        )
        sensor = SensorIdentity(station=station, code=self._location_code)
        return ChannelIdentity(sensor=sensor, code=self._channel_code)

    @classmethod
    def from_text(cls, text: str, *, strict: bool = True) -> Self:
        """Create a new instance from a single-record SAC PZ text body.

        Args:
            text: SAC PZ text containing exactly one record (the common
                sidecar-file case, e.g. one `.pz`/`SACPZ.NET.STA.LOC.CHA`
                file matched to one channel epoch by filename convention).
            strict: If `True` (default), any malformed record in `text`
                fails the call. If `False`, malformed records are skipped
                (with a `UserWarning`), so a concatenated body with one bad
                epoch still resolves as long as exactly one good record
                remains.

        Returns:
            A new SacPZ instance.

        Raises:
            ValueError: If the text contains zero or more than one
                (representable) SAC PZ record.

        Tip: See Also
            [`SacPZ.all_from_text`][pysmo.classes.SacPZ.all_from_text]: Parse
            a bulk/concatenated multi-record text body.

        Examples:
            Reading a SAC PZ file already saved to disk, the common case for
            archived/legacy data, e.g. extracted from an old SEED volume with
            `rdseed -p`, rather than fetched live from EarthScope:

            ```python
            >>> from pathlib import Path
            >>> from pysmo.classes import SacPZ
            >>> text = Path("SACPZ.IU.ANMO.00.BHZ").read_text()
            >>> response = SacPZ.from_text(text)
            >>> str(response.channel)
            'IU.ANMO.00.BHZ'
            >>>
            ```
        """
        records = cls._instances_from_raw(
            parse_sacpz(text, strict=strict), strict=strict
        )
        if len(records) != 1:
            raise ValueError(
                f"Expected exactly one SAC PZ record in text, found {len(records)}."
            )
        return records[0]

    @classmethod
    def fetch(
        cls, *, channel: ChannelIdentity, time: pd.Timestamp | None = None
    ) -> Self:
        """Fetch and parse one epoch of instrument response, as SAC PZ.

        The response comes from `fdsnws-station` with
        `level=response&format=sacpz`, EarthScope's designated replacement
        for the `irisws-sacpz` service.

        Unlike [`StationXML.fetch`][pysmo.classes.StationXML.fetch], epoch
        selection happens server-side: the web service's `time` parameter
        is passed through, so exactly one record is returned (the epoch
        active at `time` if given, otherwise the one currently open)
        without needing to fetch the full response history first.

        Args:
            channel: Channel to request.
            time: Timestamp used to select the response epoch. If `None`,
                the currently-open epoch is selected.

        Returns:
            A new SacPZ instance for the response epoch active at `time`
            (or currently open, if `time` is `None`).

        Raises:
            ValueError: If the web service's response does not contain
                exactly one SAC PZ record.
            urllib3.exceptions.ResponseError: If the web service returns an
                HTTP error.

        Tip: Prefer StationXML for live fetches
            When fetching live from EarthScope rather than reading an
            existing SAC PZ file, prefer
            [`StationXML.fetch`][pysmo.classes.StationXML.fetch]:
            it also captures digital FIR/IIR stages, so it always satisfies
            [`StagedResponse`][pysmo.StagedResponse], unlike `SacPZ`.

        Examples:
            <!-- skip: start if(not run_real_web_requests) -->
            ```python
            >>> from pysmo.classes import SacPZ
            >>> from pysmo.lib.identities import (
            ...     ChannelIdentity,
            ...     SensorIdentity,
            ...     StationIdentity,
            ... )
            >>> channel = ChannelIdentity(
            ...     sensor=SensorIdentity(
            ...         station=StationIdentity(network_code="IU", code="ANMO"),
            ...         code="00",
            ...     ),
            ...     code="BHZ",
            ... )
            >>> response = SacPZ.fetch(channel=channel)
            >>>
            ```
            <!-- skip: end -->
        """
        text = fetch_sacpz(channel=channel, time=time)
        return cls.from_text(text)

    @classmethod
    def all_from_text(cls, text: str, *, strict: bool = True) -> list[Self]:
        """Create one instance per record in a bulk/concatenated SAC PZ text body.

        Unlike [`from_text`][pysmo.classes.SacPZ.from_text], this does not
        require (or merge to) a single record: a SACPZ retrieval that is
        not pinned to a single channel epoch returns multiple concatenated
        records, each with its own `channel`, `start_date`, and `end_date`,
        which callers can filter themselves.

        Args:
            text: SAC PZ text containing one or more records.
            strict: If `True` (default), a single malformed record fails the
                whole parse. If `False`, malformed records are skipped and a
                `UserWarning` reports how many — useful for a bulk retrieval
                where one bad epoch should not discard the rest.

        Returns:
            One SacPZ instance per representable record, in order of appearance.
        """
        return cls._instances_from_raw(parse_sacpz(text, strict=strict), strict=strict)

    @classmethod
    def _instances_from_raw(
        cls, records: list[_RawSacPzResponse], *, strict: bool
    ) -> list[Self]:
        """Build instances from parsed records, applying the strictness boundary.

        `parse_sacpz` skips text that will not parse; this skips a record that
        parses but cannot be represented as a `SacPZ` (e.g. a zero `CONSTANT`).
        """
        instances: list[Self] = []
        skipped: list[str] = []
        for record in records:
            try:
                instances.append(cls._from_raw(record))
            except (ValueError, TypeError) as error:
                if strict:
                    raise
                skipped.append(
                    f"{record.network}.{record.station}.{record.location}"
                    + f".{record.channel} ({error})"
                )
        if skipped:
            warnings.warn(
                f"Skipped {len(skipped)} unrepresentable SAC PZ record(s); "
                + f"first: {skipped[0]}",
                UserWarning,
                stacklevel=3,
            )
        return instances

    @classmethod
    def _from_raw(cls, record: _RawSacPzResponse) -> Self:
        return cls(
            poles=record.poles,
            zeros=record.zeros,
            overall_sensitivity=record.overall_sensitivity,
            reference_sensitivity=record.reference_sensitivity,
            input_units=record.input_units,
            network_code=record.network,
            station_code=record.station,
            location_code=record.location,
            channel_code=record.channel,
            start_date=record.start_date,
            end_date=record.end_date,
        )
