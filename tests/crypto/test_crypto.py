"""WP04 kripto testleri: gerçek liboqs ML-DSA-87 ile (T05 desteği, T08)."""
from __future__ import annotations

import base64
import dataclasses
import json
import shutil
from types import MappingProxyType

import pytest

from fixtures.liboqs import require_liboqs

require_liboqs()

import oqs  # noqa: E402

from engine.contracts import SetupError, validate_draft
from engine.crypto import (
    ALGORITHM,
    CanonicalError,
    KeyContextError,
    canonical_bytes,
    content_id,
    declared_signers,
    load_key_context,
    record_id,
    verify_command,
    verify_record,
)
from engine.crypto.keys import PUBLIC_FILE, SIGNATURE_FILE
from engine.crypto.signing import SigningError, prepare_keys
from fixtures.wp04 import card, key_context, record


def _edit(path, change):
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def _flip(encoded):
    raw = bytearray(base64.b64decode(encoded))
    raw[100] ^= 1
    return base64.b64encode(bytes(raw)).decode("ascii")


# --- kütüphane ve kanonik biçim -------------------------------------------------------------


def test_liboqs_ml_dsa_87_smoke():
    signer, verifier = oqs.Signature(ALGORITHM), oqs.Signature(ALGORITHM)
    public = signer.generate_keypair()
    signature = signer.sign_with_ctx_str(b"message", b"context")
    assert (len(public), len(signature)) == (2592, 4627)
    assert verifier.verify_with_ctx_str(b"message", signature, b"context", public)
    assert not verifier.verify_with_ctx_str(b"message!", signature, b"context", public)
    assert not verifier.verify_with_ctx_str(b"message", signature, b"other", public)


def test_canonical_bytes():
    assert canonical_bytes({"b": 1, "a": [True, None, "ş"]}) == canonical_bytes({"a": [True, None, "ş"], "b": 1})
    assert canonical_bytes({"a": 1, "b": "x"}) == b'{"a":1,"b":"x"}'
    for bad in ({"x": 1.5}, {1: "x"}, {"x": {1, 2}}):
        with pytest.raises(CanonicalError):
            canonical_bytes(bad)


def test_conflicting_records_get_distinct_ids():
    seen = record("OBS-UAV-11-090", 450_000, "UAV-1", "D")
    absent = record("OBS-UAV-11-090", 450_000, "UAV-1", "N")
    assert record_id(seen) != record_id(absent)
    assert record_id(dict(reversed(list(seen.items())))) == record_id(seen)
    assert content_id("command", seen) != record_id(seen)  # alan ayrımı
    assert len(record_id(seen)) == 32


# --- kayıt doğrulama --------------------------------------------------------------------------


def test_valid_record_verifies_once(tmp_path):
    rec = record("OBS-1", 1000, "UAV-1")
    ctx = key_context(tmp_path, [rec])
    first = verify_record(rec, ctx)
    assert first.valid and first.record_id == record_id(rec)
    assert first.signers == ("UAV-1",) and first.events == ()
    assert verify_record(dict(rec), ctx) is first  # önbellek: aynı içerik yeniden doğrulanmaz


def test_forged_record_is_really_rejected(tmp_path):
    """UAV-1'in anahtarıyla USV-1 adına atılan imza gerçek doğrulamada düşer (T05 desteği)."""
    forged = record("OBS-2", 2000, "USV-1", signedBy="UAV-1")
    result = verify_record(forged, key_context(tmp_path, [forged]))
    assert not result.valid and result.reason == "bad-signature" and result.signers == ()
    (event,) = result.events
    validate_draft("evidence", event)
    assert (event["type"], event["subject"]) == ("RecordRejected", "USV-1")
    assert event["payload"] == {"record_id": record_id(forged), "obs_id": "OBS-2", "reason": "bad-signature"}


def test_altered_signature_bytes_are_rejected(tmp_path):
    rec = record("OBS-3", 3000, "UAV-1")
    key_context(tmp_path, [rec])
    _edit(tmp_path / "keys" / SIGNATURE_FILE,
          lambda d: d["records"][record_id(rec)].update(signature=_flip(d["records"][record_id(rec)]["signature"])))
    assert verify_record(rec, load_key_context(tmp_path / "keys")).reason == "bad-signature"


def test_unknown_signer_is_rejected_and_cache_is_not_shared(tmp_path):
    rec = record("OBS-4", 4000, "UAV-1")
    ctx = key_context(tmp_path, [rec])
    assert verify_record(rec, ctx).valid
    stripped = dataclasses.replace(ctx, public_keys=MappingProxyType({}))  # yeni bağlam, boş önbellek
    assert verify_record(rec, stripped).reason == "unknown-signer"


def test_signer_mismatch_is_rejected(tmp_path):
    rec = record("OBS-4b", 4000, "UAV-1")
    key_context(tmp_path, [rec])
    _edit(tmp_path / "keys" / SIGNATURE_FILE, lambda d: d["records"][record_id(rec)].update(signer="USV-1"))
    assert verify_record(rec, load_key_context(tmp_path / "keys")).reason == "signer-mismatch"


