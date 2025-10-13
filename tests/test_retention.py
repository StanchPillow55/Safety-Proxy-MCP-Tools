"""
Test data retention and GDPR deletion functionality.

Tests:
- TTL-based deletion of old records
- GDPR trace-based deletion
- Batch processing
- Dry run mode
- Retention statistics
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from proxy.db import get_session, init_db
from proxy.models import Decision
from proxy.retention import RetentionManager, get_retention_manager


@pytest.fixture
def db_session():
    """Create a test database session."""
    init_db()
    session = get_session()
    
    # Clean up any existing data
    session.query(Decision).delete()
    session.commit()
    
    yield session
    
    # Cleanup after test
    session.query(Decision).delete()
    session.commit()
    session.close()


@pytest.fixture
def seed_decisions(db_session):
    """Seed database with test decisions at various ages."""
    now = datetime.utcnow()
    
    decisions = [
        # Recent records (within 30 days)
        Decision(
            ts=now - timedelta(days=1),
            agent_id="agent-1",
            tool="tool-1",
            op="op-1",
            allow=True,
            trace_id="trace-recent-1",
            span_id="span-1",
            policy_sha="sha-1",
        ),
        Decision(
            ts=now - timedelta(days=15),
            agent_id="agent-2",
            tool="tool-2",
            op="op-2",
            allow=False,
            trace_id="trace-recent-2",
            span_id="span-2",
            policy_sha="sha-2",
        ),
        # Medium age records (31-60 days)
        Decision(
            ts=now - timedelta(days=45),
            agent_id="agent-3",
            tool="tool-3",
            op="op-3",
            allow=True,
            trace_id="trace-medium-1",
            span_id="span-3",
            policy_sha="sha-3",
        ),
        Decision(
            ts=now - timedelta(days=50),
            agent_id="agent-4",
            tool="tool-4",
            op="op-4",
            allow=True,
            trace_id="trace-medium-2",
            span_id="span-4",
            policy_sha="sha-4",
        ),
        # Old records (91+ days) - should be deleted with default TTL
        Decision(
            ts=now - timedelta(days=91),
            agent_id="agent-5",
            tool="tool-5",
            op="op-5",
            allow=False,
            trace_id="trace-old-1",
            span_id="span-5",
            policy_sha="sha-5",
        ),
        Decision(
            ts=now - timedelta(days=100),
            agent_id="agent-6",
            tool="tool-6",
            op="op-6",
            allow=True,
            trace_id="trace-old-2",
            span_id="span-6",
            policy_sha="sha-6",
        ),
        Decision(
            ts=now - timedelta(days=120),
            agent_id="agent-7",
            tool="tool-7",
            op="op-7",
            allow=False,
            trace_id="trace-old-3",
            span_id="span-7",
            policy_sha="sha-7",
        ),
        # Multiple records with same trace_id for GDPR testing
        Decision(
            ts=now - timedelta(days=5),
            agent_id="agent-gdpr",
            tool="tool-gdpr-1",
            op="op-gdpr-1",
            allow=True,
            trace_id="trace-gdpr-test",
            span_id="span-gdpr-1",
            policy_sha="sha-gdpr",
        ),
        Decision(
            ts=now - timedelta(days=5),
            agent_id="agent-gdpr",
            tool="tool-gdpr-2",
            op="op-gdpr-2",
            allow=True,
            trace_id="trace-gdpr-test",
            span_id="span-gdpr-2",
            policy_sha="sha-gdpr",
        ),
        Decision(
            ts=now - timedelta(days=5),
            agent_id="agent-gdpr",
            tool="tool-gdpr-3",
            op="op-gdpr-3",
            allow=False,
            trace_id="trace-gdpr-test",
            span_id="span-gdpr-3",
            policy_sha="sha-gdpr",
        ),
    ]
    
    for decision in decisions:
        db_session.add(decision)
    
    db_session.commit()
    
    return len(decisions)


class TestTTLDeletion:
    """Test TTL-based deletion of old records."""
    
    def test_delete_old_records_default_ttl(self, db_session, seed_decisions):
        """Test deletion with default TTL (90 days)."""
        # Seed returns 10 records total, 3 are older than 90 days
        assert seed_decisions == 10
        
        manager = RetentionManager(ttl_days=90, dry_run=False)
        result = manager.delete_old_records(session=db_session)
        
        # Should delete 3 records older than 90 days
        assert result["deleted_count"] == 3
        assert result["oldest_remaining"] is not None
        
        # Verify remaining count
        remaining = db_session.query(Decision).count()
        assert remaining == 7
    
    def test_delete_old_records_custom_ttl(self, db_session, seed_decisions):
        """Test deletion with custom TTL (30 days)."""
        manager = RetentionManager(ttl_days=30, dry_run=False)
        result = manager.delete_old_records(session=db_session)
        
        # Should delete records older than 30 days
        # That's 5 records: 2 medium age (45, 50) + 3 old (91, 100, 120)
        assert result["deleted_count"] == 5
        
        # Verify remaining count (should be 5: 2 recent + 3 GDPR test records)
        remaining = db_session.query(Decision).count()
        assert remaining == 5
    
    def test_delete_old_records_dry_run(self, db_session, seed_decisions):
        """Test dry run mode - should not actually delete."""
        manager = RetentionManager(ttl_days=90, dry_run=True)
        result = manager.delete_old_records(session=db_session)
        
        # Should report what would be deleted
        assert result["deleted_count"] == 0
        assert result["would_delete"] == 3
        
        # Verify nothing was actually deleted
        remaining = db_session.query(Decision).count()
        assert remaining == 10
    
    def test_delete_old_records_no_old_records(self, db_session):
        """Test deletion when no records are older than TTL."""
        # Add only recent records
        now = datetime.utcnow()
        decision = Decision(
            ts=now - timedelta(days=1),
            agent_id="agent-new",
            tool="tool-new",
            op="op-new",
            allow=True,
            trace_id="trace-new",
            span_id="span-new",
            policy_sha="sha-new",
        )
        db_session.add(decision)
        db_session.commit()
        
        manager = RetentionManager(ttl_days=90, dry_run=False)
        result = manager.delete_old_records(session=db_session)
        
        # Should delete nothing
        assert result["deleted_count"] == 0
        
        remaining = db_session.query(Decision).count()
        assert remaining == 1
    
    def test_delete_old_records_batch_processing(self, db_session):
        """Test batch processing with small batch size."""
        # Add many old records
        now = datetime.utcnow()
        for i in range(10):
            decision = Decision(
                ts=now - timedelta(days=100),
                agent_id=f"agent-{i}",
                tool=f"tool-{i}",
                op=f"op-{i}",
                allow=True,
                trace_id=f"trace-{i}",
                span_id=f"span-{i}",
                policy_sha=f"sha-{i}",
            )
            db_session.add(decision)
        db_session.commit()
        
        # Use small batch size to force multiple batches
        manager = RetentionManager(ttl_days=90, batch_size=3, dry_run=False)
        result = manager.delete_old_records(session=db_session)
        
        # Should delete all 10 records in multiple batches
        assert result["deleted_count"] == 10
        
        remaining = db_session.query(Decision).count()
        assert remaining == 0
    
    def test_delete_old_records_custom_cutoff(self, db_session, seed_decisions):
        """Test deletion with custom cutoff date."""
        now = datetime.utcnow()
        cutoff_date = now - timedelta(days=60)
        
        manager = RetentionManager(ttl_days=90, dry_run=False)
        result = manager.delete_old_records(
            session=db_session,
            cutoff_date=cutoff_date
        )
        
        # Should delete records older than 60 days
        # That's 3 records: the 3 old ones (91, 100, 120 days)
        # The 2 medium age (45, 50) are younger than 60 days
        assert result["deleted_count"] == 3
        
        remaining = db_session.query(Decision).count()
        assert remaining == 7


class TestGDPRDeletion:
    """Test GDPR trace-based deletion."""
    
    def test_delete_by_trace_id(self, db_session, seed_decisions):
        """Test deletion of all records for a specific trace_id."""
        manager = RetentionManager(dry_run=False)
        result = manager.delete_by_trace_id(
            "trace-gdpr-test",
            session=db_session,
            delete_spans=False  # Don't try to delete spans in test
        )
        
        # Should delete 3 records with trace-gdpr-test
        assert result["deleted_count"] == 3
        assert result["trace_id"] == "trace-gdpr-test"
        
        # Verify records were deleted
        remaining = db_session.query(Decision).filter(
            Decision.trace_id == "trace-gdpr-test"
        ).count()
        assert remaining == 0
        
        # Verify other records still exist
        total_remaining = db_session.query(Decision).count()
        assert total_remaining == 7
    
    def test_delete_by_trace_id_not_found(self, db_session, seed_decisions):
        """Test deletion of non-existent trace_id."""
        manager = RetentionManager(dry_run=False)
        result = manager.delete_by_trace_id(
            "trace-nonexistent",
            session=db_session
        )
        
        # Should report 0 deleted
        assert result["deleted_count"] == 0
        assert result["trace_id"] == "trace-nonexistent"
        
        # Verify nothing was deleted
        total_remaining = db_session.query(Decision).count()
        assert total_remaining == 10
    
    def test_delete_by_trace_id_dry_run(self, db_session, seed_decisions):
        """Test GDPR deletion in dry run mode."""
        manager = RetentionManager(dry_run=True)
        result = manager.delete_by_trace_id(
            "trace-gdpr-test",
            session=db_session
        )
        
        # Should report what would be deleted
        assert result["deleted_count"] == 0
        assert result["would_delete"] == 3
        
        # Verify nothing was actually deleted
        remaining = db_session.query(Decision).filter(
            Decision.trace_id == "trace-gdpr-test"
        ).count()
        assert remaining == 3
    
    def test_delete_by_trace_ids_batch(self, db_session, seed_decisions):
        """Test batch deletion of multiple trace IDs."""
        trace_ids = ["trace-old-1", "trace-old-2", "trace-old-3"]
        
        manager = RetentionManager(dry_run=False)
        result = manager.delete_by_trace_ids(
            trace_ids,
            session=db_session,
            delete_spans=False
        )
        
        # Should delete 3 records (one for each trace_id)
        assert result["deleted_count"] == 3
        assert result["trace_count"] == 3
        
        # Verify records were deleted
        for trace_id in trace_ids:
            remaining = db_session.query(Decision).filter(
                Decision.trace_id == trace_id
            ).count()
            assert remaining == 0
        
        # Verify other records still exist
        total_remaining = db_session.query(Decision).count()
        assert total_remaining == 7
    
    def test_delete_by_trace_ids_empty_list(self, db_session, seed_decisions):
        """Test batch deletion with empty list."""
        manager = RetentionManager(dry_run=False)
        result = manager.delete_by_trace_ids(
            [],
            session=db_session
        )
        
        # Should delete nothing
        assert result["deleted_count"] == 0
        assert result["trace_count"] == 0


class TestRetentionStats:
    """Test retention statistics."""
    
    def test_get_retention_stats(self, db_session, seed_decisions):
        """Test getting retention statistics."""
        manager = RetentionManager(ttl_days=90)
        stats = manager.get_retention_stats(session=db_session)
        
        # Verify stats
        assert stats["total_records"] == 10
        assert stats["oldest_record"] is not None
        assert stats["newest_record"] is not None
        assert stats["records_older_than_ttl"] == 3  # 3 records older than 90 days
        assert stats["ttl_days"] == 90
        assert stats["ttl_cutoff_date"] is not None
    
    def test_get_retention_stats_empty_db(self, db_session):
        """Test stats with empty database."""
        manager = RetentionManager(ttl_days=90)
        stats = manager.get_retention_stats(session=db_session)
        
        assert stats["total_records"] == 0
        assert stats["oldest_record"] is None
        assert stats["newest_record"] is None
        assert stats["records_older_than_ttl"] == 0
    
    def test_get_retention_stats_custom_ttl(self, db_session, seed_decisions):
        """Test stats with custom TTL."""
        manager = RetentionManager(ttl_days=30)
        stats = manager.get_retention_stats(session=db_session)
        
        # With TTL of 30 days, should have 5 records older than TTL
        # (2 medium age + 3 old)
        assert stats["records_older_than_ttl"] == 5
        assert stats["ttl_days"] == 30


class TestRetentionManager:
    """Test RetentionManager initialization and configuration."""
    
    def test_manager_default_config(self):
        """Test manager with default configuration."""
        manager = RetentionManager()
        
        # Should use default TTL from env or 90
        assert manager.ttl_days >= 90
        assert manager.batch_size == 1000
        assert manager.dry_run is False
    
    def test_manager_custom_config(self):
        """Test manager with custom configuration."""
        manager = RetentionManager(
            ttl_days=30,
            batch_size=500,
            dry_run=True
        )
        
        assert manager.ttl_days == 30
        assert manager.batch_size == 500
        assert manager.dry_run is True
    
    def test_manager_factory_function(self):
        """Test factory function."""
        manager = get_retention_manager(
            ttl_days=60,
            batch_size=250,
            dry_run=False
        )
        
        assert isinstance(manager, RetentionManager)
        assert manager.ttl_days == 60
        assert manager.batch_size == 250
        assert manager.dry_run is False


class TestIntegration:
    """Integration tests for complete retention workflows."""
    
    def test_ttl_cleanup_workflow(self, db_session, seed_decisions):
        """Test complete TTL cleanup workflow."""
        # Get initial stats
        manager = RetentionManager(ttl_days=90, dry_run=False)
        stats_before = manager.get_retention_stats(session=db_session)
        
        assert stats_before["total_records"] == 10
        assert stats_before["records_older_than_ttl"] == 3
        
        # Run cleanup
        result = manager.delete_old_records(session=db_session)
        assert result["deleted_count"] == 3
        
        # Get stats after cleanup
        stats_after = manager.get_retention_stats(session=db_session)
        
        assert stats_after["total_records"] == 7
        assert stats_after["records_older_than_ttl"] == 0
    
    def test_gdpr_deletion_workflow(self, db_session, seed_decisions):
        """Test complete GDPR deletion workflow."""
        # Verify trace exists
        manager = RetentionManager(dry_run=False)
        trace_records = db_session.query(Decision).filter(
            Decision.trace_id == "trace-gdpr-test"
        ).count()
        assert trace_records == 3
        
        # Delete trace
        result = manager.delete_by_trace_id(
            "trace-gdpr-test",
            session=db_session,
            delete_spans=False
        )
        assert result["deleted_count"] == 3
        
        # Verify trace is gone
        trace_records_after = db_session.query(Decision).filter(
            Decision.trace_id == "trace-gdpr-test"
        ).count()
        assert trace_records_after == 0
        
        # Verify other records still exist
        total = db_session.query(Decision).count()
        assert total == 7
    
    def test_combined_ttl_and_gdpr(self, db_session, seed_decisions):
        """Test TTL cleanup followed by GDPR deletion."""
        manager = RetentionManager(ttl_days=90, dry_run=False)
        
        # First, run TTL cleanup
        ttl_result = manager.delete_old_records(session=db_session)
        assert ttl_result["deleted_count"] == 3
        
        # Then, run GDPR deletion
        gdpr_result = manager.delete_by_trace_id(
            "trace-gdpr-test",
            session=db_session
        )
        assert gdpr_result["deleted_count"] == 3
        
        # Should have 4 records left (2 recent + 2 medium age)
        total = db_session.query(Decision).count()
        assert total == 4


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
