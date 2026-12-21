"""Mantıksal saat ve pencere sınırları. Bütün zamanlar tamsayı milisaniyedir."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Clock:
    """[0, end_ms) aralığını yarı açık pencerelere böler.

    Pencere k = [k*window_ms, (k+1)*window_ms). Freeze sınırına tam denk gelen
    varış bu yüzden sonraki pencereye aittir (ortak sözleşme, bölüm 3).
    """

    window_ms: int
    end_ms: int

    def __post_init__(self) -> None:
        if self.window_ms <= 0 or self.end_ms <= 0 or self.end_ms % self.window_ms:
            raise ValueError("end_ms, window_ms'in pozitif katı olmalı")

    @property
    def window_count(self) -> int:
        return self.end_ms // self.window_ms

    def window_of(self, t_ms: int) -> int:
        if t_ms < 0:
            raise ValueError(f"negatif mantıksal zaman: {t_ms}")
        return t_ms // self.window_ms

    def open_ms(self, window: int) -> int:
        return window * self.window_ms

    def freeze_ms(self, window: int) -> int:
        """Pencerenin kapandığı an; bu ana denk gelen varış pencereye dahil değildir."""
        return (window + 1) * self.window_ms
