import numpy as np
import pandas as pd
import pytest

from pysmo import MiniChannelCode, MiniOrientation, MiniSeismogram
from pysmo.tools.components import group_by_instrument

_ORIENTATION = MiniOrientation(azimuth=0, dip=-90)


def _record(
    code: str, location: str = "00"
) -> tuple[MiniSeismogram, MiniChannelCode, MiniOrientation]:
    channel = MiniChannelCode.from_codes(
        network="IU", name="ANMO", location=location, channel=code
    )
    seismogram = MiniSeismogram(
        begin_time=pd.Timestamp("2020-01-01", tz="UTC"),
        delta=pd.Timedelta(seconds=1),
        data=np.zeros(3),
    )
    return seismogram, channel, _ORIENTATION


def test_groups_keep_input_order() -> None:
    records = [_record("BHZ"), _record("HHZ"), _record("BHN"), _record("BHE", "10")]
    groups = group_by_instrument(records)
    assert list(groups) == [
        ("IU", "ANMO", "00", "BH"),
        ("IU", "ANMO", "00", "HH"),
        ("IU", "ANMO", "10", "BH"),
    ]
    first, _, third, _ = records
    assert [s for s, _ in groups[("IU", "ANMO", "00", "BH")]] == [first[0], third[0]]


def test_duplicate_channel_is_refused() -> None:
    with pytest.raises(ValueError, match=r"IU\.ANMO\.00\.BHZ"):
        group_by_instrument([_record("BHZ"), _record("BHZ")])


def test_blank_location_codes_are_one_sensor() -> None:
    groups = group_by_instrument([_record("BHZ", ""), _record("BHN", "--")])
    assert list(groups) == [("IU", "ANMO", "", "BH")]


def test_non_seed_channel_code_is_refused() -> None:
    with pytest.raises(ValueError, match="three characters"):
        group_by_instrument([_record("Z")])
