"""WP04 kanıt deposu testleri: tekrar ayıklama, salt okunur görünüm, uzlaştırma (T07 depo tarafı)."""
from __future__ import annotations

import json

import pytest

from fixtures.liboqs import require_liboqs

require_liboqs()

from engine import evidence
from engine.contracts import validate_draft
from engine.crypto import record_id, verify_record
from engine.types import VerificationResult
from fixtures.wp04 import key_context, record


@pytest.fixture(autouse=True)
def clean_store():
    evidence.reset()
    yield
    evidence.reset()


def pairs(ctx, *records):
    return [(r, verify_record(r, ctx)) for r in records]


def ids(*records):
    return tuple(record_id(r) for r in records)


def test_ingest_adds_valid_records_once(tmp_path):
    a, b = record("O1", 1000, "UAV-1"), record("O2", 7000, "USV-1")
    ctx = key_context(tmp_path, [a, b])
    delta = evidence.ingest("USV-3", pairs(ctx, a, b))
    assert delta.observer == "USV-3" and delta.added == ids(a, b) and delta.affected_windows == (0, 1)
    for event in delta.events:
        validate_draft("evidence", event)
    assert [(e["subject"], e["payload"]["window"], e["payload"]["via"]) for e in delta.events] == [
        ("UAV-1", 0, "push"), ("USV-1", 1, "push")]
    again = evidence.ingest("USV-3", pairs(ctx, a))
    assert (again.added, again.affected_windows, again.events) == ((), (), ())


def test_invalid_records_never_enter(tmp_path):
    forged = record("O3", 1000, "USV-1", signedBy="UAV-1")
    ctx = key_context(tmp_path, [forged])
    delta = evidence.ingest("UAV-1", pairs(ctx, forged))
    assert (delta.added, delta.events) == ((), ())  # ret olayını verify_record üretir
    assert evidence.snapshot("UAV-1", 0).records == ()


def test_conflicting_pair_is_kept(tmp_path):
    seen = record("OBS-UAV-11-090", 450_000, "UAV-1", "D")
    absent = record("OBS-UAV-11-090", 450_000, "UAV-1", "N")
    ctx = key_context(tmp_path, [seen, absent])
    assert evidence.ingest("USV-3", pairs(ctx, seen, absent)).added == ids(seen, absent)
    stored = evidence.snapshot("USV-3", 90).records
    assert {body["value"] for body, _ in stored} == {"D", "N"}


def test_verification_must_match_record_content(tmp_path):
    a = record("O4", 1000, "UAV-1")
    with pytest.raises(ValueError, match="içerik kimliği"):
        evidence.ingest("USV-3", [(a, VerificationResult(True, record_id="O4"))])


def test_snapshot_is_read_only_and_keeps_content(tmp_path):
    a = record("O5", 1000, "UAV-1", recipients=["A"], extra={"note": "ş"})
    ctx = key_context(tmp_path, [a])
    evidence.ingest("USV-3", pairs(ctx, a))
    snap = evidence.snapshot("USV-3", 0)
    body, check = snap.records[0]
    with pytest.raises(TypeError):
        body["value"] = "N"
    with pytest.raises(TypeError):
        body["extra"]["note"] = "x"
    with pytest.raises(TypeError):
        body["recipients"].append("B")
    assert body == a  # salt okunur ama girdiyle eşit
    # Runner kaydı içeriğinden tanır: json.dumps(dict(kayıt), sort_keys=True, ensure_ascii=False)
    assert json.dumps(dict(body), sort_keys=True, ensure_ascii=False) == json.dumps(
        a, sort_keys=True, ensure_ascii=False)
    assert check.valid and record_id(body) == check.record_id
    assert verify_record(body, ctx) is check  # pull ile dönen kayıt aynı sonucu bulur


def test_digest_and_order_do_not_depend_on_arrival_order(tmp_path):
    x, y = record("O6", 9000, "UAV-1"), record("O7", 2000, "USV-1")
    ctx = key_context(tmp_path, [x, y])
    evidence.ingest("UAV-1", pairs(ctx, x, y))
    evidence.ingest("USV-1", pairs(ctx, y))
    evidence.ingest("USV-1", pairs(ctx, x))
    first, second = evidence.snapshot("UAV-1", 2), evidence.snapshot("USV-1", 2)
    assert first.digest == second.digest == evidence.digest_of(ids(x, y))
    assert [b["obsId"] for b, _ in first.records] == [b["obsId"] for b, _ in second.records] == ["O7", "O6"]


def test_snapshot_does_not_fix_later_views(tmp_path):
    a = record("O8", 1000, "UAV-1")
    ctx = key_context(tmp_path, [a])
    early = evidence.snapshot("USV-3", 0)  # runner ilk Freeze'den önce eşin görünümünü okuyabilir
    evidence.ingest("USV-3", pairs(ctx, a))
    assert early.records == () and len(evidence.snapshot("USV-3", 0).records) == 1


