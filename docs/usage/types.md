---
icon: lucide/type
tags:
  - Types
  - Usage
---

# Types

pysmo types are [`Protocol`][typing.Protocol] classes.

## Designing a type

A type names data that functions use together. It is derived from what the
functions need, not from an existing class.

Consider a class `SomeClass` with one attribute for each letter of the
alphabet, `a` to `z`. If many functions use `a` and `b` together, the two
attributes are related. They might be the latitude and longitude of an event. A
type `T1` with the attributes `a` and `b` names that relationship. Another
class, `SomeOtherClass`, has the attributes `a` to `z` and `A` to `Z`, so it
matches `T1` as well. A second type, `T2`, groups `A` and `B` in the same way.
A function `f5` that needs both groups takes `T1` and `T2` as separate
parameters:

```mermaid
flowchart TD
    C1@{ shape: das, label: "**SomeClass**
      a, b, c, ..., z" }
    C2@{ shape: das, label: "**SomeOtherClass**
      a, b, c, ..., z, A, B, C, ..., Z" }
    T1@{ shape: stadium, label: "**T1**
      Ta, Tb" }
    T2@{ shape: stadium, label: "**T2**
      TA, TB" }
    C1 ---> T1
    C2 ---> T1
    C2 ---> T2
    T1 e1@--- F5@{ shape: rounded, label: "*f5*(T1, T2)" }
    T2 e2@--- F5
    e1@{ animate: true }
    e2@{ animate: true }
```

An instance of `SomeOtherClass` holds everything `f5` needs, but it is passed
twice:

<!-- skip: next -->

```python
some_other_class = SomeOtherClass()
f5(some_other_class, some_other_class)
```

This pays off when the data later come from two sources, for example a file and
a web service. `f5` works unchanged:

```mermaid
flowchart TD
    C1@{ shape: das, label: "**SomeClass**
      a, b, c, ..., z" }
    C3@{ shape: das, label: "**YetOtherClass**
      A, B, C, ..., Z" }
    T1@{ shape: stadium, label: "**T1**
      Ta, Tb" }
    T2@{ shape: stadium, label: "**T2**
      TA, TB" }
    C1 ---> T1
    C3 ---> T2
    T1 e1@--- F5@{ shape: rounded, label: "*f5*(T1, T2)" }
    T2 e2@--- F5
    e1@{ animate: true }
    e2@{ animate: true }
```

A type that mirrors all of `SomeClass` groups nothing that functions use
together.

## What should become a type?

Once defined, a pysmo type never changes, because every class that implements it
would have to change too. A pysmo type is therefore small and holds only what
functions need. Calculating the distance between an event and a station, for
example, needs only two geographic locations, so pysmo has the
[`Location`][pysmo.Location] type:

<!-- skip: next -->

```python
--8<-- "src/pysmo/_types/location.py:location-protocol"
```

Types can inherit from other types. [`Station`][pysmo.Station] inherits from
`Location`, so a `Station` can be passed to any function annotated with
`Location`:

<!-- skip: next -->

```python
--8<-- "src/pysmo/_types/station.py:station-protocol"
```

[`Sensor`][pysmo.Sensor] also inherits from `Location`. It holds a read-only
reference to its station rather than repeating the station's attributes.

Every pysmo type describes something physical: a seismogram, a location, a
station, or an instrument response. Some, like [`Seismogram`][pysmo.Seismogram],
are meant to be implemented by third-party classes, because many tools already
have their own class for the same thing. Others, like
[`Response`][pysmo.Response], are mostly filled by pysmo's own readers.

Conventions are not types. The network and station codes of a station follow
the SEED naming convention, so pysmo holds them in a
[`StationIdentity`][pysmo.lib.identities.StationIdentity], and `Station` refers
to it through its `identity` attribute. A change to the convention changes `StationIdentity`, not `Station`
or the classes that implement it.

!!! tip "Avoid overly specific attribute names"

    Attribute names like `station_latitude` or `station_longitude` are a sign the
    type is too specific.

## Mini classes and exports

Not every type has a [Mini class](mini-classes.md). A `Mini*` class exists only
when code needs to construct a bare instance of the type. Likewise, a type is
exported from the `pysmo` namespace only when users need it. Internal helpers
such as `SeismogramEndtimeMixin` stay private.

## Specialised types

The basic types can fall short in the more complex [`pysmo.tools`][] modules.
With only `Seismogram`, functions there would need many extra parameters.
[`IccsSeismogram`][pysmo.tools.iccs.IccsSeismogram], used throughout
[`pysmo.tools.iccs`][], extends `Seismogram` with the fields the ICCS algorithm
needs. An `IccsSeismogram` therefore works anywhere a `Seismogram` is expected.

!!! tip "Mini classes for specialised types"

    Each specialised type has a corresponding [mini class](mini-classes.md). A class
    that matches `Seismogram` but not `IccsSeismogram` can be turned into a
    [`MiniIccsSeismogram`][pysmo.tools.iccs.MiniIccsSeismogram] with
    [`clone_to_mini()`][pysmo.functions.clone_to_mini], supplying the missing
    attributes through the `update` argument.
