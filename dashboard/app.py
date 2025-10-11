#!/usr/bin/env python3
"""
Safety-Proxy Dashboard

Streamlit-based dashboard for monitoring MCP tool call decisions,
testing policies, and viewing telemetry.

Usage:
    streamlit run dashboard/app.py

Partner A - Frontend dashboard
"""

import streamlit as st
from pathlib import Path
import sys

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

# Configure page
st.set_page_config(
    page_title="Safety-Proxy Dashboard",
    page_icon="🔒",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for better styling
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        font-weight: bold;
        color: #1f77b4;
        margin-bottom: 1rem;
    }
    .metric-card {
        background-color: #f0f2f6;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #1f77b4;
    }
    .success-box {
        background-color: #d4edda;
        border-color: #c3e6cb;
        color: #155724;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #28a745;
    }
    .danger-box {
        background-color: #f8d7da;
        border-color: #f5c6cb;
        color: #721c24;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #dc3545;
    }
    .warning-box {
        background-color: #fff3cd;
        border-color: #ffeeba;
        color: #856404;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #ffc107;
    }
</style>
""", unsafe_allow_html=True)

def main():
    """Main dashboard entry point."""
    
    # Sidebar navigation
    st.sidebar.title("🔒 Safety-Proxy")
    st.sidebar.markdown("---")
    
    page = st.sidebar.radio(
        "Navigation",
        ["📊 Dashboard", "🧪 Demo Console", "📝 Policy Editor", "📖 Documentation"],
        label_visibility="collapsed"
    )
    
    st.sidebar.markdown("---")
    st.sidebar.markdown("### System Status")
    
    # Show system health
    from dashboard.utils import check_proxy_health, check_db_health
    
    proxy_health = check_proxy_health()
    db_health = check_db_health()
    
    if proxy_health["status"] == "healthy":
        st.sidebar.success("✅ Proxy: Online")
    else:
        st.sidebar.error(f"❌ Proxy: {proxy_health.get('error', 'Offline')}")
    
    if db_health["status"] == "healthy":
        st.sidebar.success("✅ Database: Connected")
    else:
        st.sidebar.warning(f"⚠️ Database: {db_health.get('error', 'Disconnected')}")
    
    st.sidebar.markdown("---")
    st.sidebar.markdown("### Quick Stats")
    
    from dashboard.utils import get_quick_stats
    stats = get_quick_stats()
    
    if stats:
        st.sidebar.metric("Total Decisions", stats.get("total", 0))
        st.sidebar.metric("Allow Rate", f"{stats.get('allow_rate', 0):.1%}")
        st.sidebar.metric("Avg Latency", f"{stats.get('avg_latency_ms', 0):.1f}ms")
    
    # Route to appropriate page
    if page == "📊 Dashboard":
        from dashboard.pages import dashboard_page
        dashboard_page.render()
    elif page == "🧪 Demo Console":
        from dashboard.pages import demo_console_page
        demo_console_page.render()
    elif page == "📝 Policy Editor":
        from dashboard.pages import policy_editor_page
        policy_editor_page.render()
    elif page == "📖 Documentation":
        from dashboard.pages import documentation_page
        documentation_page.render()


if __name__ == "__main__":
    main()
