"""TLS context for MAX API (сертификат НУЦ Минцифры)."""

from __future__ import annotations

import hashlib
import ssl
from pathlib import Path

ROOT_CA_PATH = Path(__file__).resolve().parent / "certs" / "russian_trusted_root_ca.crt"
ROOT_CA_SHA256 = "D26D2D0231B7C39F92CC738512BA54103519E4405D68B5BD703E9788CA8ECF31"


def _cert_sha256(path: Path) -> str:
    pem = path.read_text(encoding="ascii")
    der = ssl.PEM_cert_to_DER_cert(pem)
    return hashlib.sha256(der).hexdigest().upper()


def max_ssl_context() -> ssl.SSLContext:
    if not ROOT_CA_PATH.is_file():
        raise FileNotFoundError(f"Нет корневого сертификата: {ROOT_CA_PATH}")
    if _cert_sha256(ROOT_CA_PATH) != ROOT_CA_SHA256:
        raise RuntimeError("Отпечаток корневого сертификата Минцифры не совпал")

    context = ssl.create_default_context()
    context.load_verify_locations(cafile=str(ROOT_CA_PATH))
    return context
