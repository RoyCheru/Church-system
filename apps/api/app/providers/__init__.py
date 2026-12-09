"""External services behind interfaces (ADR-016). Built once per app; tests swap them."""

from pathlib import Path

from flask import Flask, current_app

from app.config import Settings
from app.providers.extraction import ExtractionProvider, build_extraction
from app.providers.sms import SmsProvider, build_sms
from app.providers.storage import StorageProvider, build_storage

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "registers"


def init_providers(app: Flask, settings: Settings) -> None:
    app.extensions["storage"] = build_storage(settings)
    app.extensions["extraction"] = build_extraction(settings, FIXTURES)
    app.extensions["sms"] = build_sms(settings)


def storage() -> StorageProvider:
    provider: StorageProvider = current_app.extensions["storage"]
    return provider


def extraction() -> ExtractionProvider:
    provider: ExtractionProvider = current_app.extensions["extraction"]
    return provider


def sms_gateway() -> SmsProvider:
    provider: SmsProvider = current_app.extensions["sms"]
    return provider
