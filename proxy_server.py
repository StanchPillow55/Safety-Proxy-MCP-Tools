#!/usr/bin/env python3
"""Safety-Proxy Server Entry Point."""

import os
import sys
import logging
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

# Configure logging
logging.basicConfig(
    level=os.getenv("PROXY_LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)

def main():
    """Start the Safety-Proxy server."""
    try:
        # Import FastAPI app
        from proxy.main import app
        import uvicorn
        
        # Get configuration from environment
        host = os.getenv("PROXY_HOST", "0.0.0.0")
        port = int(os.getenv("PROXY_PORT", "8000"))
        reload = os.getenv("PROXY_RELOAD", "false").lower() == "true"
        workers = int(os.getenv("PROXY_WORKERS", "1"))
        
        logger.info("="*70)
        logger.info("  Safety-Proxy Server Starting")
        logger.info("="*70)
        logger.info(f"Host: {host}")
        logger.info(f"Port: {port}")
        logger.info(f"Reload: {reload}")
        logger.info(f"Workers: {workers}")
        logger.info("="*70)
        
        # Start server
        uvicorn.run(
            app,
            host=host,
            port=port,
            reload=reload,
            workers=workers if not reload else 1,
            log_level=os.getenv("PROXY_LOG_LEVEL", "info").lower()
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
