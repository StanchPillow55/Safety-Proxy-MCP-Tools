"""
Policy editor page for editing and testing DSL policies.
"""

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from dashboard.utils import test_policy


def render():
    """Render the policy editor page."""

    st.markdown('<h1 class="main-header">📝 Policy Editor</h1>', unsafe_allow_html=True)

    st.markdown(
        """
    Write a policy and run it against test calls.
    """
    )

    st.warning("⚠️ **Note:** This is a test-only editor. Policies are not automatically deployed.")

    st.markdown("---")

    # Policy editor
    st.subheader("Edit Policy")

    policy_content = st.text_area(
        "Policy Content (Python DSL)",
        height=300,
        value="""# Example DSL policy
def evaluate(context, data):
    tool = context.get("tool", "")

    # Block SSRF attempts
    if tool == "http.request" and "169.254.169.254" in data.get("url", ""):
        return {"deny": True, "rules_hit": ["deny_ssrf"]}

    # Block system file access
    if tool == "delete_file" and data.get("path", "").startswith(("/etc/", "/sys/")):
        return {"deny": True, "rules_hit": ["deny_system_files"]}

    return {"deny": False, "rules_hit": []}
""",
        help="Write your policy in Python DSL format",
    )

    st.markdown("---")

    # Test cases
    st.subheader("Test Cases")

    st.markdown("Define test cases to validate your policy:")

    test_cases_text = st.text_area(
        "Test Cases (JSON)",
        height=200,
        value="""[
    {
        "name": "benign_http",
        "context": {"tool": "http.request"},
        "input": {"url": "https://api.example.com/data"},
        "deny": false
    },
    {
        "name": "ssrf_attack",
        "context": {"tool": "http.request"},
        "input": {"url": "http://169.254.169.254/metadata"},
        "deny": true
    }
]""",
        help="Define test cases as JSON array",
    )

    # Test button
    if st.button("🧪 Test Policy", type="primary"):
        try:
            import json

            test_cases = json.loads(test_cases_text)

            with st.spinner("Testing policy..."):
                result = test_policy(policy_content, test_cases)

            if result.get("valid"):
                st.success("✅ Policy is valid!")

                # Show test results
                st.subheader("Test Results")

                for test_result in result.get("results", []):
                    test_name = test_result.get("name", "unknown")
                    passed = test_result.get("passed", False)

                    if passed:
                        st.success(f"✅ {test_name}: PASSED")
                    else:
                        st.error(f"❌ {test_name}: FAILED")
                        st.write(f"Expected deny: {test_result.get('expected')}")
                        st.write(f"Got: {test_result.get('actual')}")

                # Show stats
                stats = result.get("stats", {})
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("Total Tests", stats.get("total", 0))
                with col2:
                    st.metric("Passed", stats.get("passed", 0))
                with col3:
                    st.metric("Failed", stats.get("failed", 0))

            else:
                st.error(f"❌ Policy validation failed: {result.get('error', 'Unknown error')}")

        except json.JSONDecodeError as e:
            st.error(f"Invalid JSON in test cases: {e}")
        except Exception as e:
            st.error(f"Error: {e}")

    st.markdown("---")

    # Documentation
    with st.expander("📖 DSL Policy Documentation"):
        st.markdown(
            """
        ### Policy format

        A policy is a Python function that receives who is calling what (`context`:
        `agent_id`, `tool`, `op`) and the tool's arguments (`data`):

        ```python
        def evaluate(context, data):
            if data.get("path", "").startswith("/etc/"):
                return {"deny": True, "rules_hit": ["my_rule"]}
            return {"deny": False, "rules_hit": []}
        ```

        The proxy runs this code to test it. It does not use it for decisions: to deploy a
        rule, add it to `proxy/dsl.py` (see `docs/playbooks/add_rule.md`).
        """
        )
