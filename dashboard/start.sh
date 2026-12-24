#!/bin/bash
# Quick start script for Safety-Proxy Dashboard

echo "🔒 Starting Safety-Proxy Dashboard..."
echo ""

# Check if streamlit is installed
if ! command -v streamlit &> /dev/null; then
    echo "❌ Streamlit not found. Installing dependencies..."
    pip install streamlit pandas plotly httpx sqlalchemy psycopg2-binary
fi

# Check if database is accessible
echo "🔍 Checking database connectivity..."
if command -v psql &> /dev/null; then
    if psql -h localhost -U safetyproxy -d safetyproxy -c "SELECT 1" &> /dev/null; then
        echo "✅ Database is accessible"
    else
        echo "⚠️  Database not accessible. Make sure PostgreSQL is running:"
        echo "   make docker-up"
    fi
fi

# Check if proxy is running
echo "🔍 Checking proxy connectivity..."
if curl -s http://localhost:8000/healthz &> /dev/null; then
    echo "✅ Proxy is running"
else
    echo "⚠️  Proxy not accessible. Make sure it's running:"
    echo "   python proxy_server.py"
fi

echo ""
echo "🚀 Starting dashboard at http://localhost:8501"
echo ""

# Start streamlit
cd "$(dirname "$0")/.." && streamlit run dashboard/app.py
