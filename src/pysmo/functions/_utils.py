"""Copy attributes between Mini instances and other pysmo objects."""

from __future__ import annotations

from copy import copy
from functools import cache
from typing import TYPE_CHECKING, Any, get_args, get_origin

from attrs import NOTHING, Attribute, fields, resolve_types

if TYPE_CHECKING:
    from pysmo.lib.mini_utils import _AnyMini, _AnyProto

__all__ = [
    "clone_to_mini",
    "copy_from_mini",
]


@cache
def _minis_by_name() -> dict[str, type]:
    """All Mini classes, keyed by class name."""
    # Imported here: pysmo.lib.mini_utils imports pysmo.tools, which imports
    # pysmo.functions.
    from pysmo.lib.mini_utils import _AnyMini, _get_flattened_types

    return {mini.__name__: mini for mini in _get_flattened_types(_AnyMini)}


def _mini_class_for(tp: object) -> type | None:
    """Return the Mini class for a field type, if it is one or a pysmo protocol.

    A protocol maps to the Mini class named after it, e.g. `Sensor` to
    `MiniSensor`.
    """
    minis = _minis_by_name()
    name = getattr(tp, "__name__", None)
    if name in minis and minis[name] is tp:
        return minis[name]
    return minis.get(f"Mini{name}")


def _init_fields(cls: type) -> tuple[Attribute[Any], ...]:
    """The fields of an attrs class set through its constructor, types resolved."""
    return tuple(field for field in fields(resolve_types(cls)) if field.init)


def _clone_value(tp: object, value: Any) -> Any:
    """Copy a field value, converting pysmo-typed values to Mini classes."""
    if (mini := _mini_class_for(tp)) is not None:
        return clone_to_mini(mini, value)
    if get_origin(tp) is list:
        (item_tp,) = get_args(tp)
        if _mini_class_for(item_tp) is not None:
            return [_clone_value(item_tp, item) for item in value]
    return copy(value)


def copy_from_mini(
    source: _AnyMini, target: _AnyProto, update: dict[str, Any] | None = None
) -> None:
    """Copy attributes from a Mini instance onto a compatible object.

    [Copies][copy.copy] every attribute of the `source` Mini instance onto a
    compatible `target` instance. An attribute that holds another Mini
    instance, such as the `sensor` of a [`MiniChannel`][pysmo.MiniChannel],
    is copied onto the matching object of `target` in the same way, rather
    than replacing it.

    Args:
        source: The Mini instance to copy attributes from.
        target: Compatible target instance.
        update: Update or add attributes in the target instance.

    Raises:
        AttributeError: If the `target` instance does not contain all
            attributes in the `source` instance (unless they are
            provided with the `update` keyword argument).

    Tip: See Also
        [`clone_to_mini`][pysmo.functions.clone_to_mini]: Create a Mini
        instance from a compatible object.
    """

    update = update or {}
    source_fields = _init_fields(type(source))
    names = {field.name for field in source_fields} | set(update)

    if not all(hasattr(target, name) for name in names):
        raise AttributeError(
            f"Unable to copy to target: {type(target)} not compatible with {type(source)}."
        )

    for field in source_fields:
        name = field.name
        if name in update:
            continue
        if _mini_class_for(field.type) is not None:
            copy_from_mini(getattr(source, name), getattr(target, name))
        else:
            setattr(target, name, _clone_value(field.type, getattr(source, name)))
    for name, value in update.items():
        setattr(target, name, value)


def clone_to_mini[TMini: _AnyMini](
    mini_cls: type[TMini], source: _AnyProto, update: dict[str, Any] | None = None
) -> TMini:
    """Create a Mini class instance from a compatible object.

    Clones `source` by [copying][copy.copy] the attributes `mini_cls` defines
    from it onto a new `mini_cls` instance. Attributes present only on
    `source` are ignored, so the result can be smaller and faster to work
    with.

    The clone is Mini throughout: an attribute that holds another pysmo type,
    such as the `sensor` of a [`Channel`][pysmo.Channel] or the `stages` of a
    [`StagedResponse`][pysmo.StagedResponse], is cloned into the matching
    Mini class too. The clone therefore shares no pysmo-typed objects with
    `source`, and changing it never changes `source`.

    Codes such as a channel code are stripped of surrounding whitespace,
    which the Mini classes refuse but a file may hold. Other changes to codes
    are left to the key helpers, so a location code of `"--"` is kept.

    If the source instance is missing an attribute for which a default is
    defined in the target class, then that default value for that attribute is
    used.

    Args:
        mini_cls: The type of Mini class to create.
        source: The instance to clone (must contain all attributes present
            in `mini_cls`).
        update: Update or add attributes in the returned `mini_cls` instance.

    Returns:
        A new `mini_cls` instance.

    Raises:
        AttributeError: If the `source` instance does not contain all
            attributes in `mini_cls` (unless they are provided with the
            `update` keyword argument).

    Examples:
        Create a [`MiniSeismogram`][pysmo.MiniSeismogram] from a
        [`SacSeismogram`][pysmo.classes.SacSeismogram] instance with
        a new `begin_time`.

        ```python
        >>> from pysmo.functions import clone_to_mini
        >>> from pysmo import MiniSeismogram
        >>> from pysmo.classes import SAC
        >>> import pandas as pd
        >>> from datetime import timezone
        >>> now = pd.Timestamp.now(timezone.utc)
        >>> sac_seismogram = SAC.from_file("example.sac").seismogram
        >>> mini_seismogram = clone_to_mini(MiniSeismogram, sac_seismogram, update={"begin_time": now})
        >>> all(sac_seismogram.data == mini_seismogram.data)
        True
        >>> mini_seismogram.begin_time == now
        True
        >>>
        ```

        Cloning a channel clones its sensor and station as well:

        ```python
        >>> from pysmo import MiniChannel, MiniSensor
        >>> sac = SAC.from_file("example.sac")
        >>> mini_channel = clone_to_mini(MiniChannel, sac.channel)
        >>> isinstance(mini_channel.sensor, MiniSensor)
        True
        >>> mini_channel.sensor.station.name = "COLA"
        >>> sac.station.name
        'ANMO'
        >>>
        ```

    Tip: See Also
        [`copy_from_mini`][pysmo.functions.copy_from_mini]: Copy attributes
        from a Mini instance onto a compatible object.
    """

    update = update or {}
    mini_fields = _init_fields(mini_cls)

    if not all(
        (hasattr(source, x.name) or x.name in update or x.default is not NOTHING)
        for x in mini_fields
    ):
        raise AttributeError(
            f"Unable to create clone: {source} not compatible with {mini_cls}."
        )

    # Omit a field the source lacks so mini_cls applies its own default:
    # passing attr.default would hand a Factory object to the constructor.
    clone_dict: dict[str, Any] = {}
    for attr in mini_fields:
        if attr.name in update:
            clone_dict[attr.name] = update[attr.name]
        elif hasattr(source, attr.name):
            value = getattr(source, attr.name)
            if attr.metadata.get("code") and isinstance(value, str):
                value = value.strip()
            clone_dict[attr.name] = _clone_value(attr.type, value)
    return mini_cls(**clone_dict)
