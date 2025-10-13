# Safety-Proxy API Documentation

## Overview

Safety-Proxy implements the Model Context Protocol (MCP) v1 for secure tool invocation.

## API Version

**Current Version:** v1.0.0  
**Schema:** `schemas/mcp_v1.json`  
**Contract Tests:** `tests/test_contract.py`

## Contract Tests Pass

✅ **All 42 contract tests pass** - Both shim and proxy conform to MCP v1 schema.

```bash
pytest tests/test_contract.py -v
# Results: 42 passed in 0.58s
```

## Quick Reference

See `schemas/mcp_v1.json` for complete schema documentation.

---

**Schema Version:** 1.0.0
