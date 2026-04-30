# ============================================
# LangFuse Client — Singleton Wrapper
# ============================================

import logging
import os
from functools import lru_cache

# Disable OTel OTLP span exporter — LangFuse v4 uses OTel internally
# but sends data via its own API. Without a collector running, the
# default OTLP exporter logs "Failed to export span batch" errors.
os.environ.setdefault("OTEL_TRACES_EXPORTER", "none")

from langfuse import Langfuse

from src.config import get_settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_langfuse_client() -> Langfuse:
    """Get or create the LangFuse client singleton.

    Reads connection details from LangFuseSettings.
    Cached so only one client is created per process.

    Returns:
        Configured Langfuse client instance.
    """
    settings = get_settings()
    client = Langfuse(
        public_key=settings.langfuse.public_key,
        secret_key=settings.langfuse.secret_key,
        host=settings.langfuse.host,
    )
    logger.info(f"LangFuse client initialized: {settings.langfuse.host}")
    return client
