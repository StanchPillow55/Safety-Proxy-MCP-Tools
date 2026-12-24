"""Decision Combiner - Combines OPA, DSL, and Model scores into final decision.

Implements fail-safe logic with precedence: OPA > DSL > Model
"""

import logging
import os
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Risk threshold from environment, default 0.7
RISK_THRESHOLD = float(os.getenv("RISK_THRESHOLD", "0.7"))

# Allowlist tools that bypass deny on error (fail-open for these)
ALLOWLIST_TOOLS = (
    set(os.getenv("ALLOWLIST_TOOLS", "").split(",")) if os.getenv("ALLOWLIST_TOOLS") else set()
)

# Opt-out for development: let a passing model score alone allow a request that neither
# OPA nor the DSL evaluated. Off by default, so such a request is denied.
ALLOW_WITHOUT_POLICY = os.getenv("ALLOW_WITHOUT_POLICY", "false").lower() == "true"

# Enable early exit optimization (skip models if policies already deny)
ENABLE_EARLY_EXIT = os.getenv("ENABLE_EARLY_EXIT", "true").lower() == "true"


# Model results that mean "nothing judged this", and the reason to report for them
UNJUDGED_RATIONALES = {
    "no_model_loaded": "MODEL:no_safety_model_loaded_deny_by_default",
    "unscored_input": "MODEL:input_not_scored_deny_by_default",
}


class DecisionSource(str, Enum):
    """Source of a deny decision."""

    OPA = "OPA"
    DSL = "DSL"
    MODEL = "MODEL"
    ERROR_DENY = "ERROR_DENY"
    ALLOW = "ALLOW"


class CombinerResult:
    """Result from decision combiner."""

    def __init__(
        self,
        allow: bool,
        rationale: List[str],
        rules_hit: List[str],
        risk: float,
        sources: List[DecisionSource],
        opa_result: Optional[bool] = None,
        dsl_result: Optional[Dict[str, Any]] = None,
        model_result: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
    ):
        self.allow = allow
        self.rationale = rationale
        self.rules_hit = rules_hit
        self.risk = risk
        self.sources = sources
        self.opa_result = opa_result
        self.dsl_result = dsl_result
        self.model_result = model_result
        self.error = error

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "allow": self.allow,
            "rationale": self.rationale,
            "rules_hit": self.rules_hit,
            "risk": self.risk,
            "sources": [s.value for s in self.sources],
            "opa_result": self.opa_result,
            "dsl_result": self.dsl_result,
            "model_result": self.model_result,
            "error": self.error,
        }


