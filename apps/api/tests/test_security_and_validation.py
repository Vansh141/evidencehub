from __future__ import annotations

import io
import json
import logging
import zipfile

import pytest

from evidencehub.ingestion.validation import UploadRejected, sanitize_filename, validate_upload
from evidencehub.logging_config import JsonFormatter, redact
from evidencehub.ratelimit import MemoryRateLimiter
from evidencehub.security import hash_password, hash_token, verify_password
from evidencehub.storage import LocalStorage

ALLOWED = ["pdf", "docx", "md", "txt", "html"]


def test_password_hashing_roundtrip() -> None:
    hashed = hash_password("correct horse battery staple")
    assert hashed.startswith("$argon2id$")
    assert verify_password("correct horse battery staple", hashed)
    assert not verify_password("wrong", hashed)
    assert not verify_password("x", "not-a-hash")


def test_session_tokens_are_stored_hashed() -> None:
    assert len(hash_token("abc")) == 64 and hash_token("abc") != "abc"


def test_redaction_of_sensitive_keys_and_patterns() -> None:
    data = {
        "password": "hunter2",
        "nested": {"api_key": "x"},
        "msg": "key sk-ant-abcdefghijklmnop and Bearer abc.def.ghijkl",
    }
    out = redact(data)
    assert out["password"] == "[REDACTED]" and out["nested"]["api_key"] == "[REDACTED]"
    assert "sk-ant" not in out["msg"] and "abc.def" not in out["msg"]


def test_json_log_lines_are_redacted() -> None:
    record = logging.LogRecord(
        "t", logging.INFO, __file__, 1, "connecting to postgresql://user:secret@db/x", None, None
    )
    record.password = "hunter2"
    line = json.loads(JsonFormatter().format(record))
    assert "secret@" not in line["msg"] and line["password"] == "[REDACTED]"


def test_memory_rate_limiter_fixed_window() -> None:
    now = [1000.0]
    limiter = MemoryRateLimiter(clock=lambda: now[0])
    results = [limiter.hit("chat:u1", 3, 60)[0] for _ in range(4)]
    assert results == [True, True, True, False]
    now[0] += 60
    assert limiter.hit("chat:u1", 3, 60)[0]


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("malware.exe", b"MZ...", "unsupported_type"),
        ("empty.txt", b"", "empty_file"),
        ("fake.pdf", b"hello", "invalid_content"),
        ("fake.docx", b"not a zip", "upload_rejected"),
        ("binary.md", b"\x00\x01\x02", "invalid_content"),
    ],
)
def test_upload_validation_rejects_bad_files(name: str, data: bytes, code: str) -> None:
    with pytest.raises(UploadRejected) as exc:
        validate_upload(name, data, allowed_types=ALLOWED, max_bytes=1024)
    assert exc.value.code == code


def test_upload_size_limit() -> None:
    with pytest.raises(UploadRejected) as exc:
        validate_upload("big.txt", b"a" * 2048, allowed_types=ALLOWED, max_bytes=1024)
    assert exc.value.code == "file_too_large"


def test_docx_without_document_xml_is_rejected() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(UploadRejected):
        validate_upload("x.docx", buf.getvalue(), allowed_types=ALLOWED, max_bytes=10**6)


def test_valid_upload_and_filename_sanitizing() -> None:
    v = validate_upload(
        "../../etc/Expense_policy.MD", b"# Hi", allowed_types=ALLOWED, max_bytes=1024
    )
    assert v.file_type == "md" and v.filename == "Expense_policy.MD"
    assert v.title == "Expense policy"
    assert sanitize_filename("a<b>c?.txt") == "a_b_c_.txt"


def test_local_storage_blocks_path_traversal(tmp_path: object) -> None:
    storage = LocalStorage(tmp_path)  # type: ignore[arg-type]
    uri = storage.save("org/doc/file.txt", b"data")
    assert storage.read(uri) == b"data"
    with pytest.raises(ValueError):
        storage.save("../outside.txt", b"x")
    storage.delete(uri)


def test_list_settings_accept_csv_and_json(monkeypatch):
    from evidencehub.config import Settings

    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000, https://app.example.com")
    monkeypatch.setenv("ALLOWED_FILE_TYPES", '["pdf", "md"]')
    settings = Settings()
    assert settings.cors_origins == ["http://localhost:3000", "https://app.example.com"]
    assert settings.allowed_file_types == ["pdf", "md"]
