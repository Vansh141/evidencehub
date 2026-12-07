"""Upload validation: extension allow-list, size limit, and content sniffing.

We never trust the client-provided Content-Type. The file extension selects the
parser, and the bytes must actually look like that format.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

MIME_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "md": "text/markdown",
    "txt": "text/plain",
    "html": "text/html",
}
EXTENSION_ALIASES = {"markdown": "md", "htm": "html", "text": "txt"}

# Zip-bomb guards for DOCX.
MAX_DOCX_UNCOMPRESSED = 200 * 1024 * 1024
MAX_DOCX_ENTRIES = 5000


class UploadRejected(ValueError):
    def __init__(self, message: str, code: str = "upload_rejected") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ValidatedFile:
    filename: str
    file_type: str
    mime_type: str
    title: str


def sanitize_filename(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    name = re.sub(r"[^\w.\- ()]+", "_", name).strip(" .")
    return (name or "upload")[:200]


def title_from_filename(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0]
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    return stem[:1].upper() + stem[1:] if stem else "Untitled document"


def _looks_like_text(data: bytes) -> bool:
    if b"\x00" in data[:8192]:
        return False
    try:
        data.decode("utf-8-sig")
        return True
    except UnicodeDecodeError:
        return False


def _check_docx(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_DOCX_ENTRIES:
                raise UploadRejected("This DOCX contains too many internal files.")
            if sum(i.file_size for i in infos) > MAX_DOCX_UNCOMPRESSED:
                raise UploadRejected("This DOCX expands to an unreasonably large size.")
            if "word/document.xml" not in zf.namelist():
                raise UploadRejected("This file is not a valid Word (.docx) document.")
    except zipfile.BadZipFile as exc:
        raise UploadRejected("This file is not a valid Word (.docx) document.") from exc


def validate_upload(
    filename: str, data: bytes, *, allowed_types: list[str], max_bytes: int
) -> ValidatedFile:
    clean_name = sanitize_filename(filename)
    ext = clean_name.rsplit(".", 1)[-1].lower() if "." in clean_name else ""
    ext = EXTENSION_ALIASES.get(ext, ext)
    if ext not in MIME_TYPES or ext not in allowed_types:
        allowed = ", ".join(sorted(f".{t}" for t in allowed_types))
        raise UploadRejected(f"Unsupported file type. Allowed: {allowed}.", "unsupported_type")
    if not data:
        raise UploadRejected("The file is empty.", "empty_file")
    if len(data) > max_bytes:
        raise UploadRejected(
            f"The file is too large (max {max_bytes // (1024 * 1024)} MB).", "file_too_large"
        )

    if ext == "pdf":
        if not data.lstrip()[:5] == b"%PDF-":
            raise UploadRejected("This file is not a valid PDF.", "invalid_content")
    elif ext == "docx":
        _check_docx(data)
    elif not _looks_like_text(data):
        raise UploadRejected("This file does not look like UTF-8 text.", "invalid_content")

    return ValidatedFile(
        filename=clean_name,
        file_type=ext,
        mime_type=MIME_TYPES[ext],
        title=title_from_filename(clean_name),
    )