class DecisionCombiner:
    """
    Combines decisions from multiple safety systems.

    Decision Logic:
    1. If OPA denies -> DENY (highest precedence)
    2. If DSL denies -> DENY
    3. If Model risk >= threshold -> DENY
    4. If neither OPA nor DSL evaluated the request -> DENY
    5. Otherwise -> ALLOW

    Fail-Safe:
    - With no policy verdict, DENY unless the tool is in allowlist_tools, or
      allow_without_policy is set and the model passed the request
    - Errors are logged but don't block the decision flow
    """

    def __init__(
        self,
        risk_threshold: float = RISK_THRESHOLD,
        allowlist_tools: Optional[set] = None,
        enable_early_exit: bool = ENABLE_EARLY_EXIT,
        allow_without_policy: bool = ALLOW_WITHOUT_POLICY,
    ):
        """
        Initialize decision combiner.

        Args:
            risk_threshold: Risk threshold for model-based deny (0-1)
            allowlist_tools: Set of tool names that fail-open on error
            enable_early_exit: Skip expensive model calls if policies already deny
            allow_without_policy: Let the model alone allow a request no policy evaluated
        """
        self.risk_threshold = risk_threshold
        self.allowlist_tools = set(allowlist_tools or ALLOWLIST_TOOLS)
        self.enable_early_exit = enable_early_exit
        self.allow_without_policy = allow_without_policy

        logger.info(
            f"DecisionCombiner initialized: risk_threshold={risk_threshold}, "
            f"allowlist={self.allowlist_tools}, early_exit={enable_early_exit}"
        )

    def combine(
        self,
        tool: str,
        opa_result: Optional[bool] = None,
        opa_error: Optional[str] = None,
        dsl_result: Optional[Dict[str, Any]] = None,
        dsl_error: Optional[str] = None,
        model_result: Optional[Dict[str, Any]] = None,
        model_error: Optional[str] = None,
    ) -> CombinerResult:
        """
        Combine results from OPA, DSL, and Model into final decision.

        Args:
            tool: Tool name for allowlist checking
            opa_result: OPA allow/deny (True=allow, False=deny, None=error)
            opa_error: Error message from OPA
            dsl_result: DSL evaluation result dict
            dsl_error: Error message from DSL
            model_result: Model scoring result dict
            model_error: Error message from Model

        Returns:
            CombinerResult with final decision
        """
        rationale = []
        rules_hit = []
        sources = []
        risk = 0.0
        error_messages = []

        # Track if we have any valid results
        has_valid_result = False
        # Track if OPA or DSL gave a verdict; a model score alone is not one
        policy_evaluated = False

        # 1. Evaluate OPA (highest precedence)
        opa_deny = False
        if opa_error:
            logger.warning(f"OPA error: {opa_error}")
            error_messages.append(f"OPA:{opa_error}")
        elif opa_result is not None:
            has_valid_result = policy_evaluated = True
            if not opa_result:  # OPA returned False (deny)
                opa_deny = True
                rationale.append("OPA:deny")
                sources.append(DecisionSource.OPA)
                logger.info("OPA denied request")

        # 2. Evaluate DSL
        dsl_deny = False
        if dsl_error:
            logger.warning(f"DSL error: {dsl_error}")
            error_messages.append(f"DSL:{dsl_error}")
        elif dsl_result:
            has_valid_result = policy_evaluated = True
            if dsl_result.get("deny", False):
                dsl_deny = True
                rationale.append("DSL:deny")
                sources.append(DecisionSource.DSL)

                # Add DSL rules hit
                dsl_rules = dsl_result.get("rules_hit", [])
                rules_hit.extend(dsl_rules)

                logger.info(f"DSL denied request: rules={dsl_rules}")

        # Early exit optimization: If OPA or DSL already denied with high confidence
        # and model evaluation was skipped (model_result is None), return immediately.
        # If model_result is already provided, include its evaluation in the result.
        if self.enable_early_exit and model_result is None and (opa_deny or dsl_deny):
            logger.info("Early exit: Policy already denied, skipping model evaluation")

            # Return immediately without model scoring
            return CombinerResult(
                allow=False,
                rationale=rationale,
                rules_hit=rules_hit,
                risk=0.0,  # No model risk computed
                sources=sources,
                opa_result=opa_result,
                dsl_result=dsl_result,
                model_result=None,
                error="; ".join(error_messages) if error_messages else None,
            )

        # 3. Evaluate Model
        model_deny = False
        if model_error:
            logger.warning(f"Model error: {model_error}")
            error_messages.append(f"MODEL:{model_error}")
        if model_result:
            has_valid_result = True
            risk = model_result.get("risk", 0.0)

            if risk >= self.risk_threshold:
                model_deny = True
                unjudged = UNJUDGED_RATIONALES.get(model_result.get("rationale"))
                rationale.append(
                    unjudged or f"MODEL:high_risk(risk={risk:.2f}>={self.risk_threshold})"
                )
                sources.append(DecisionSource.MODEL)
                logger.info(
                    f"Model denied request: risk={risk:.2f} >= threshold={self.risk_threshold}"
                )
            else:
                logger.info(f"Model passed: risk={risk:.2f} < threshold={self.risk_threshold}")

        # 4. Fail-safe logic
        if not has_valid_result:
            # All systems failed - apply fail-safe
            is_allowlisted = tool in self.allowlist_tools

            if is_allowlisted:
                # Fail-open for allowlisted tools
                allow = True
                rationale = [f"ERROR:all_systems_failed_but_allowlisted(tool={tool})"]
                sources = [DecisionSource.ALLOW]
                logger.warning(f"All systems failed but tool {tool} is allowlisted, allowing")
            else:
                # Fail-closed for non-allowlisted tools
                allow = False
                rationale = ["ERROR:all_systems_failed_deny_by_default"]
                sources = [DecisionSource.ERROR_DENY]
                logger.error("All systems failed, denying by default (fail-safe)")

            return CombinerResult(
                allow=allow,
                rationale=rationale,
                rules_hit=rules_hit,
                risk=risk,
                sources=sources,
                opa_result=opa_result,
                dsl_result=dsl_result,
                model_result=model_result,
                error="; ".join(error_messages) if error_messages else None,
            )

        # 5. Combine decisions with precedence: OPA > DSL > Model
        if opa_deny or dsl_deny or model_deny:
            allow = False
        elif (
            not policy_evaluated
            and not self.allow_without_policy
            and tool not in self.allowlist_tools
        ):
            allow = False
            rationale.append("ERROR:no_policy_evaluated_deny_by_default")
            sources.append(DecisionSource.ERROR_DENY)
            logger.error(
                "Neither OPA nor DSL evaluated the request, denying "
                "(set ALLOW_WITHOUT_POLICY=true to let the model score decide)"
            )
        else:
            allow = True
            rationale.append("ALLOW:all_checks_passed")
            sources.append(DecisionSource.ALLOW)

        # Construct final result
        result = CombinerResult(
            allow=allow,
            rationale=rationale,
            rules_hit=rules_hit,
            risk=risk,
            sources=sources,
            opa_result=opa_result,
            dsl_result=dsl_result,
            model_result=model_result,
            error="; ".join(error_messages) if error_messages else None,
        )

        logger.info(f"Decision: allow={allow}, rationale={rationale}, risk={risk:.2f}")

        return result

    def update_threshold(self, new_threshold: float) -> None:
        """Update risk threshold dynamically."""
        if not 0.0 <= new_threshold <= 1.0:
            raise ValueError(f"Threshold must be between 0 and 1, got {new_threshold}")

        logger.info(f"Updating risk threshold: {self.risk_threshold} -> {new_threshold}")
        self.risk_threshold = new_threshold

    def add_allowlist_tool(self, tool: str) -> None:
        """Add a tool to the allowlist."""
        self.allowlist_tools.add(tool)
        logger.info(f"Added tool to allowlist: {tool}")

    def remove_allowlist_tool(self, tool: str) -> None:
        """Remove a tool from the allowlist."""
        self.allowlist_tools.discard(tool)
        logger.info(f"Removed tool from allowlist: {tool}")
