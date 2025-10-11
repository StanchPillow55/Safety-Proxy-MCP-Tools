"""
Main dashboard page for Safety-Proxy.

Shows live decisions, filtering, charts, and incident search.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime
import sys
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from dashboard.utils import (
    get_decisions, get_rule_hit_counts, get_latency_distribution,
    search_by_trace_id, export_to_csv, export_to_json, format_timestamp,
    check_db_health
)


def render():
    """Render the main dashboard page."""
    
    st.markdown('<h1 class="main-header">📊 Safety-Proxy Dashboard</h1>', unsafe_allow_html=True)
    
    # Check if database is available
    db_health = check_db_health()
    
    if db_health["status"] != "healthy":
        st.error(f"⚠️ Database unavailable: {db_health.get('error', 'Unknown error')}")
        st.info("📝 Running in offline mode. Please check database connectivity.")
        st.stop()
    
    # Time range selector
    col1, col2, col3 = st.columns([2, 2, 2])
    
    with col1:
        hours = st.selectbox(
            "Time Range",
            options=[1, 6, 12, 24, 48, 168],
            format_func=lambda x: f"Last {x} hours" if x < 24 else f"Last {x//24} days",
            index=3  # Default to 24 hours
        )
    
    with col2:
        limit = st.number_input("Results Limit", min_value=10, max_value=1000, value=100, step=10)
    
    with col3:
        auto_refresh = st.checkbox("Auto-refresh (30s)", value=False)
    
    if auto_refresh:
        st.write("🔄 Auto-refreshing every 30 seconds...")
        import time
        time.sleep(30)
        st.rerun()
    
    st.markdown("---")
    
    # Filters section
    st.subheader("🔍 Filters")
    
    filter_col1, filter_col2, filter_col3, filter_col4 = st.columns(4)
    
    with filter_col1:
        tool_filter = st.text_input("Tool (exact match)", placeholder="e.g., http.request")
    
    with filter_col2:
        allow_filter_option = st.selectbox("Decision", ["All", "Allow", "Deny"])
        allow_filter = None if allow_filter_option == "All" else (allow_filter_option == "Allow")
    
    with filter_col3:
        rule_filter = st.text_input("Rule Hit", placeholder="e.g., deny_ssrf")
    
    with filter_col4:
        trace_search = st.text_input("Trace ID", placeholder="Search by trace ID")
    
    st.markdown("---")
    
    # If trace ID search is provided, show trace details
    if trace_search:
        st.subheader(f"🔍 Trace Search: `{trace_search}`")
        
        with st.spinner("Searching for trace..."):
            traces = search_by_trace_id(trace_search)
        
        if traces:
            st.success(f"Found {len(traces)} decision(s) for this trace")
            
            for trace in traces:
                with st.expander(f"Decision {trace['id']} - {trace['tool']}.{trace['op']}", expanded=True):
                    col1, col2, col3 = st.columns(3)
                    
                    with col1:
                        st.metric("Decision", "✅ ALLOW" if trace['allow'] else "❌ DENY")
                    with col2:
                        st.metric("Risk Score", f"{trace['risk_score']:.2f}" if trace['risk_score'] else "N/A")
                    with col3:
                        st.metric("Latency", f"{trace['latency_ms']:.1f}ms" if trace['latency_ms'] else "N/A")
                    
                    st.json({
                        "timestamp": trace['timestamp'],
                        "agent_id": trace['agent_id'],
                        "tool": trace['tool'],
                        "op": trace['op'],
                        "rules_hit": trace['rules_hit'],
                        "span_id": trace['span_id']
                    })
        else:
            st.warning("No decisions found for this trace ID")
        
        st.markdown("---")
    
    # Main decisions table
    st.subheader("📋 Recent Decisions")
    
    with st.spinner("Loading decisions..."):
        df = get_decisions(
            limit=limit,
            tool_filter=tool_filter or None,
            allow_filter=allow_filter,
            rule_filter=rule_filter or None,
            hours=hours
        )
    
    if df.empty:
        st.info("No decisions found matching the current filters.")
    else:
        # Summary metrics
        metric_col1, metric_col2, metric_col3, metric_col4 = st.columns(4)
        
        total = len(df)
        allows = df['allow'].sum() if 'allow' in df.columns else 0
        denies = total - allows
        avg_latency = df['latency_ms'].mean() if 'latency_ms' in df.columns else 0
        
        with metric_col1:
            st.metric("Total Decisions", total)
        with metric_col2:
            st.metric("Allows", f"{allows} ({allows/total*100:.1f}%)")
        with metric_col3:
            st.metric("Denies", f"{denies} ({denies/total*100:.1f}%)")
        with metric_col4:
            st.metric("Avg Latency", f"{avg_latency:.1f}ms")
        
        # Display table
        display_df = df.copy()
        
        # Format timestamp column
        if 'timestamp' in display_df.columns:
            display_df['timestamp'] = pd.to_datetime(display_df['timestamp'])
            display_df['time_ago'] = display_df['timestamp'].apply(format_timestamp)
        
        # Add colored indicators for allow/deny
        if 'allow' in display_df.columns:
            display_df['decision'] = display_df['allow'].apply(lambda x: "✅ ALLOW" if x else "❌ DENY")
        
        # Select and reorder columns for display
        display_columns = []
        for col in ['time_ago', 'decision', 'tool', 'op', 'agent_id', 'rules_hit', 'risk_score', 'latency_ms', 'trace_id']:
            if col in display_df.columns:
                display_columns.append(col)
        
        st.dataframe(
            display_df[display_columns],
            use_container_width=True,
            height=400
        )
        
        # Export buttons
        st.markdown("### 💾 Export Data")
        export_col1, export_col2 = st.columns(2)
        
        with export_col1:
            if st.button("Export to CSV"):
                filename = export_to_csv(df, f"decisions_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
                st.success(f"✅ Exported to {filename}")
                
                # Offer download
                with open(filename, 'rb') as f:
                    st.download_button(
                        label="Download CSV",
                        data=f,
                        file_name=filename,
                        mime="text/csv"
                    )
        
        with export_col2:
            if st.button("Export to JSON"):
                filename = export_to_json(df, f"decisions_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
                st.success(f"✅ Exported to {filename}")
                
                # Offer download
                with open(filename, 'rb') as f:
                    st.download_button(
                        label="Download JSON",
                        data=f,
                        file_name=filename,
                        mime="application/json"
                    )
    
    st.markdown("---")
    
    # Charts section
    st.subheader("📈 Analytics")
    
    chart_col1, chart_col2 = st.columns(2)
    
    with chart_col1:
        st.markdown("#### Rule Hit Counts")
        
        with st.spinner("Loading rule hits..."):
            rule_df = get_rule_hit_counts(hours=hours)
        
        if not rule_df.empty:
            fig = px.bar(
                rule_df.head(10),
                x='count',
                y='rule',
                orientation='h',
                color='denies',
                color_continuous_scale='RdYlGn_r',
                labels={'count': 'Hit Count', 'rule': 'Rule', 'denies': 'Denies'},
                title=f"Top 10 Rules (Last {hours}h)"
            )
            fig.update_layout(height=400, yaxis={'categoryorder': 'total ascending'})
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No rule data available")
    
    with chart_col2:
        st.markdown("#### Latency Distribution")
        
        with st.spinner("Loading latency data..."):
            latency_df = get_latency_distribution(hours=hours)
        
        if not latency_df.empty and len(latency_df) > 0:
            # Calculate percentiles
            p50 = latency_df['latency_ms'].quantile(0.50)
            p95 = latency_df['latency_ms'].quantile(0.95)
            p99 = latency_df['latency_ms'].quantile(0.99)
            
            fig = go.Figure()
            
            fig.add_trace(go.Histogram(
                x=latency_df['latency_ms'],
                nbinsx=50,
                name='Latency',
                marker_color='#1f77b4'
            ))
            
            # Add percentile lines
            fig.add_vline(x=p50, line_dash="dash", line_color="green", annotation_text=f"p50: {p50:.1f}ms")
            fig.add_vline(x=p95, line_dash="dash", line_color="orange", annotation_text=f"p95: {p95:.1f}ms")
            fig.add_vline(x=p99, line_dash="dash", line_color="red", annotation_text=f"p99: {p99:.1f}ms")
            
            fig.update_layout(
                title=f"Latency Distribution (Last {hours}h)",
                xaxis_title="Latency (ms)",
                yaxis_title="Count",
                height=400,
                showlegend=False
            )
            
            st.plotly_chart(fig, use_container_width=True)
            
            # Show SLO indicator
            if p95 <= 150:
                st.success(f"✅ p95 latency: {p95:.1f}ms (SLO: ≤150ms)")
            else:
                st.error(f"❌ p95 latency: {p95:.1f}ms (SLO: ≤150ms)")
        else:
            st.info("No latency data available")
    
    # Time series chart
    st.markdown("#### Decision Timeline")
    
    if not df.empty and 'timestamp' in df.columns:
        # Group by time buckets
        time_df = df.copy()
        time_df['timestamp'] = pd.to_datetime(time_df['timestamp'])
        time_df['time_bucket'] = time_df['timestamp'].dt.floor('5min')
        
        timeline_data = time_df.groupby(['time_bucket', 'allow']).size().reset_index(name='count')
        timeline_data['decision'] = timeline_data['allow'].apply(lambda x: 'Allow' if x else 'Deny')
        
        fig = px.line(
            timeline_data,
            x='time_bucket',
            y='count',
            color='decision',
            color_discrete_map={'Allow': 'green', 'Deny': 'red'},
            labels={'time_bucket': 'Time', 'count': 'Decisions', 'decision': 'Decision'},
            title=f"Decisions Over Time (Last {hours}h, 5-min buckets)"
        )
        
        fig.update_layout(height=300)
        st.plotly_chart(fig, use_container_width=True)
