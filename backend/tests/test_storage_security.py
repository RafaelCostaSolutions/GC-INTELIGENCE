from hashlib import sha256

import pytest

from app.legacy.services.storage import (
    detect_content_type,
    sign_hash,
    verify_signature,
)


def test_detects_pdf_from_magic_bytes():
    assert detect_content_type(b"%PDF-1.7\nexample") == "application/pdf"


def test_detects_png_from_magic_bytes():
    assert detect_content_type(b"\x89PNG\r\n\x1a\nexample") == "image/png"


def test_rejects_unknown_binary_content():
    with pytest.raises(ValueError, match="unsupported_type"):
        detect_content_type(b"\x00\xff\x00\x01")


def test_hmac_signature_binds_hash_and_user():
    file_hash = sha256(b"laudo").hexdigest()
    signature = sign_hash(file_hash, 12)
    assert verify_signature(file_hash, 12, signature)
    assert not verify_signature(file_hash, 13, signature)
    assert not verify_signature(sha256(b"alterado").hexdigest(), 12, signature)
