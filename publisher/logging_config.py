"""
logging_config.py — Configuración centralizada de logging para el publisher.

Uso:
    from logging_config import get_logger
    logger = get_logger(__name__)
    logger.info("mensaje")
    logger.error("algo salió mal")
"""

import logging
import sys

# Flag para evitar reconfigurar múltiples veces
_configured = False


def configure_logging(level: int = logging.INFO) -> None:
    """Configura el root logger una sola vez."""
    global _configured
    if _configured:
        return
    _configured = True
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)-7s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(fmt)
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(level)


def get_logger(name: str) -> logging.Logger:
    """Obtiene un logger configurado para el módulo dado."""
    configure_logging()
    return logging.getLogger(name)
