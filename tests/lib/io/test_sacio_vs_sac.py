"""Checks of `SacIO` and its fixtures against a local SAC install."""

import platform
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from pysmo.lib.io import SacIO
from pysmo.lib.io._sacio._sacio_rendered import (
    HEADER_TYPES,
    SAC_ENUMS_DICT,
    SAC_HEADERS,
)

pytestmark = pytest.mark.sac


@pytest.mark.parametrize(
    "commands", ["r nonexistent.sac", "not_a_sac_command"], ids=["error", "unknown"]
)
def test_run_sac_raises_on_failure(
    run_sac: Callable[[str], str], commands: str
) -> None:
    with pytest.raises(RuntimeError, match="SAC failed"):
        run_sac(commands)


ASSETS = Path(__file__).parent / "assets"


# SAC commands that write each fixture to `out`. A bare `w` reuses the previous
# format, so every recipe names it.
FIXTURE_RECIPES = {
    "funcgen6.sac": "funcgen seismogram\nw sac out",
    "funcgen6.ascii": "funcgen seismogram\nw alpha out",
    "funcgen7.sac": "funcgen seismogram\nch nvhdr 7\nw sac out",
    "funcgen7.ascii": "funcgen seismogram\nch nvhdr 7\nw alpha out",
    "funcgen_irlim_v7.sac": "funcgen seismogram\nch nvhdr 7\nfft rlim\nw sac out",
    "funcgen_iamph_v7.sac": "funcgen seismogram\nch nvhdr 7\nfft amph\nw sac out",
}


@pytest.mark.parametrize(
    ("fixture", "commands"), FIXTURE_RECIPES.items(), ids=FIXTURE_RECIPES.keys()
)
def test_fixture_regenerates(
    run_sac: Callable[[str], str], tmp_path: Path, fixture: str, commands: str
) -> None:
    run_sac(commands)
    assert (tmp_path / "out").read_bytes() == (ASSETS / fixture).read_bytes()


@pytest.mark.skipif(shutil.which("cc") is None, reason="needs a C compiler")
@pytest.mark.skipif(
    platform.libc_ver()[0] != "glibc",
    reason="the fixtures' sinf values are glibc's",
)
def test_uneven_and_ixy_fixtures_regenerate(tmp_path: Path) -> None:
    sac = shutil.which("sac")
    assert sac is not None
    prefix = Path(sac).resolve().parent.parent
    subprocess.run(
        [
            "cc",
            "-std=gnu17",
            "-O2",
            "-o",
            "gen",
            str(ASSETS / "gen_uneven_ixy.c"),
            f"-I{prefix / 'include'}",
            f"-L{prefix / 'lib'}",
            "-lsacio",
            "-lm",
        ],
        cwd=tmp_path,
        check=True,
    )
    subprocess.run([tmp_path / "gen"], cwd=tmp_path, check=True)
    for fixture in ("funcgen_uneven_v6.sac", "funcgen_ixy_v6.sac"):
        assert (tmp_path / fixture).read_bytes() == (ASSETS / fixture).read_bytes()


