"""Every BaseScraper subclass in app/scrapers/ is registered by class name on import."""

import importlib
import pkgutil

from app import scrapers
from app.scrapers.base import BaseScraper


def all_scrapers() -> dict[str, type[BaseScraper]]:
    for m in pkgutil.iter_modules(scrapers.__path__):
        importlib.import_module(f"{scrapers.__name__}.{m.name}")
    return {c.__name__: c for c in BaseScraper.__subclasses__()}
