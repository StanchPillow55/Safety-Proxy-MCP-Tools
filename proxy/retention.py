"""
Data retention and GDPR compliance for safety-proxy.

Provides TTL-based deletion and trace-based deletion for GDPR compliance.
"""

import logging
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from sqlalchemy import delete, func
from sqlalchemy.orm import Session

from proxy.db import SessionLocal, get_session
from proxy.models import Decision

logger = logging.getLogger(__name__)


class RetentionManager:
    """Manages data retention policies and GDPR deletion.
    
    Features:
    - TTL-based deletion: Remove records older than configured TTL
    - GDPR trace deletion: Delete all records for a specific trace_id
    - Batch processing: Delete in chunks to avoid locking tables
    - Audit logging: Track all deletions for compliance
    """
    
    def __init__(
        self,
        ttl_days: Optional[int] = None,
        batch_size: int = 1000,
        dry_run: bool = False
    ):
        """Initialize retention manager.
        
        Args:
            ttl_days: Number of days to retain data (default from env var)
            batch_size: Number of records to delete per batch
            dry_run: If True, log what would be deleted without actually deleting
        """
        self.ttl_days = ttl_days or int(os.getenv("RETENTION_TTL_DAYS", "90"))
        self.batch_size = batch_size
        self.dry_run = dry_run
        
        logger.info(
            f"RetentionManager initialized: ttl_days={self.ttl_days}, "
            f"batch_size={self.batch_size}, dry_run={self.dry_run}"
        )
    
    def delete_old_records(
        self,
        session: Optional[Session] = None,
        cutoff_date: Optional[datetime] = None
    ) -> Dict[str, int]:
        """Delete records older than TTL cutoff date.
        
        Args:
            session: Database session (creates new one if not provided)
            cutoff_date: Delete records older than this (default: now - ttl_days)
            
        Returns:
            Dictionary with deletion statistics:
            - deleted_count: Number of records deleted
            - oldest_remaining: Timestamp of oldest remaining record
            - execution_time_ms: Time taken in milliseconds
        """
        start_time = datetime.utcnow()
        should_close = False
        
        if session is None:
            session = get_session()
            should_close = True
        
        try:
            # Calculate cutoff date
            if cutoff_date is None:
                cutoff_date = datetime.utcnow() - timedelta(days=self.ttl_days)
            
            logger.info(f"Starting TTL deletion for records older than {cutoff_date}")
            
            # Count records to be deleted
            total_count = session.query(Decision).filter(
                Decision.ts < cutoff_date
            ).count()
            
            if total_count == 0:
                logger.info("No records to delete")
                return {
                    "deleted_count": 0,
                    "oldest_remaining": None,
                    "execution_time_ms": 0,
                }
            
            logger.info(f"Found {total_count} records to delete")
            
            if self.dry_run:
                logger.info(f"DRY RUN: Would delete {total_count} records")
                # Get oldest record that would remain
                oldest_remaining = session.query(func.min(Decision.ts)).filter(
                    Decision.ts >= cutoff_date
                ).scalar()
                
                return {
                    "deleted_count": 0,
                    "would_delete": total_count,
                    "oldest_remaining": oldest_remaining,
                    "execution_time_ms": 0,
                }
            
            # Delete in batches to avoid long locks
            deleted_count = 0
            batch_num = 0
            
            while True:
                batch_num += 1
                
                # Get IDs of records to delete in this batch
                batch_ids = [
                    row[0] for row in session.query(Decision.id)
                    .filter(Decision.ts < cutoff_date)
                    .limit(self.batch_size)
                    .all()
                ]
                
                if not batch_ids:
                    break
                
                # Delete batch
                stmt = delete(Decision).where(Decision.id.in_(batch_ids))
                result = session.execute(stmt)
                session.commit()
                
                batch_deleted = result.rowcount
                deleted_count += batch_deleted
                
                logger.info(
                    f"Batch {batch_num}: Deleted {batch_deleted} records "
                    f"(total: {deleted_count}/{total_count})"
                )
                
                # Safety check
                if batch_deleted == 0:
                    break
            
            # Get oldest remaining record
            oldest_remaining = session.query(func.min(Decision.ts)).scalar()
            
            execution_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            logger.info(
                f"TTL deletion complete: {deleted_count} records deleted in "
                f"{execution_time:.2f}ms, oldest remaining: {oldest_remaining}"
            )
            
            return {
                "deleted_count": deleted_count,
                "oldest_remaining": oldest_remaining,
                "execution_time_ms": int(execution_time),
            }
            
        except Exception as e:
            logger.error(f"Error during TTL deletion: {e}", exc_info=True)
            if session and not should_close:
                session.rollback()
            raise
        finally:
            if should_close and session:
                session.close()
    
    def delete_by_trace_id(
        self,
        trace_id: str,
        session: Optional[Session] = None,
        delete_spans: bool = True
    ) -> Dict[str, int]:
        """Delete all records for a specific trace_id (GDPR right to deletion).
        
        This implements the GDPR "right to be forgotten" by deleting all data
        associated with a specific trace ID, including decision logs and
        (optionally) OTEL spans.
        
        Args:
            trace_id: Trace ID to delete
            session: Database session (creates new one if not provided)
            delete_spans: If True, also delete OTEL spans (not implemented here,
                         but could integrate with Tempo/Jaeger API)
            
        Returns:
            Dictionary with deletion statistics:
            - deleted_count: Number of decision records deleted
            - trace_id: The trace ID that was deleted
            - spans_deleted: Number of spans deleted (if delete_spans=True)
        """
        should_close = False
        
        if session is None:
            session = get_session()
            should_close = True
        
        try:
            logger.info(f"Starting GDPR deletion for trace_id: {trace_id}")
            
            # Count records to be deleted
            count = session.query(Decision).filter(
                Decision.trace_id == trace_id
            ).count()
            
            if count == 0:
                logger.warning(f"No records found for trace_id: {trace_id}")
                return {
                    "deleted_count": 0,
                    "trace_id": trace_id,
                    "spans_deleted": 0,
                }
            
            logger.info(f"Found {count} decision records for trace_id: {trace_id}")
            
            if self.dry_run:
                logger.info(f"DRY RUN: Would delete {count} records")
                return {
                    "deleted_count": 0,
                    "would_delete": count,
                    "trace_id": trace_id,
                    "spans_deleted": 0,
                }
            
            # Delete all decisions with this trace_id
            stmt = delete(Decision).where(Decision.trace_id == trace_id)
            result = session.execute(stmt)
            session.commit()
            
            deleted_count = result.rowcount
            
            logger.info(
                f"GDPR deletion complete: {deleted_count} decision records deleted "
                f"for trace_id: {trace_id}"
            )
            
            # Delete spans from OTEL backend (if configured)
            spans_deleted = 0
            if delete_spans:
                spans_deleted = self._delete_trace_spans(trace_id)
            
            return {
                "deleted_count": deleted_count,
                "trace_id": trace_id,
                "spans_deleted": spans_deleted,
            }
            
        except Exception as e:
            logger.error(
                f"Error during GDPR deletion for trace_id {trace_id}: {e}",
                exc_info=True
            )
            if session and not should_close:
                session.rollback()
            raise
        finally:
            if should_close and session:
                session.close()
    
    def delete_by_trace_ids(
        self,
        trace_ids: List[str],
        session: Optional[Session] = None,
        delete_spans: bool = True
    ) -> Dict[str, int]:
        """Delete records for multiple trace IDs (batch GDPR deletion).
        
        Args:
            trace_ids: List of trace IDs to delete
            session: Database session (creates new one if not provided)
            delete_spans: If True, also delete OTEL spans
            
        Returns:
            Dictionary with deletion statistics:
            - deleted_count: Total number of decision records deleted
            - trace_count: Number of trace IDs processed
            - spans_deleted: Number of spans deleted
        """
        should_close = False
        
        if session is None:
            session = get_session()
            should_close = True
        
        try:
            logger.info(f"Starting batch GDPR deletion for {len(trace_ids)} trace IDs")
            
            if self.dry_run:
                count = session.query(Decision).filter(
                    Decision.trace_id.in_(trace_ids)
                ).count()
                logger.info(f"DRY RUN: Would delete {count} records")
                return {
                    "deleted_count": 0,
                    "would_delete": count,
                    "trace_count": len(trace_ids),
                    "spans_deleted": 0,
                }
            
            # Delete all decisions with these trace_ids
            stmt = delete(Decision).where(Decision.trace_id.in_(trace_ids))
            result = session.execute(stmt)
            session.commit()
            
            deleted_count = result.rowcount
            
            logger.info(
                f"Batch GDPR deletion complete: {deleted_count} decision records "
                f"deleted for {len(trace_ids)} trace IDs"
            )
            
            # Delete spans from OTEL backend (if configured)
            spans_deleted = 0
            if delete_spans:
                for trace_id in trace_ids:
                    spans_deleted += self._delete_trace_spans(trace_id)
            
            return {
                "deleted_count": deleted_count,
                "trace_count": len(trace_ids),
                "spans_deleted": spans_deleted,
            }
            
        except Exception as e:
            logger.error(f"Error during batch GDPR deletion: {e}", exc_info=True)
            if session and not should_close:
                session.rollback()
            raise
        finally:
            if should_close and session:
                session.close()
    
    def _delete_trace_spans(self, trace_id: str) -> int:
        """Delete trace spans from OTEL backend (Tempo/Jaeger).
        
        This is a placeholder for integration with OTEL backends.
        Different backends have different APIs:
        - Tempo: No native deletion API (use retention policies)
        - Jaeger: Has deletion API but depends on backend storage
        
        Args:
            trace_id: Trace ID to delete spans for
            
        Returns:
            Number of spans deleted (0 if not implemented)
        """
        # TODO: Implement integration with OTEL backend
        # For Tempo: Currently no API for deletion, rely on retention policies
        # For Jaeger: Can use gRPC or HTTP API if available
        
        logger.warning(
            f"OTEL span deletion not implemented for trace_id: {trace_id}. "
            "Spans will be retained according to OTEL backend retention policies."
        )
        return 0
    
    def get_retention_stats(
        self,
        session: Optional[Session] = None
    ) -> Dict[str, any]:
        """Get retention statistics for monitoring.
        
        Args:
            session: Database session (creates new one if not provided)
            
        Returns:
            Dictionary with retention statistics:
            - total_records: Total number of decision records
            - oldest_record: Timestamp of oldest record
            - newest_record: Timestamp of newest record
            - records_older_than_ttl: Number of records past TTL
            - ttl_days: Configured TTL in days
            - ttl_cutoff_date: Date before which records should be deleted
        """
        should_close = False
        
        if session is None:
            session = get_session()
            should_close = True
        
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=self.ttl_days)
            
            total_records = session.query(func.count(Decision.id)).scalar() or 0
            oldest_record = session.query(func.min(Decision.ts)).scalar()
            newest_record = session.query(func.max(Decision.ts)).scalar()
            
            records_older_than_ttl = session.query(Decision).filter(
                Decision.ts < cutoff_date
            ).count()
            
            return {
                "total_records": total_records,
                "oldest_record": oldest_record,
                "newest_record": newest_record,
                "records_older_than_ttl": records_older_than_ttl,
                "ttl_days": self.ttl_days,
                "ttl_cutoff_date": cutoff_date,
            }
            
        finally:
            if should_close and session:
                session.close()


def get_retention_manager(
    ttl_days: Optional[int] = None,
    batch_size: int = 1000,
    dry_run: bool = False
) -> RetentionManager:
    """Factory function to create a RetentionManager instance.
    
    Args:
        ttl_days: Number of days to retain data
        batch_size: Number of records to delete per batch
        dry_run: If True, don't actually delete anything
        
    Returns:
        RetentionManager instance
    """
    return RetentionManager(ttl_days=ttl_days, batch_size=batch_size, dry_run=dry_run)