def _read_sac_alpha(path: Path) -> tuple[dict[str, float | str], np.ndarray]:
    """Return the headers by name and the data of a SAC alphanumeric file."""
    lines = path.read_text().splitlines()
    floats = [float(v) for line in lines[:14] for v in line.split()]
    ints = [int(v) for line in lines[14:22] for v in line.split()]
    # Fixed-width strings, in the same layout as the binary header.
    strings = "".join(lines[22:30])
    data = np.array([float(v) for line in lines[30:] for v in line.split()])
    headers: dict[str, float | str] = {}
    for name, header in SAC_HEADERS.items():
        # Binary header: 70 floats (bytes 0-279), 40 ints (280-439), strings.
        if header.start < 280:
            headers[name] = floats[header.start // 4]
        elif header.start < 440:
            headers[name] = ints[(header.start - 280) // 4]
        else:
            offset = header.start - 440
            headers[name] = strings[offset : offset + header.length]
    return headers, data


def _as_sacio_value(name: str, header_type: str, value: float | str) -> Any:
    """Convert a raw SAC header value to what `SacIO` returns for it."""
    if isinstance(value, str):
        value = value.strip()
    if value == HEADER_TYPES[header_type].undefined:
        return None
    if header_type == "i":
        return SAC_ENUMS_DICT[name](int(value)).name
    if header_type == "l":
        return bool(value)
    return value


# SacIO computes these with pyproj geodesics, SAC with its own approximation.
COMPUTED_HEADER_TOLERANCES = {"dist": 0.05, "az": 0.01, "baz": 0.01}


def test_read_matches_sac(run_sac: Callable[[str], str], tmp_path: Path) -> None:
    fixture = ASSETS / "testfile_iztype_is_IB.sac"
    run_sac(f"r {fixture}\nw alpha out")
    sac_headers, sac_data = _read_sac_alpha(tmp_path / "out")
    sacio = SacIO.from_file(fixture)

    mismatches = {}
    for name, header in SAC_HEADERS.items():
        # Unused and internal headers have no SacIO attribute.
        if not hasattr(sacio, name):
            continue
        expected = _as_sacio_value(name, header.type, sac_headers[name])
        actual = getattr(sacio, name)
        if expected is None or actual is None or header.type != "f":
            matches = actual == expected
        elif name in COMPUTED_HEADER_TOLERANCES:
            matches = actual == pytest.approx(
                expected, abs=COMPUTED_HEADER_TOLERANCES[name]
            )
        else:
            matches = actual == pytest.approx(expected, rel=1e-6)
        if not matches:
            mismatches[name] = (expected, actual)
    assert not mismatches

    np.testing.assert_allclose(sacio.data, sac_data, rtol=1e-6)


def test_no_b_fixture_has_undefined_b(
    run_sac: Callable[[str], str], tmp_path: Path
) -> None:
    """SAC reads B as the undefined value, which SacIO refuses."""
    fixture = ASSETS / "no_b.sac"
    run_sac(f"r {fixture}\nw alpha out")
    sac_headers, _ = _read_sac_alpha(tmp_path / "out")
    assert sac_headers["b"] == HEADER_TYPES["f"].undefined
    with pytest.raises(RuntimeError):
        SacIO.from_file(fixture)


CHANGE_REF_TIME_HEADERS = ("b", "e", "o", "a", "t0", "t1")


@pytest.mark.parametrize("nvhdr", [6, 7])
@pytest.mark.parametrize("header", ["b", "o", "a", "t0"])
def test_change_ref_time_shift_samples_matches_sac(
    run_sac: Callable[[str], str], tmp_path: Path, nvhdr: int, header: str
) -> None:
    """`shift_samples=True` gives the same result as SAC's `ch allt`."""
    # Time headers off whole milliseconds, so the reference time rounds.
    run_sac(
        f"funcgen seismogram\nch nvhdr {nvhdr}\n"
        + "ch o -592.0691234 a 10.4640004 t0 123.4567 t1 250.12345\nw sac base"
    )
    expected_source = SacIO.from_file(tmp_path / "base")
    value = getattr(expected_source, header)
    run_sac(f"r base\nch allt {-value!r} iztype i{header}\nw sac out")
    expected = SacIO.from_file(tmp_path / "out")

    actual = SacIO.from_file(tmp_path / "base")
    actual.change_ref_time(header, shift_samples=True)

    assert actual.ref_datetime == expected.ref_datetime
    assert actual.iztype == expected.iztype == header
    for name in CHANGE_REF_TIME_HEADERS:
        actual_value, expected_value = getattr(actual, name), getattr(expected, name)
        if nvhdr == 7:
            assert actual_value == expected_value, name
        else:
            # SAC stores float32; SacIO keeps the shifted value as float64.
            spacing = abs(np.spacing(np.float32(expected_value)))
            assert abs(np.float32(actual_value) - expected_value) <= spacing, name
