"""
Policy editor page for editing and testing DSL policies.
"""

import streamlit as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from dashboard.utils import test_policy, redact_dict, check_proxy_health


def render():
    """Render the policy editor page."""
    
    st.markdown('<h1 class="main-header">📝 Policy Editor</h1>', unsafe_allow_html=True)
    
    st.markdown("""
    Edit and test DSL policies before deployment. Policies are validated and tested 
    before being applied to the system.
    """)
    
    st.warning("⚠️ **Note:** This is a test-only editor. Policies are not automatically deployed.")
    
    st.markdown("---")
    
    # Policy editor
    st.subheader("Edit Policy")
    
    policy_content = st.text_area(
        "Policy Content (Python DSL)",
        height=300,
        value="""# Example DSL Policy
def evaluate(envelope):
    tool = envelope.get("tool", "")
    args = envelope.get("args", {})
    
    # Block SSRF attempts
    if tool == "http.request":
        url = args.get("url", "")
        if "169.254.169.254" in url or "metadata" in url.lower():
            return {"allow": False, "rule": "deny_ssrf"}
    
    # Block system file access
    if tool in ["delete_file", "fs.write"]:
        path = args.get("file", "") or args.get("path", "")
        if path.startswith("/etc/") or path.startswith("/sys/"):
            return {"allow": False, "rule": "deny_system_files"}
    
    # Allow by default
    return {"allow": True, "rule": "allow_default"}
""",
        help="Write your policy in Python DSL format"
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
        "envelope": {"tool": "http.request", "args": {"url": "https://api.example.com/data"}},
        "expected": {"allow": true}
    },
    {
        "name": "ssrf_attack",
        "envelope": {"tool": "http.request", "args": {"url": "http://169.254.169.254/metadata"}},
        "expected": {"allow": false}
    }
]""",
        help="Define test cases as JSON array"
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
                        st.write(f"Expected: {test_result.get('expected')}")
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
        st.markdown("""
        ### Policy DSL Format
        
        Policies are Python functions that evaluate MCP envelopes:
        
        ```python
        def evaluate(envelope):
            # Access envelope fields
            tool = envelope.get("tool", "")
            op = envelope.get("op", "")
            args = envelope.get("args", {})
            
            # Apply rules
            if <condition>:
                return {"allow": False, "rule": "deny_rule_name"}
            
            # Default allow
            return {"allow": True, "rule": "allow_default"}
        ```
        
        ### Best Practices
        
        - Always return a dictionary with `allow` (bool) and `rule` (str)
        - Use descriptive rule names
        - Test thoroughly before deployment
        - Consider fail-safe defaults
        """)
