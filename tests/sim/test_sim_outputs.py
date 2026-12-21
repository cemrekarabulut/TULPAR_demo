"""Çıktı klasörünün güvenliği. Bütün silme ve çakışma denemeleri tmp_path altındadır."""
import hashlib
import json

import pytest
from sim_doubles import Doubles
from test_sim_runner import MINI, MINI_DIR, go, lsc_request, read, write_inputs

from engine.__main__ import main
from engine.sim import outputs
from engine.sim.outputs import MARKER_NAME, OUTPUT_NAMES, OutputConflictError
from engine.sim.ports import Modules
from engine.sim.runner import run

REPLAY = "replay.INCOMPLETE.jsonl"


class AuditDouble(Doubles):
    """Özgür'ün audit paketi gibi iki dosya yazar; istenirse yazdıktan sonra hata verir."""

    def __init__(self, fail=False):
        super().__init__()
        self.fail = fail

    def write_audit(self, events, input_files, metadata, out_dir):
        (out_dir / "manifest.json").write_text(json.dumps(metadata), encoding="utf-8")
        (out_dir / "decision_digest.txt").write_text("özet", encoding="utf-8")
        if self.fail:
            raise ZeroDivisionError


def files(folder):
    """Klasördeki her şeyin içeriği; alt klasörler dahil."""
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob("*") if p.is_file()}


def start_run(out):
    run(MINI, Modules(), out)


def start_cli(out):
    return main(["run", "--data", str(MINI_DIR), "--out", str(out), "--allow-incomplete"])


def cli_bad_input(out):
    return main(["run", "--data", str(out / "yok"), "--out", str(out)])


# --- İlgisiz dosyalar ---------------------------------------------------------

@pytest.mark.parametrize("name", OUTPUT_NAMES)
def test_unrelated_files_survive_and_stop_the_run(tmp_path, capsys, name):
    (tmp_path / name).write_text('{"name": "başka proje"}', encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / name).write_text("alt klasör", encoding="utf-8")
    before = files(tmp_path)
    with pytest.raises(OutputConflictError, match=name):
        start_run(tmp_path)
    assert files(tmp_path) == before
    assert start_cli(tmp_path) == 2 and name in capsys.readouterr().err
    assert files(tmp_path) == before
    assert cli_bad_input(tmp_path) == 2
    assert files(tmp_path) == before


def test_a_folder_with_an_output_name_is_a_conflict(tmp_path):
    (tmp_path / "manifest.json").mkdir()
    with pytest.raises(OutputConflictError, match="manifest.json"):
        start_run(tmp_path)
    assert (tmp_path / "manifest.json").is_dir()


def test_out_must_be_a_folder(tmp_path):
    target = tmp_path / "notlar.txt"
    target.write_text("kullanıcı", encoding="utf-8")
    with pytest.raises(OutputConflictError, match="klasör"):
        start_run(target)
    assert start_cli(target) == 2 and cli_bad_input(target) == 2
    assert target.read_text(encoding="utf-8") == "kullanıcı"


# --- Motorun kendi çıktıları --------------------------------------------------

def test_own_outputs_are_replaced_by_the_next_run(tmp_path):
    (tmp_path / "notlar.txt").write_text("kullanıcı", encoding="utf-8")
    go(tmp_path, AuditDouble())
    assert set(files(tmp_path)) == {REPLAY, "manifest.json", "decision_digest.txt", MARKER_NAME,
                                    "notlar.txt"}
    start_run(tmp_path)  # audit yok: eski manifest ve özet de kalmamalı
    assert set(files(tmp_path)) == {REPLAY, MARKER_NAME, "notlar.txt"}
    assert read(tmp_path / REPLAY)[-1]["payload"]["status"].startswith("INCOMPLETE")


def test_a_run_that_cannot_start_removes_only_verified_old_outputs(tmp_path):
    go(tmp_path, AuditDouble())
    (tmp_path / "notlar.txt").write_text("kullanıcı", encoding="utf-8")
    assert cli_bad_input(tmp_path) == 2
    assert files(tmp_path).keys() == {"notlar.txt"}


def test_an_output_edited_by_the_user_is_kept(tmp_path):
    """Dosya adı ve klasör motorun olsa da içerik artık doğrulanamaz."""
    go(tmp_path, AuditDouble())
    (tmp_path / "manifest.json").write_text("elle düzenlendi", encoding="utf-8")
    with pytest.raises(OutputConflictError, match="manifest.json"):
        go(tmp_path, AuditDouble())
    assert files(tmp_path) == {"manifest.json": "elle düzenlendi".encode()}  # eski replay kalmadı
    with pytest.raises(OutputConflictError, match="manifest.json"):
        go(tmp_path, AuditDouble())


@pytest.mark.parametrize("marker", [
    "", "[]", "{}", '{"engine": "TULPAR demo", "files": []}',
    json.dumps({"engine": "başka araç", "files": {"replay.jsonl": hashlib.sha256(b"x").hexdigest()}})])
def test_a_foreign_or_unreadable_marker_gives_no_right_to_delete(tmp_path, marker):
    (tmp_path / MARKER_NAME).write_text(marker, encoding="utf-8")
    (tmp_path / "replay.jsonl").write_bytes(b"x")
    before = files(tmp_path)
    with pytest.raises(OutputConflictError, match=MARKER_NAME):
        start_run(tmp_path)
    assert cli_bad_input(tmp_path) == 2
    assert files(tmp_path) == before