def test_record_signature_cannot_pass_as_command_signature(tmp_path):
    rec = record("OBS-4c", 4000, "UAV-1")
    ctx = key_context(tmp_path, [rec])
    signature = ctx.records[record_id(rec)].signature
    message, public = canonical_bytes(rec), ctx.public_keys["UAV-1"]
    assert ctx.verify("record", message, signature, public)
    assert not ctx.verify("command", message, signature, public)  # FIPS 204 bağlam dizgisi


def test_keys_from_another_generation_are_refused(tmp_path):
    rec = record("OBS-4d", 4000, "UAV-1")
    key_context(tmp_path / "one", [rec])
    key_context(tmp_path / "two", [rec])
    shutil.copyfile(tmp_path / "two" / "keys" / SIGNATURE_FILE, tmp_path / "one" / "keys" / SIGNATURE_FILE)
    with pytest.raises(KeyContextError, match="anahtar üretimine"):
        load_key_context(tmp_path / "one" / "keys")


def test_read_only_mapping_record_has_the_same_id(tmp_path):
    rec = record("OBS-4e", 4000, "UAV-1", recipients=["A"])
    ctx = key_context(tmp_path, [rec])
    proxy = MappingProxyType({**rec, "recipients": ("A",)})
    assert record_id(proxy) == record_id(rec) and verify_record(proxy, ctx).valid


def test_changed_input_stops_the_run(tmp_path):
    rec = record("OBS-5", 5000, "UAV-1")
    ctx = key_context(tmp_path, [rec])
    with pytest.raises(KeyContextError, match="make_keys"):
        verify_record(rec | {"value": "N"}, ctx)


def test_malformed_record_is_rejected_not_crashed(tmp_path):
    ctx = key_context(tmp_path)
    result = verify_record(record("OBS-6", 6000, "UAV-1", score=0.5), ctx)
    assert (result.valid, result.reason, result.record_id) == (False, "malformed-record", None)
    validate_draft("evidence", result.events[0])


# --- komut doğrulama (T08) --------------------------------------------------------------------


def test_single_signature_is_rejected(tmp_path):
    """T08 ve 23:20 sahnesi: tek imzalı (sahte) HOLD her alıcıda reddedilir."""
    command = card("CMD-1", 5000, ["A"], signers=["OP-1"], action="HOLD")
    result = verify_command(command, key_context(tmp_path, cards=[command]))
    assert (result.valid, result.reason, result.signers) == (False, "insufficient-signers", ("OP-1",))
    (event,) = result.events
    validate_draft("evidence", event)
    assert event["type"] == "CommandRejected" and event["payload"]["reason"] == "insufficient-signers"


def test_modified_card_content_is_rejected(tmp_path):
    """T08: imzadan sonra değiştirilmiş içerik reddedilir; run durmaz."""
    command = card("CMD-1b", 5000, ["B"], signers=["OP-1", "OP-2"], durationMs=600_000)
    ctx = key_context(tmp_path, cards=[command])
    assert verify_command(command, ctx).valid
    altered = verify_command(command | {"durationMs": 6_000_000}, ctx)
    assert (altered.valid, altered.reason, altered.signers) == (False, "bad-signature", ())


def test_two_distinct_operators(tmp_path):
    command = card("CMD-2", 5000, ["A"], signers=["OP-2", "OP-1"])
    result = verify_command(command, key_context(tmp_path, cards=[command]))
    assert result.valid and result.command_id == "CMD-2" and result.signers == ("OP-1", "OP-2")
    (event,) = result.events
    validate_draft("evidence", event)
    assert event["type"] == "CommandVerified" and event["payload"]["signers"] == ["OP-1", "OP-2"]


def test_same_operator_twice_is_not_two_signers(tmp_path):
    command = card("CMD-3", 5000, ["A"], signers=["OP-1", "OP-1"])
    result = verify_command(command, key_context(tmp_path, cards=[command]))
    assert not result.valid and result.reason == "duplicate-signer" and result.signers == ("OP-1",)
    assert result.events[0]["type"] == "CommandRejected"


def test_missing_operator_signature(tmp_path):
    command = card("CMD-4", 5000, ["A"], signers=["OP-1", "OP-2"])
    key_context(tmp_path, cards=[command])
    _edit(tmp_path / "keys" / SIGNATURE_FILE,
          lambda d: d["commands"].update({"CMD-4": [a for a in d["commands"]["CMD-4"] if a["signer"] != "OP-2"]}))
    result = verify_command(command, load_key_context(tmp_path / "keys"))
    assert (result.valid, result.reason, result.signers) == (False, "bad-signature", ("OP-1",))


def test_card_without_command_id_is_malformed(tmp_path):
    ctx = key_context(tmp_path)
    for command in ({"t": 0, "recipients": ["A"]}, card("", 0, ["A"])):
        result = verify_command(command, ctx)
        assert (result.valid, result.reason, result.command_id) == (False, "malformed-command", None)


