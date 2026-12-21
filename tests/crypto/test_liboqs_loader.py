"""liboqs yüklenemediğinde engine.crypto ImportError verir. Bu test liboqs gerektirmez."""
from __future__ import annotations

import importlib
import sys

import pytest


class _Unloadable:
    """`import oqs` sırasında liboqs-python'un yükleme hatasını taklit eden içe aktarma kancası."""

    def __init__(self, error):
        self.error = error

    def find_spec(self, name, path=None, target=None):
        if name == "oqs":
            raise self.error
        return None


@pytest.mark.parametrize("error", [RuntimeError("No oqs shared libraries found"), SystemExit(1),
                                   OSError("cannot load library")])
def test_a_liboqs_load_failure_becomes_an_import_error(monkeypatch, error):
    monkeypatch.delitem(sys.modules, "oqs", raising=False)
    monkeypatch.delitem(sys.modules, "engine.crypto._liboqs", raising=False)
    monkeypatch.setattr(sys, "meta_path", [_Unloadable(error), *sys.meta_path])
    with pytest.raises(ImportError, match="liboqs yüklenemedi") as caught:
        importlib.import_module("engine.crypto._liboqs")
    assert caught.value.name == "oqs"
