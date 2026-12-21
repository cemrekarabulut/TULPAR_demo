"""liboqs-python'u yükler.

liboqs-python, C kütüphanesini bulamaz veya kuramazsa `SystemExit` fırlatır; bu da
çağıran süreci (ör. pytest'i) tümden durdurur. Burada o durum `ImportError`'a
çevrilir: runner bunu eksik bağımlılık olarak açıkça bildirir, testler atlanabilir.
"""
try:
    import oqs
except SystemExit as exc:
    raise ImportError(f"liboqs yüklenemedi ({exc}); bkz. README", name="oqs") from None

__all__ = ["oqs"]