def test_card_without_signers_is_malformed(tmp_path):
    ctx = key_context(tmp_path)
    result = verify_command(card("CMD-6", 0, ["A"]), ctx)
    assert (result.valid, result.reason, result.command_id) == (False, "malformed-command", "CMD-6")


def test_only_operators_sign_commands(tmp_path):
    ctx = key_context(tmp_path, cards=[card("CMD-7", 0, ["A"], signers=["OP-1"])])
    for signers in (["UAV-1"], ["Mallory", "Eve"], ["OP-1", "USV-1"]):
        result = verify_command(card("CMD-8", 0, ["A"], signers=signers), ctx)
        assert (result.valid, result.reason) == (False, "unknown-signer"), signers


def test_declared_signers_shape():
    assert declared_signers({"signers": ["OP-2", "OP-1"]}) == ("OP-2", "OP-1")
    for bad in (None, "OP-1", [], [""], [1]):
        with pytest.raises(CanonicalError):
            declared_signers({"signers": bad} if bad is not None else {})


# --- anahtar klasörü --------------------------------------------------------------------------


def test_key_context_errors(tmp_path):
    assert issubclass(KeyContextError, SetupError)  # runner eksik modül gibi ele alır
    with pytest.raises(KeyContextError, match="make_keys"):
        load_key_context(tmp_path / "none")
    key_context(tmp_path, [record("OBS-7", 7000, "UAV-1")])
    _edit(tmp_path / "keys" / PUBLIC_FILE, lambda d: d.update(algorithm="ML-DSA-44"))
    with pytest.raises(KeyContextError):
        load_key_context(tmp_path / "keys")
    with pytest.raises(KeyContextError):
        verify_record(record("OBS-7", 7000, "UAV-1"), object())


def test_prepare_keys_signs_inputs_without_writing_secret_keys(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    platforms = [{"id": p} for p in ("UAV-1", "USV-1", "USV-3")]
    rec, forged = record("OBS-8", 8000, "UAV-1"), record("OBS-9", 9000, "USV-1", signedBy="UAV-1")
    command = card("CMD-5", 9000, ["ALL"], signers=["OP-1", "OP-2"])
    for name, content in (("scenario.json", {"platforms": platforms}), ("observations.json", [rec]),
                          ("adversary.json", [forged]), ("operator_cards.json", [command])):
        (data / name).write_text(json.dumps(content), encoding="utf-8")
    summary = prepare_keys(data, tmp_path / "keys")
    assert sorted(p.name for p in (tmp_path / "keys").iterdir()) == [
        "manifest.json", "public_keys.json", "signatures.json"]
    assert summary["identities"] == ["OP-1", "OP-2", "UAV-1", "USV-1", "USV-3"]
    assert summary["secret_keys_written"] is False and set(summary["inputs_sha256"]) == {
        "scenario.json", "observations.json", "adversary.json", "operator_cards.json"}
    secret_length = oqs.Signature(ALGORITHM).details["length_secret_key"]
    for path in (tmp_path / "keys").iterdir():
        for value in _strings(json.loads(path.read_text(encoding="utf-8"))):
            try:
                assert len(base64.b64decode(value, validate=True)) != secret_length, path.name
            except ValueError:
                pass
    ctx = load_key_context(tmp_path / "keys")
    assert verify_record(rec, ctx).valid and not verify_record(forged, ctx).valid
    assert verify_command(command, ctx).signers == ("OP-1", "OP-2")


@pytest.mark.parametrize("bad_card", [card("C", 0, ["A"]), card("C", 0, ["A"], signers=["UAV-1"])])
def test_prepare_keys_rejects_cards_without_operator_signers(tmp_path, bad_card):
    data = tmp_path / "data"
    data.mkdir()
    (data / "scenario.json").write_text(json.dumps({"platforms": [{"id": "UAV-1"}]}), encoding="utf-8")
    (data / "operator_cards.json").write_text(json.dumps([bad_card]), encoding="utf-8")
    with pytest.raises(SigningError, match="kart 'C'"):
        prepare_keys(data, tmp_path / "keys")


def test_prepare_keys_rejects_two_cards_with_one_id(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "scenario.json").write_text(json.dumps({"platforms": [{"id": "UAV-1"}]}), encoding="utf-8")
    pair = [card("C", 0, ["A"], signers=["OP-1", "OP-2"]), card("C", 1, ["A"], signers=["OP-1", "OP-2"])]
    (data / "operator_cards.json").write_text(json.dumps(pair), encoding="utf-8")
    with pytest.raises(SigningError, match="aynı commandId"):
        prepare_keys(data, tmp_path / "keys")


def test_prepare_keys_rejects_unknown_signed_by(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "scenario.json").write_text(json.dumps({"platforms": [{"id": "UAV-1"}]}), encoding="utf-8")
    (data / "adversary.json").write_text(json.dumps([record("X", 0, "UAV-1", signedBy="UAV-99")]),
                                         encoding="utf-8")
    with pytest.raises(SigningError, match="UAV-99"):
        prepare_keys(data, tmp_path / "keys")


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
