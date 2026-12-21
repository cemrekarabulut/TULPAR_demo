"""Salt okunur JSON değerleri: kanıt kayıtları ve önbellekteki olay taslakları için.

`FrozenRecord` bir dict, `FrozenList` bir list alt sınıfıdır: JSON'a, dict()'e ve
list()'e normal değerler gibi çevrilir, orijinaliyle eşit sayılır, ama yerinde
değiştirilemez. Değiştirilebilir bir kopya için dict(...) veya list(...) kullanılır.
"""
from __future__ import annotations

from typing import Any, Mapping


def _readonly(self: Any, *args: Any, **kwargs: Any) -> None:
    raise TypeError("salt okunur değer değiştirilemez")


class FrozenRecord(dict):
    __slots__ = ()

    def __new__(cls, items: Any = ()) -> "FrozenRecord":
        self = super().__new__(cls)
        dict.__init__(self, items)
        return self

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """İçerik __new__ içinde kurulur; yeniden __init__ çağrısı içeriği değiştirmez."""

    __setitem__ = __delitem__ = __ior__ = _readonly  # type: ignore[assignment]
    clear = pop = popitem = setdefault = update = _readonly  # type: ignore[assignment]

    def __reduce__(self) -> Any:
        return (freeze, (dict(self),))


class FrozenList(list):
    __slots__ = ()

    def __new__(cls, items: Any = ()) -> "FrozenList":
        self = super().__new__(cls)
        list.__init__(self, items)
        return self

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """İçerik __new__ içinde kurulur; yeniden __init__ çağrısı içeriği değiştirmez."""

    __setitem__ = __delitem__ = __iadd__ = __imul__ = _readonly  # type: ignore[assignment]
    append = extend = insert = pop = remove = clear = sort = reverse = _readonly  # type: ignore[assignment]

    def __reduce__(self) -> Any:
        return (freeze, (list(self),))


def freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return FrozenRecord((key, freeze(item)) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return FrozenList(freeze(item) for item in value)
    return value
