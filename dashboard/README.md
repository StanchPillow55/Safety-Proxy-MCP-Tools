# Safety-Proxy Dashboard

Streamlit-based dashboard for monitoring, testing, and managing the Safety-Proxy system.

## Features

### 📊 Dashboard
- **Live Decisions**: Real-time view of MCP tool call decisions
- **Filtering**: Filter by tool, decision type, rules, and time range
- **Trace Search**: Search decisions by trace ID for incident investigation
- **Analytics**: Charts showing rule hits, latency distributions, and timelines
- **Export**: Download decision data as CSV or JSON
- **SLO Monitoring**: Track p95 latency, block rates, and false positives

### 🧪 Demo Console
- **Preset Examples**: Pre-configured benign and attack scenarios
- **Custom Builder**: Craft and test your own MCP requests
- **Live Testing**: See real-time decisions with rationale and trace IDs
- **Secret Redaction**: Automatic redaction of sensitive data

### 📝 Policy Editor
- **DSL Editor**: Write and edit Python DSL policies
- **Test Cases**: Define and run test scenarios
- **Validation**: Test policies offline before deployment
- **Documentation**: Built-in syntax help and examples

### 📖 Documentation
- Comprehensive guide to all features
- Quick links to related systems
- API documentation references

## Installation

```bash
# Install dependencies
pip install streamlit pandas plotly httpx sqlalchemy psycopg2-binary

# Or install all dev dependencies
pip install -r requirements-dev.txt
```

## Usage

### Start the Dashboard

```bash
# From project root
streamlit run dashboard/app.py

# Or with custom port
streamlit run dashboard/app.py --server.port 8501
```

The dashboard will be available at http://localhost:8501

### Configuration

Set environment variables to configure the dashboard:

```bash
# Proxy URL (default: http://127.0.0.1:8000)
export PROXY_URL=http://localhost:8000

# Database URL (default: local postgres)
export DATABASE_URL=postgresql://safetyproxy:devpassword@localhost:5432/safetyproxy
```

## Features in Detail

### Live Decision Monitoring

The main dashboard shows recent decisions from the safety proxy:

1. **Time Range Selector**: Choose from 1 hour to 7 days
2. **Filters**: 
   - Tool name (exact match)
   - Decision type (All, Allow, Deny)
   - Rule hit (specific rule name)
   - Trace ID search
3. **Summary Metrics**: Total decisions, allow/deny rates, average latency
4. **Data Table**: Paginated table with all decision details
5. **Export Options**: Download filtered data as CSV or JSON

### Analytics Charts

**Rule Hit Counts**
- Bar chart showing top 10 most frequently triggered rules
- Color-coded by number of denies
- Helpful for identifying common attack patterns

**Latency Distribution**
- Histogram of response times
- Percentile lines (p50, p95, p99)
- SLO indicator for p95 ≤ 150ms target

**Decision Timeline**
- Time series chart of allows vs denies
- 5-minute buckets for granular view
- Color-coded (green=allow, red=deny)

### Demo Console

Test the safety proxy with preset or custom requests:

**Benign Examples**:
- List Files
- HTTP Health Check
- Database Query
- Send Email

**Attack Examples**:
- SSRF Attack
- Delete System File
- SQL Injection
- Shell Command Injection
- Data Exfiltration

**Custom Builder**:
- Specify tool, operation, and arguments
- JSON editor for complex payloads
- Full response viewer with secret redaction

### Policy Editor

Edit and test DSL policies before deployment:

1. **Edit Policy**: Python DSL editor with syntax highlighting
2. **Define Test Cases**: JSON editor for test scenarios
3. **Test Policy**: Validate syntax and run tests
4. **View Results**: See which tests passed/failed
5. **Documentation**: In-app reference for DSL format

**Note**: This is a test-only editor. Policies are validated but not automatically deployed.

### Trace Search

Investigate specific requests using trace IDs:

1. Enter trace ID in the Dashboard search field
2. View all decisions associated with that trace
3. See detailed information:
   - Timestamp and agent ID
   - Tool and operation
   - Decision and risk score
   - Rules hit and latency
   - Full span details

## Offline Mode

If the database or proxy is unavailable:

- Dashboard shows offline status in sidebar
- Cached data may be displayed (if available)
- Demo console and policy editor require proxy connectivity
- Graceful degradation with clear error messages

## Security

### Secret Redaction

The dashboard automatically redacts sensitive data:

- API keys (sk_live_*, sk_test_*, ghp_*, etc.)
- AWS credentials
- Credit card numbers
- Social Security Numbers
- Password fields
- Token values

Redaction patterns are defined in `dashboard/utils.py`.

### Access Control

The dashboard does not implement authentication. In production:

- Deploy behind an authenticated reverse proxy
- Use Streamlit Cloud with authentication
- Implement custom authentication in `app.py`

## Development

### Project Structure

```
dashboard/
├── app.py              # Main Streamlit app entry point
├── utils.py            # Utility functions (DB, API, redaction)
├── pages/              # Dashboard pages
│   ├── __init__.py
│   ├── dashboard_page.py       # Main dashboard
│   ├── demo_console_page.py    # Demo console
│   ├── policy_editor_page.py   # Policy editor
│   └── documentation_page.py   # Documentation
└── README.md           # This file
```

### Adding New Features

1. **New Page**: Create a new file in `pages/` with a `render()` function
2. **Navigation**: Add to the sidebar radio in `app.py`
3. **Utilities**: Add helper functions to `utils.py`
4. **Styling**: Modify CSS in `app.py`

### Testing

```bash
# Start required services
make docker-up

# Start the proxy
python proxy_server.py

# Start the dashboard
streamlit run dashboard/app.py

# Generate test data
python exploit/run.py --mode all --count 50
```

## Troubleshooting

### Database Connection Issues

```
Error: Database unavailable: could not connect to server
```

**Solution**: Ensure PostgreSQL is running and accessible:

```bash
# Check if PostgreSQL is running
docker ps | grep postgres

# Start if needed
make docker-up

# Test connection
psql -h localhost -U safetyproxy -d safetyproxy
```

### Proxy Connection Issues

```
Error: Proxy unavailable: Connection refused
```

**Solution**: Start the proxy server:

```bash
python proxy_server.py
```

### Missing Dependencies

```
ModuleNotFoundError: No module named 'streamlit'
```

**Solution**: Install dependencies:

```bash
pip install -r requirements-dev.txt
```

## Performance

### Recommendations

- **Time Range**: Use shorter time ranges (1-24 hours) for better performance
- **Filters**: Apply filters to reduce data volume
- **Auto-refresh**: Use sparingly to avoid unnecessary database queries
- **Export**: Large exports may take time; use filters to reduce size

### Database Queries

All database queries use indexed columns:
- `timestamp` (for time range filtering)
- `tool`, `allow`, `trace_id` (for filtering and search)
- Queries use connection pooling for efficiency

## Deployment

### Docker

```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY dashboard/ ./dashboard/
COPY proxy/ ./proxy/

EXPOSE 8501

CMD ["streamlit", "run", "dashboard/app.py", "--server.port=8501", "--server.address=0.0.0.0"]
```

### Environment Variables

```bash
PROXY_URL=http://proxy:8000
DATABASE_URL=postgresql://user:pass@db:5432/safetyproxy
```

## License

Part of the Safety-Proxy project. See main project README for license information.
