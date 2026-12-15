"""Senaryoda tanımlı mesh ve soyut SATCOM.

Bağlantılar fiziksel yayılım modelinden değil senaryo dosyasından gelir. Bütün
değişimler önceden bilindiği için teslim zamanı doğrudan hesaplanır; rastgelelik yok.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass

from .scenario import Scenario, link_key


@dataclass(frozen=True)
class Delivery:
    recipient: str
    gateway: str
    sent_ms: int  # HQ çıkışı (kesinti varsa beklemeden sonra)
    arrival_ms: int


class Network:
    def __init__(self, scenario: Scenario) -> None:
        self._s = scenario
        self._changes = [0]
        up = set(scenario.links)
        self._hops = [self._all_hops(up)]
        for event in scenario.link_events:
            up = up | set(event.links) if event.up else up - set(event.links)
            if event.t_ms == 0:
                self._hops[0] = self._all_hops(up)
            else:
                self._changes.append(event.t_ms)
                self._hops.append(self._all_hops(up))

    def _all_hops(self, up: set[tuple[str, str]]) -> dict[str, dict[str, int]]:
        ids = self._s.ids
        near = {a: [b for b in ids if b != a and link_key(a, b) in up] for a in ids}
        table = {}
        for src in ids:
            dist = {src: 0}
            todo = deque([src])
            while todo:
                node = todo.popleft()
                for nxt in near[node]:
                    if nxt not in dist:
                        dist[nxt] = dist[node] + 1
                        todo.append(nxt)
            table[src] = dist
        return table

    def _hops_at(self, t_ms: int) -> dict[str, dict[str, int]]:
        return self._hops[sum(1 for c in self._changes if c <= t_ms) - 1]

    def latency(self, src: str, dst: str, t_ms: int) -> int | None:
        """t anında gönderilen mesajın gecikmesi; yol yoksa None."""
        hops = self._hops_at(t_ms)[src].get(dst)
        return None if hops is None else hops * self._s.hop_latency_ms

    def reconnections(self, start_ms: int, end_ms: int) -> Iterator[tuple[int, str, str, int]]:
        """[start_ms, end_ms) içinde yeniden yol bulan çiftler, açılış anı ve o andaki gecikme."""
        first = bisect_left(self._changes, start_ms, lo=1)  # ilk tablo başlangıç durumudur
        stop = bisect_left(self._changes, end_ms, lo=first)
        ids = self._s.ids
        for i in range(first, stop):
            before, after = self._hops[i - 1], self._hops[i]
            for src in ids:
                for dst in ids:
                    if dst not in before[src] and dst in after[src]:
                        yield self._changes[i], src, dst, after[src][dst] * self._s.hop_latency_ms

    def _first_mesh_send(self, src: str, dst: str, t_ms: int) -> int | None:
        for moment in [t_ms] + [c for c in self._changes if c > t_ms]:
            if self.latency(src, dst, moment) is not None:
                return moment
        return None

    def satcom_up(self, gateway: str, t_ms: int) -> bool:
        """Kesinti [start, end) aralığıdır: start anında kapalı, end anında açık."""
        return not any(gateway in o.gateways and o.start_ms <= t_ms < o.end_ms
                       for o in self._s.outages)

    def satcom_changes(self) -> list[tuple[int, str, bool]]:
        """(zaman, gateway, açık mı): başlangıç durumu ve her gerçek değişim."""
        moments = sorted({0} | {x for o in self._s.outages for x in (o.start_ms, o.end_ms)})
        out = []
        for gateway in self._s.gateways:
            state = None
            for t in moments:
                now = self.satcom_up(gateway, t)
                if now != state:
                    out.append((t, gateway, now))
                    state = now
        return out

    def _satcom_send(self, gateway: str, t_ms: int) -> int:
        while not self.satcom_up(gateway, t_ms):
            t_ms = max(o.end_ms for o in self._s.outages
                       if gateway in o.gateways and o.start_ms <= t_ms < o.end_ms)
        return t_ms

    def route_command(self, issued_ms: int, recipients: tuple[str, ...]) -> list[Delivery]:
        """HQ -> SATCOM -> gateway -> mesh. Alıcı başına ilk varan kopya.

        HQ ve gateway, yol açılana kadar mesajı bekletir. Komutun geçerlilik süresi
        burada değerlendirilmez; o karar alıcının görev modülüne aittir.
        """
        out = []
        for dst in recipients:
            copies = []
            for gateway in self._s.gateways:
                sent = self._satcom_send(gateway, issued_ms)
                relay = self._first_mesh_send(gateway, dst, sent + self._s.satcom_delay_ms)
                if relay is not None:
                    copies.append((relay + self.latency(gateway, dst, relay), gateway, sent))
            if copies:
                arrival, gateway, sent = min(copies)
                out.append(Delivery(dst, gateway, sent, arrival))
        return out
