"""liboqs gerektiren test modülleri için: kütüphane kullanılamıyorsa modülü gerekçesiyle atlar."""
from __future__ import annotations


def require_liboqs() -> None:
    import pytest

    try:
        import oqs  # noqa: F401
    except (ImportError, RuntimeError, SystemExit) as exc:
        pytest.skip(f"liboqs kullanılamıyor ({exc}); bkz. README", allow_module_level=True)
