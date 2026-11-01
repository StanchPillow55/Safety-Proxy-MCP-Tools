#!/usr/bin/env python3
"""Safety-Proxy Server Entry Point."""

import logging
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

# Configure logging
logging.basicConfig(
    level=os.getenv("PROXY_LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)


def main():
    """Start the Safety-Proxy server."""
    try:
        # Import FastAPI app
        import uvicorn

        from proxy.main import app

        # Get configuration from environment (default loopback-only for local security)
        host = os.getenv("PROXY_HOST", "127.0.0.1")
        port = int(os.getenv("PROXY_PORT", "8000"))
        reload = os.getenv("PROXY_RELOAD", "false").lower() == "true"
        
        # Worker configuration optimized for high throughput
        # Default: 2 * CPU cores + 1 (common formula for I/O-bound apps)
        import multiprocessing
        cpu_count = multiprocessing.cpu_count()
        default_workers = (2 * cpu_count) + 1
        workers = int(os.getenv("PROXY_WORKERS", str(default_workers)))
        
        # Limit worker processes
        limit_max_requests = int(os.getenv("PROXY_MAX_REQUESTS", "10000"))
        limit_max_requests_jitter = int(os.getenv("PROXY_MAX_REQUESTS_JITTER", "1000"))

        logger.info("=" * 70)
        logger.info("  Safety-Proxy Server Starting")
        logger.info("=" * 70)
        logger.info(f"Host: {host}")
        logger.info(f"Port: {port}")
        logger.info(f"Reload: {reload}")
        logger.info(f"Workers: {workers} (CPUs: {cpu_count})")
        logger.info(f"Max requests per worker: {limit_max_requests} ±{limit_max_requests_jitter}")
        logger.info("=" * 70)

        # Start server with optimized settings
        uvicorn.run(
            app,
            host=host,
            port=port,
            reload=reload,
            workers=workers if not reload else 1,
            log_level=os.getenv("PROXY_LOG_LEVEL", "info").lower(),
            # Performance optimizations
            limit_max_requests=limit_max_requests if not reload else None,
            limit_max_requests_jitter=limit_max_requests_jitter if not reload else None,
            backlog=int(os.getenv("PROXY_BACKLOG", "2048")),
            timeout_keep_alive=int(os.getenv("PROXY_KEEP_ALIVE", "5")),
        )

    except KeyboardInterrupt:
        logger.info("\n👋 Safety-Proxy server stopped by user")
        sys.exit(0)
    except Exception as e:
        logger.error(f"❌ Failed to start Safety-Proxy server: {e}")
        logger.exception("Full traceback:")
        sys.exit(1)


if __name__ == "__main__":
    main()
