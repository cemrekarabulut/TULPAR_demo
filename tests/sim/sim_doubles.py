"""YALNIZ TEST: runner'ın sırasını ve teslimlerini gözlemek için sahte modüller.

Hiçbiri gerçek kripto, kanıt, güvenlik veya görev kuralı içermez; sonuçları
demo iddiası olarak kullanılamaz. engine/ altından içe aktarılmaz.
"""
from types import SimpleNamespace as NS

from engine.sim.ports import Modules


class Doubles:
    def __init__(self, lsc_request=None, lsc_after=None):
        self.calls = []  # (aşama, gözlemci, pencere)
        self.store = {}  # gözlemci -> {record_id: (kayıt, sonuç)}
        self.ingested = []  # (gözlemci, record_id)
        self.reconciled = []  # (gözlemci, eklenen record_id'ler)
        self.eligible = []  # (gözlemci, runner'ın reconcile'a verdiği kayıt)
        self.views = {}  # (gözlemci, pencere) -> Freeze anında depodaki record_id'ler
        self.commands = []  # (gözlemci, pencere, command_id, delivered_ms)
        self.reassessed = []  # (gözlemci, pencereler, geçmiş uzunluğu)
        self.prior_states = []
        self.lsc_results = []
        self.audit_calls = []
        self.lsc_request = lsc_request  # (pencere, istek)
        self.lsc_after = lsc_after  # (komut, istek): komut gelince, kabul edilene kadar her pencere iste

    def modules(self, **changes):
        return Modules(**{"crypto": self, "evidence": self, "security": self, "mission": self,
                          "audit": self, **changes})

    # crypto
    def verify_record(self, record, key_context):
        bad = record.get("bad", False)
        return NS(valid=not bad, events=({"type": "RecordRejected",
                                          "subject": record["obsId"]},) if bad else ())

    def verify_command(self, card, key_context):
        ok = not card.get("bad")
        return NS(valid=ok, events=({"type": "CommandVerified" if ok else "CommandRejected",
                                     "subject": card["commandId"]},))

    # evidence
    def _add(self, who, batch):
        mine = self.store.setdefault(who, {})
        added = [r for r, v in batch if v.valid and r["obsId"] not in mine]
        mine.update({r["obsId"]: (r, v) for r, v in batch if v.valid})
        return added

    def ingest(self, who, batch):
        self.ingested += [(who, r["obsId"]) for r, _ in batch]
        added = self._add(who, batch)
        return NS(affected_windows=(), events=tuple(
            {"type": "RecordAccepted", "subject": r["obsId"]} for r in added))

    def reconcile(self, who, peer, peer_digest, eligible):
        self.eligible += [(who, r) for r, _ in eligible]
        self.peers = getattr(self, "peers", []) + [(who, peer)]
        added = self._add(who, eligible)
        self.reconciled.append((who, tuple(r["obsId"] for r in added)))
        return NS(affected_windows=tuple(r["t"] // 5000 for r in added),
                  events=({"type": "PullDone", "subject": peer, "payload": {"added": len(added)}},))

    def snapshot(self, who, window):
        self.calls.append(("freeze", who, window))
        self.views[who, window] = set(self.store.get(who, {}))
        records = tuple(self.store.get(who, {}).values())
        return NS(observer=who, window=window, records=records,
                  digest=tuple(sorted(self.store.get(who, {}))))

    # security
    def assess_observation(self, snapshot, prior, policy):
        self.calls.append(("observation", snapshot.observer, snapshot.window))
        self.prior_states.append((snapshot.observer, snapshot.window, prior))
        return NS(state=snapshot.window, events=())

    def assess_security(self, snapshot, observation, prior, policy):
        self.calls.append(("security", snapshot.observer, snapshot.window))
        return NS(state=snapshot.window, events=())

    def reassess(self, snapshot, windows, history, policy):
        self.reassessed.append((snapshot.observer, windows, len(history)))
        return NS(observation_state="corrected", security_state="corrected",
                  events=({"type": "HistoryCorrection", "payload": {"windows": list(windows)}},))

    # mission
    def evaluate_mission(self, context, commands, prior):
        self.calls.append(("apply", context.observer, context.window))
        self.commands += [(context.observer, context.window, d.card["commandId"], d.delivered_ms)
                          for d, _ in commands]
        requests = ()
        if self.lsc_request and self.lsc_request[0] == context.window:
            requests = (self.lsc_request[1],)
        if self.lsc_after:
            command_id, request = self.lsc_after
            received = any(c[0] == context.observer and c[2] == command_id for c in self.commands)
            if received and not any(r.accepted for _, r in self.lsc_results):
                requests = (request,)
        requests = tuple(r for r in requests if r["platform_id"] == context.observer)
        return NS(state="task", lsc_requests=requests, events=())

    def apply_lsc_result(self, task_state, result):
        self.lsc_results.append((task_state, result))
        return NS(state=task_state, lsc_requests=(), events=({"type": "TaskStatus"},))

    # audit
    def write_audit(self, events, input_files, metadata, out_dir):
        self.audit_calls.append((events, input_files, metadata))
        return "audit"
