"""Documentation page for Safety-Proxy dashboard."""

import streamlit as st


def render():
    """Render the documentation page."""

    st.markdown('<h1 class="main-header">📖 Documentation</h1>', unsafe_allow_html=True)

    st.markdown(
        """
    ## Safety-Proxy Dashboard

    Welcome to the Safety-Proxy Dashboard! This interface provides real-time monitoring,
    testing, and policy management for your MCP tool call security proxy.
    """
    )

    st.markdown("---")

    # Dashboard tab
    with st.expander("📊 Dashboard", expanded=True):
        st.markdown(
            """
        ### Features

        - **Live Decisions**: View recent MCP tool call decisions with filtering
        - **Time Range**: Select from 1 hour to 7 days of history
        - **Filters**: Filter by tool, decision (allow/deny), or specific rules
        - **Trace Search**: Look up decisions by trace ID for incident investigation
        - **Export**: Download decision data as CSV or JSON
        - **Analytics**: View rule hit counts, latency distributions, and timelines

        ### Metrics

        - **Total Decisions**: Count of all decisions in the selected time range
        - **Allow Rate**: Percentage of requests allowed
        - **Deny Rate**: Percentage of requests blocked
        - **Average Latency**: Mean response time

        ### Charts

        - **Rule Hit Counts**: Top 10 rules by frequency
        - **Latency Distribution**: Histogram with p50/p95/p99 percentiles
        - **Decision Timeline**: Time series of allows vs denies

        ### Latency target

        The latency chart shows whether p95 latency is within 150ms. The share of attacks
        blocked cannot be read from live traffic; `python exploit/run.py` measures it.
        """
        )

    # Demo Console tab
    with st.expander("🧪 Demo Console"):
        st.markdown(
            """
        ### Features

        - **Preset Examples**: Pre-configured benign and attack scenarios
        - **Custom Requests**: Build and test your own MCP tool calls
        - **Live Testing**: See real-time decisions from the safety proxy
        - **Trace IDs**: Get trace IDs for detailed investigation

        ### Usage

        1. Select a preset example or use the custom builder
        2. Click "Run" to send the request
        3. View the decision (allow/deny) and rationale
        4. Use the trace ID to investigate in the Dashboard

        ### Safety

        - Sensitive data is automatically redacted in responses
        - All requests are logged to the database
        """
        )

    # Policy Editor tab
    with st.expander("📝 Policy Editor"):
        st.markdown(
            """
        ### Features

        - **DSL Editor**: Write and edit Python DSL policies
        - **Test Cases**: Define test scenarios for validation
        - **Validation**: Test policies before deployment
        - **Syntax Help**: Built-in documentation and examples

        ### Policy format

        ```python
        def evaluate(context, data):
            if data.get("path", "").startswith("/etc/"):
                return {"deny": True, "rules_hit": ["my_rule"]}
            return {"deny": False, "rules_hit": []}
        ```

        ### Test cases

        ```json
        [
            {
                "name": "test_name",
                "context": {"tool": "read_file"},
                "input": {"path": "/etc/passwd"},
                "deny": true
            }
        ]
        ```
        """
        )

    st.markdown("---")

    # Quick Links
    st.subheader("🔗 Quick Links")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.markdown(
            """
        **System**
        - [GitHub Repository](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools)
        - [API Documentation](http://localhost:8000/docs)
        - [Grafana Dashboards](http://localhost:3000)
        """
        )

    with col2:
        st.markdown(
            """
        **Resources**
        - [OWASP Top 10](https://owasp.org/Top10/)
        - [MCP Protocol](https://modelcontextprotocol.io)
        - [Policy Examples](https://github.com/StanchPillow55/Safety-Proxy-MCP-Tools/tree/main/policies)
        """
        )

    with col3:
        st.markdown(
            """
        **Support**
        - Report issues on GitHub
        - Check deployment logs
        - Review test suites
        """
        )
