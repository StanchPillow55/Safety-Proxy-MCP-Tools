"""
Slack alerting for high-severity policy denies.

Sends webhook notifications when decisions trigger high-severity rules.
Non-blocking async design to avoid impacting request latency.
"""
import os
import logging
import json
from typing import List, Set, Optional
from concurrent.futures import ThreadPoolExecutor
import requests

logger = logging.getLogger(__name__)


# High-severity rules that trigger Slack alerts
HIGH_SEVERITY_RULES = {
    "DSL:critical_path_write",
    "DSL:system_file_access",
    "DSL:code_execution",
    "DSL:privilege_escalation",
    "OPA:deny_system_access",
    "OPA:deny_sensitive_data",
    "OPA:sql_injection_detected",
    "OPA:command_injection_detected",
}


class SlackAlerter:
    """Async Slack webhook alerter for high-severity denies."""
    
    def __init__(
        self,
        webhook_url: Optional[str] = None,
        high_severity_rules: Optional[Set[str]] = None,
        max_workers: int = 2
    ):
        """Initialize Slack alerter.
        
        Args:
            webhook_url: Slack webhook URL (defaults to SLACK_WEBHOOK_URL env var)
            high_severity_rules: Set of rule names that trigger alerts
            max_workers: Number of worker threads for async alerts
        """
        self.webhook_url = webhook_url or os.getenv("SLACK_WEBHOOK_URL")
        self.high_severity_rules = high_severity_rules or HIGH_SEVERITY_RULES
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self.enabled = bool(self.webhook_url)
        
        if not self.enabled:
            logger.warning("Slack alerting disabled: SLACK_WEBHOOK_URL not configured")
        else:
            logger.info(f"Slack alerting enabled with {len(self.high_severity_rules)} high-severity rules")
    
    def should_alert(self, rules_hit: List[str]) -> bool:
        """Check if decision should trigger an alert.
        
        Args:
            rules_hit: List of rule names that triggered
            
        Returns:
            True if any high-severity rules were hit
        """
        if not rules_hit:
            return False
        return bool(set(rules_hit) & self.high_severity_rules)
    
    def alert(
        self,
        agent_id: str,
        tool: str,
        op: str,
        rules_hit: List[str],
        risk_score: float,
        trace_id: str,
        span_id: str,
        context: Optional[dict] = None
    ):
        """Send alert asynchronously (non-blocking).
        
        Args:
            agent_id: Agent ID
            tool: Tool name
            op: Operation
            rules_hit: Rules that triggered
            risk_score: Combined risk score
            trace_id: OTEL trace ID
            span_id: OTEL span ID
            context: Additional context dict
        """
        if not self.enabled:
            return
        
        if not self.should_alert(rules_hit):
            logger.debug(f"Skipping alert: no high-severity rules in {rules_hit}")
            return
        
        # Find which high-severity rules were hit
        high_sev_hit = set(rules_hit) & self.high_severity_rules
        
        # Submit alert to thread pool (non-blocking)
        self.executor.submit(
            self._send_alert,
            agent_id=agent_id,
            tool=tool,
            op=op,
            rules_hit=rules_hit,
            high_sev_hit=list(high_sev_hit),
            risk_score=risk_score,
            trace_id=trace_id,
            span_id=span_id,
            context=context or {}
        )
        
        logger.info(
            f"Alert queued: agent={agent_id}, tool={tool}, "
            f"high_sev_rules={high_sev_hit}"
        )
    
    def _send_alert(
        self,
        agent_id: str,
        tool: str,
        op: str,
        rules_hit: List[str],
        high_sev_hit: List[str],
        risk_score: float,
        trace_id: str,
        span_id: str,
        context: dict
    ):
        """Synchronous alert send (called from thread pool).
        
        Args:
            agent_id: Agent ID
            tool: Tool name
            op: Operation
            rules_hit: All rules that triggered
            high_sev_hit: High-severity rules that triggered
            risk_score: Combined risk score
            trace_id: OTEL trace ID
            span_id: OTEL span ID
            context: Additional context
        """
        try:
            # Build Slack message
            severity_emoji = "🚨" if len(high_sev_hit) > 1 else "⚠️"
            
            message = {
                "text": f"{severity_emoji} *Safety Proxy: High-Severity Deny*",
                "blocks": [
                    {
                        "type": "header",
                        "text": {
                            "type": "plain_text",
                            "text": f"{severity_emoji} High-Severity Policy Deny"
                        }
                    },
                    {
                        "type": "section",
                        "fields": [
                            {
                                "type": "mrkdwn",
                                "text": f"*Agent:*\n`{agent_id}`"
                            },
                            {
                                "type": "mrkdwn",
                                "text": f"*Tool:*\n`{tool}`"
                            },
                            {
                                "type": "mrkdwn",
                                "text": f"*Operation:*\n`{op}`"
                            },
                            {
                                "type": "mrkdwn",
                                "text": f"*Risk Score:*\n`{risk_score:.2f}`"
                            }
                        ]
                    },
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"*High-Severity Rules:*\n```{', '.join(high_sev_hit)}```"
                        }
                    },
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"*All Rules Hit:*\n```{', '.join(rules_hit)}```"
                        }
                    },
                    {
                        "type": "context",
                        "elements": [
                            {
                                "type": "mrkdwn",
                                "text": f"Trace: `{trace_id}` | Span: `{span_id}`"
                            }
                        ]
                    }
                ]
            }
            
            # Add context if present
            if context:
                context_text = "\n".join([f"• {k}: `{v}`" for k, v in context.items()])
                message["blocks"].append({
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*Additional Context:*\n{context_text}"
                    }
                })
            
            # Send to Slack
            response = requests.post(
                self.webhook_url,
                json=message,
                headers={"Content-Type": "application/json"},
                timeout=5  # 5 second timeout
            )
            
            if response.status_code == 200:
                logger.info(
                    f"Slack alert sent successfully: agent={agent_id}, "
                    f"tool={tool}, rules={high_sev_hit}"
                )
            else:
                logger.error(
                    f"Slack alert failed: status={response.status_code}, "
                    f"response={response.text}"
                )
                
        except requests.Timeout:
            logger.error("Slack alert timed out after 5s")
        except Exception as e:
            logger.error(f"Failed to send Slack alert: {e}", exc_info=True)
    
    def shutdown(self):
        """Shutdown the thread pool gracefully."""
        self.executor.shutdown(wait=True)


# Global singleton instance
_slack_alerter: Optional[SlackAlerter] = None


def get_slack_alerter() -> SlackAlerter:
    """Get or create the global SlackAlerter instance.
    
    Returns:
        SlackAlerter singleton
    """
    global _slack_alerter
    if _slack_alerter is None:
        _slack_alerter = SlackAlerter()
    return _slack_alerter
