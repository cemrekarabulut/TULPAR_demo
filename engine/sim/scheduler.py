"""Deterministik teslim kuyruğu."""
from __future__ import annotations

import heapq
from typing import Any


class DeliveryQueue:
    """Varış zamanına göre sıralı kuyruk; eşit zamanda ekleme sırası korunur."""

    def __init__(self) -> None:
        self._heap: list[tuple[int, int, Any]] = []
        self._order = 0

    def push(self, arrival_ms: int, item: Any) -> None:
        heapq.heappush(self._heap, (arrival_ms, self._order, item))
        self._order += 1

    def freeze(self, freeze_ms: int) -> list[tuple[int, Any]]:
        """freeze_ms'ten ÖNCE varan öğeleri sırayla çıkarır; sınırdaki öğe kuyrukta kalır."""
        frozen = []
        while self._heap and self._heap[0][0] < freeze_ms:
            arrival, _, item = heapq.heappop(self._heap)
            frozen.append((arrival, item))
        return frozen

    def __len__(self) -> int:
        return len(self._heap)