def test_a_marker_cannot_point_at_other_files(tmp_path):
    out = tmp_path / "out"
    start_run(out)
    digest = hashlib.sha256(b"x").hexdigest()
    marker = json.loads((out / MARKER_NAME).read_text(encoding="utf-8"))
    marker["files"].update({"../dis.txt": digest, "ic.txt": digest})
    (out / MARKER_NAME).write_text(json.dumps(marker), encoding="utf-8")
    for path in (tmp_path / "dis.txt", out / "ic.txt"):
        path.write_bytes(b"x")
    assert cli_bad_input(out) == 2
    assert files(tmp_path) == {"dis.txt": b"x", "out/ic.txt": b"x"}


# --- Başarısız koşu -----------------------------------------------------------

def test_audit_failure_removes_only_this_runs_files(tmp_path):
    (tmp_path / "notlar.txt").write_text("kullanıcı", encoding="utf-8")
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    before = files(tmp_path)
    with pytest.raises(ZeroDivisionError):
        go(tmp_path, AuditDouble(fail=True))
    assert files(tmp_path) == before


@pytest.mark.parametrize("fail", [False, True])
def test_foreign_replay_created_during_audit_is_never_owned_or_deleted(tmp_path, fail):
    class ConcurrentAudit(AuditDouble):
        def write_audit(self, events, input_files, metadata, out_dir):
            # Başka bir yazıcı koşu başladıktan sonra asıl çıktı dizinine dosya bırakıyor.
            (tmp_path / "replay.jsonl").write_bytes(b"foreign")
            return super().write_audit(events, input_files, metadata, out_dir)

    if fail:
        with pytest.raises(ZeroDivisionError):
            go(tmp_path, ConcurrentAudit(fail=True))
    else:
        go(tmp_path, ConcurrentAudit())
        owned = json.loads((tmp_path / MARKER_NAME).read_text(encoding="utf-8"))["files"]
        assert set(owned) == {REPLAY, "manifest.json", "decision_digest.txt"}
    assert (tmp_path / "replay.jsonl").read_bytes() == b"foreign"
    with pytest.raises(OutputConflictError, match="replay.jsonl"):
        start_run(tmp_path)
    assert files(tmp_path) == {"replay.jsonl": b"foreign"}


@pytest.mark.parametrize("name", [REPLAY, "manifest.json", "decision_digest.txt", MARKER_NAME])
def test_late_output_collision_preserves_foreign_file_and_rolls_back(tmp_path, name):
    class ConcurrentAudit(AuditDouble):
        def write_audit(self, events, input_files, metadata, out_dir):
            (tmp_path / name).write_bytes(b"foreign")
            return super().write_audit(events, input_files, metadata, out_dir)

    with pytest.raises(OutputConflictError, match=name):
        go(tmp_path, ConcurrentAudit())
    assert files(tmp_path) == {name: b"foreign"}


@pytest.mark.parametrize("replace_file", [True, False])
def test_rollback_does_not_remove_a_replaced_or_edited_file(tmp_path, monkeypatch, replace_file):
    publish = outputs._publish_file
    replay = tmp_path / REPLAY
    expected = {}

    def interrupt_publish(source, target):
        if target.name == MARKER_NAME:
            if replace_file:
                # İçeriği aynı olan farklı bir dosya.
                replacement = tmp_path / "replacement"
                replacement.write_bytes(replay.read_bytes())
                replacement.replace(replay)
            else:
                replay.write_bytes(b"changed")
            expected[REPLAY] = replay.read_bytes()
            raise OSError("publication interrupted")
        publish(source, target)

    monkeypatch.setattr(outputs, "_publish_file", interrupt_publish)
    with pytest.raises(OSError, match="publication interrupted"):
        go(tmp_path, AuditDouble())
    assert files(tmp_path) == expected


def test_audit_is_not_reached_when_its_file_belongs_to_someone_else(tmp_path):
    """Audit paketi manifest.json'u kendisi yazar; çakışma o yazmadan önce yakalanmalı."""
    (tmp_path / "manifest.json").write_text("kullanıcı", encoding="utf-8")
    d = AuditDouble(fail=True)
    with pytest.raises(OutputConflictError):
        go(tmp_path, d)
    assert d.calls == [] and files(tmp_path) == {"manifest.json": "kullanıcı".encode()}


def test_a_crashed_run_does_not_block_the_next_one(tmp_path):
    broken = Doubles()
    broken.evaluate_mission = lambda context, commands, prior: type("R", (), {
        "state": None, "events": (), "lsc_requests": (lsc_request(-8600, platform="USV-3"),)})
    with pytest.raises(ValueError, match="hedef isteyemez"):
        go(tmp_path, broken)
    assert files(tmp_path) == {}
    go(tmp_path, Doubles())


def test_a_broken_dependency_also_removes_old_outputs(tmp_path, monkeypatch, capsys):
    data, out = tmp_path / "data", tmp_path / "out"
    data.mkdir()
    write_inputs(data)
    start_run(out)

    def broken(name):
        raise ModuleNotFoundError("No module named 'oqs'", name="oqs")
    monkeypatch.setattr("engine.sim.ports.importlib.import_module", broken)
    # Eksik paket sayılmaz (--allow-incomplete de geçmez); CLI HATA satırıyla durur.
    assert main(["run", "--data", str(data), "--out", str(out), "--allow-incomplete"]) == 2
    assert "HATA: bağımlılık yüklenemedi: No module named 'oqs'" in capsys.readouterr().err
    assert files(out) == {}
