"""Çıktı dosyalarının adları ve sahipliği.

Dosya adı silme yetkisi vermez. Her başarılı koşu, yazdığı dosyaların SHA-256
özetini MARKER_NAME dosyasına kaydeder. Motor yalnız özeti bu kayıtla eşleşen
dosyayı siler; aynı adlı başka her dosya çakışmadır ve koşuyu durdurur.
"""
from __future__ import annotations

import hashlib
import json
import os
from contextlib import suppress
from pathlib import Path
from typing import Any

COMPLETE = "COMPLETE"
INCOMPLETE = "INCOMPLETE / TEST ONLY"
REPLAY_NAME = {COMPLETE: "replay.jsonl", INCOMPLETE: "replay.INCOMPLETE.jsonl"}
PARTIAL_NAME = "replay.partial"
AUDIT_NAMES = ("manifest.json", "decision_digest.txt")  # engine.audit yazar (plan s. 4)
OUTPUT_NAMES = (*REPLAY_NAME.values(), PARTIAL_NAME, *AUDIT_NAMES)
MARKER_NAME = ".tulpar-output.json"
_ENGINE = "TULPAR demo"


class OutputConflictError(RuntimeError):
    """Çıktı klasöründe motora ait olduğu doğrulanamayan bir dosya var."""


def prepare_outputs(out_dir: Path) -> None:
    """Klasörü yeni koşuya hazırlar. Dönüşte OUTPUT_NAMES'ten hiçbiri klasörde yoktur."""
    if out_dir.exists() and not out_dir.is_dir():
        raise OutputConflictError(f"çıktı yolu bir klasör değil: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    if conflicts := clear_outputs(out_dir):
        raise OutputConflictError(
            f"{out_dir} içinde motora ait olduğu doğrulanamayan dosyalar var, dokunulmadı: "
            f"{', '.join(conflicts)}. Başka bir --out seçin ya da dosyaları kendiniz taşıyın")


def clear_outputs(out_dir: Path) -> tuple[str, ...]:
    """Önceki koşunun doğrulanan çıktılarını siler; başarısız koşudan sonra eskisi yenisi sanılmasın.

    Doğrulanamadığı için bırakılan dosyaların adlarını döndürür.
    """
    out_dir = Path(out_dir)
    marker = out_dir / MARKER_NAME
    if owned := _read_marker(marker):
        for name in OUTPUT_NAMES:  # kayıttaki başka adlar dikkate alınmaz
            path = out_dir / name
            if name in owned and not path.is_symlink() and path.is_file() and _sha256(path) == owned[name]:
                path.unlink()
        marker.unlink()
    return tuple(name for name in (*OUTPUT_NAMES, MARKER_NAME)
                 if (out_dir / name).exists(follow_symlinks=False))


def publish_outputs(stage: Path, out_dir: Path, replay_name: str) -> None:
    """Yalnız bu koşunun hazırladığı dosyaları yayımlar. Sahiplik kaydı en son görünür."""
    files = {replay_name: _sha256(stage / replay_name)}
    for name in AUDIT_NAMES:
        path = stage / name
        if path.exists(follow_symlinks=False):
            if path.is_symlink() or not path.is_file():
                raise OutputConflictError(f"geçersiz audit çıktısı: {name}")
            files[name] = _sha256(path)
    with (stage / MARKER_NAME).open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps({"engine": _ENGINE, "files": files}, ensure_ascii=False, indent=2) + "\n")

    published = {}
    try:
        for name in files:
            source, target = stage / name, out_dir / name
            identity = source.stat()
            _publish_file(source, target)
            published[target] = identity
        _publish_file(stage / MARKER_NAME, out_dir / MARKER_NAME)
    except BaseException:
        for target in reversed(published):
            # Yayımdan sonra başka bir yazıcı dosyayı değiştirmiş veya yenilemiş olabilir.
            with suppress(FileNotFoundError):
                if (os.path.samestat(target.lstat(), published[target])
                        and _sha256(target) == files[target.name]):
                    target.unlink()
        raise


def _publish_file(source: Path, target: Path) -> None:
    """Hazır dosyayı tek işlemle ekler. Hedef son anda oluşsa bile üzerine yazılmaz."""
    try:
        if os.name == "nt":
            source.rename(target)  # Windows'ta rename mevcut hedefi reddeder
        else:
            target.hardlink_to(source)  # POSIX rename mevcut hedefi değiştirir
    except OSError as exc:
        if target.exists(follow_symlinks=False):
            raise OutputConflictError(f"koşu sırasında çıktı çakışması: {target}") from exc
        raise


def _read_marker(path: Path) -> dict[str, Any]:
    """Kayıttaki {dosya adı: özet}; kayıt yoksa ya da motorun biçiminde değilse boş."""
    if path.is_symlink() or not path.is_file():
        return {}
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:  # bozuk JSON veya UTF-8
        return {}
    if not isinstance(marker, dict) or marker.get("engine") != _ENGINE:
        return {}
    files = marker.get("files")
    return files if isinstance(files, dict) else {}


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
