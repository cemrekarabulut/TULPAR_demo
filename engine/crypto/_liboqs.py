"""liboqs-python'u yükler.

liboqs-python, C kütüphanesini bulamaz veya kuramazsa sürümüne göre `SystemExit`
(çağıran süreci, ör. pytest'i, tümden durdurur) ya da `RuntimeError` fırlatır
(0.17.0: "No oqs shared libraries found"). Burada ikisi de `ImportError`'a çevrilir:
CLI bunu `HATA:` satırıyla bildirir, testler atlanabilir.
"""
try:
    import oqs
except (SystemExit, RuntimeError, OSError) as exc:
    raise ImportError(f"liboqs yüklenemedi ({exc}); bkz. README", name="oqs") from None

__all__ = ["oqs"]
