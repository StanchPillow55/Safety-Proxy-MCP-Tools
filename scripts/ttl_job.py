#!/usr/bin/env python3
"""
TTL Job Script for Safety-Proxy.

Runs data retention cleanup based on TTL configuration.
Suitable for scheduling with cron or systemd timers.

Usage:
    # Run with default settings (from environment variables)
    python scripts/ttl_job.py

    # Run with custom TTL
    python scripts/ttl_job.py --ttl-days 30

    # Dry run to see what would be deleted
    python scripts/ttl_job.py --dry-run

    # Run with custom batch size
    python scripts/ttl_job.py --batch-size 500

Example cron entry (run daily at 2 AM):
    0 2 * * * cd /path/to/safety-proxy && python scripts/ttl_job.py >> /var/log/ttl_job.log 2>&1
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from proxy.db import init_db
from proxy.retention import get_retention_manager

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ]
)

logger = logging.getLogger(__name__)


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Safety-Proxy TTL cleanup job",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    
    parser.add_argument(
        "--ttl-days",
        type=int,
        default=None,
        help="Number of days to retain data (default: from RETENTION_TTL_DAYS env var or 90)"
    )
    
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Number of records to delete per batch (default: 1000)"
    )
    
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be deleted without actually deleting"
    )
    
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON"
    )
    
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress informational output (errors only)"
    )
    
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Show retention statistics before and after cleanup"
    )
    
    return parser.parse_args()


def main():
    """Main entry point for TTL job."""
    args = parse_args()
    
    # Set log level
    if args.quiet:
        logging.getLogger().setLevel(logging.ERROR)
    
    try:
        logger.info("=" * 70)
        logger.info("Safety-Proxy TTL Cleanup Job Starting")
        logger.info("=" * 70)
        logger.info(f"Timestamp: {datetime.utcnow().isoformat()}")
        logger.info(f"TTL Days: {args.ttl_days or os.getenv('RETENTION_TTL_DAYS', '90')}")
        logger.info(f"Batch Size: {args.batch_size}")
        logger.info(f"Dry Run: {args.dry_run}")
        logger.info("=" * 70)
        
        # Initialize database
        init_db()
        logger.info("Database initialized")
        
        # Create retention manager
        manager = get_retention_manager(
            ttl_days=args.ttl_days,
            batch_size=args.batch_size,
            dry_run=args.dry_run
        )
        
        # Get stats before cleanup (if requested)
        stats_before = None
        if args.stats:
            logger.info("Getting retention statistics before cleanup...")
            stats_before = manager.get_retention_stats()
            logger.info(f"Total records: {stats_before['total_records']}")
            logger.info(f"Oldest record: {stats_before['oldest_record']}")
            logger.info(f"Newest record: {stats_before['newest_record']}")
            logger.info(f"Records older than TTL: {stats_before['records_older_than_ttl']}")
        
        # Run TTL cleanup
        logger.info("Starting TTL cleanup...")
        result = manager.delete_old_records()
        
        # Get stats after cleanup (if requested)
        stats_after = None
        if args.stats:
            logger.info("Getting retention statistics after cleanup...")
            stats_after = manager.get_retention_stats()
        
        # Log results
        logger.info("=" * 70)
        logger.info("TTL Cleanup Complete")
        logger.info("=" * 70)
        
        if args.dry_run:
            logger.info(f"DRY RUN: Would delete {result.get('would_delete', 0)} records")
        else:
            logger.info(f"Deleted: {result['deleted_count']} records")
            logger.info(f"Execution time: {result['execution_time_ms']}ms")
            logger.info(f"Oldest remaining: {result['oldest_remaining']}")
        
        if args.stats and stats_after:
            logger.info(f"Total records after: {stats_after['total_records']}")
            logger.info(f"Oldest record after: {stats_after['oldest_record']}")
            logger.info(f"Records still older than TTL: {stats_after['records_older_than_ttl']}")
        
        # Output JSON if requested
        if args.json:
            output = {
                "timestamp": datetime.utcnow().isoformat(),
                "ttl_days": manager.ttl_days,
                "dry_run": args.dry_run,
                "result": result,
            }
            
            if args.stats:
                output["stats_before"] = stats_before
                output["stats_after"] = stats_after
            
            print(json.dumps(output, indent=2, default=str))
        
        logger.info("=" * 70)
        logger.info("TTL Job Completed Successfully")
        logger.info("=" * 70)
        
        # Exit with success
        return 0
        
    except KeyboardInterrupt:
        logger.info("\nTTL job interrupted by user")
        return 130
        
    except Exception as e:
        logger.error(f"TTL job failed: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