def test_reconcile_processes_records_even_when_digests_match(tmp_path):
    a, b = record("O9", 1000, "UAV-1"), record("O10", 2000, "USV-1")
    ctx = key_context(tmp_path, [a, b])
    evidence.ingest("USV-3", pairs(ctx, a))
    own = evidence.snapshot("USV-3", 0).digest
    delta = evidence.reconcile("USV-3", "UAV-1", own, pairs(ctx, a, b))
    assert delta.added == ids(b)
    types = [e["type"] for e in delta.events]
    assert types == ["RecordAccepted", "PullDone"]
    assert delta.events[-1]["payload"] == {"offered": 2, "added": 1, "affected_windows": [0]}
    assert delta.events[0]["payload"]["via"] == "pull"


def test_late_record_reports_its_own_window_and_keeps_history(tmp_path):
    old, new = record("O11", 12_000, "UAV-1"), record("O12", 51_000, "USV-1")
    ctx = key_context(tmp_path, [old, new])
    evidence.ingest("USV-3", pairs(ctx, new))
    evidence.ingest("UAV-1", pairs(ctx, old))
    peer = evidence.snapshot("UAV-1", 10)
    delta = evidence.reconcile("USV-3", "UAV-1", peer.digest, pairs(ctx, old))
    assert delta.affected_windows == (2,)
    assert [e["type"] for e in delta.events] == ["DigestMismatch", "RecordAccepted", "PullDone"]
    # Sözleşme v0.3: uzlaştırma olaylarının öznesi eştir.
    assert [e["subject"] for e in delta.events if e["type"] != "RecordAccepted"] == ["UAV-1", "UAV-1"]
    for event in delta.events:
        validate_draft("evidence", event)
    assert [b["obsId"] for b, _ in evidence.snapshot("USV-3", 10).records] == ["O11", "O12"]


def test_second_copy_from_another_peer_has_no_window(tmp_path):
    a = record("O13", 3000, "UAV-1")
    ctx = key_context(tmp_path, [a])
    first = evidence.reconcile("USV-3", "UAV-1", "peer-1", pairs(ctx, a))
    second = evidence.reconcile("USV-3", "USV-1", "peer-2", pairs(ctx, a))
    assert first.affected_windows == (0,) and (second.added, second.affected_windows) == ((), ())
    assert second.events[-1]["payload"] == {"offered": 1, "added": 0, "affected_windows": []}


def test_reconcile_skips_invalid_pairs_without_new_events(tmp_path):
    good, forged = record("O15", 1000, "UAV-1"), record("O16", 1000, "USV-1", signedBy="UAV-1")
    ctx = key_context(tmp_path, [good, forged])
    delta = evidence.reconcile("USV-3", "UAV-1", "peer", pairs(ctx, forged, good))
    assert delta.added == ids(good)
    assert [e["type"] for e in delta.events] == ["DigestMismatch", "RecordAccepted", "PullDone"]


def test_reusing_the_store_for_a_new_run_fails_loudly(tmp_path):
    a = record("O17", 1000, "UAV-1")
    ctx = key_context(tmp_path, [a])
    evidence.ingest("USV-3", pairs(ctx, a))
    evidence.snapshot("USV-3", 0)
    evidence.snapshot("USV-3", 360)
    with pytest.raises(evidence.EvidenceStoreError, match="reset"):
        evidence.snapshot("USV-3", 0)  # aynı süreçte reset'siz ikinci run


def test_reset_starts_a_new_run(tmp_path):
    a = record("O14", 1000, "UAV-1")
    ctx = key_context(tmp_path, [a])
    evidence.ingest("USV-3", pairs(ctx, a))
    evidence.reset()
    assert evidence.snapshot("USV-3", 0).records == ()


def test_the_f3_pair_stays_two_records_under_one_obs_id(tmp_path):
    """Sözleşme v0.3 karar 6: F3 çifti (C3, OBS-UAV-11-090) obsId ile tekilleştirilmez."""
    d = record("OBS-UAV-11-090", 450_000, "USV-1", claim="C3", value="D")  # test anahtarlarında UAV-11 yok
    n = record("OBS-UAV-11-090", 450_000, "USV-1", claim="C3", value="N")
    ctx = key_context(tmp_path, [d, n])
    delta = evidence.ingest("USV-3", pairs(ctx, d, n))
    assert set(delta.added) == set(ids(d, n)) and len(set(ids(d, n))) == 2
    stored = evidence.snapshot("USV-3", 90).records
    assert sorted(b["value"] for b, _ in stored) == ["D", "N"]
    assert {b["obsId"] for b, _ in stored} == {"OBS-UAV-11-090"}
