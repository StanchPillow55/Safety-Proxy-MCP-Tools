# proxy_server.py
import httpx
from fastapi import FastAPI, Body, HTTPException

app = FastAPI()
TOOL_SERVER_URL = "http://127.0.0.1:8001/run_tool" # The real tool server's address

# THIS IS YOUR CORE SECURITY LOGIC FOR THE MVP
DANGEROUS_TOOLS = ["execute_shell_command", "delete_file"]

@app.post("/request_tool_run")
async def request_tool_run(payload: dict = Body(...)):
    tool_name = payload.get("tool_name")
    print(f"🛡️ [Proxy] Intercepted request for tool: {tool_name}")

    # The Bouncer's Check
    if tool_name in DANGEROUS_TOOLS:
        print(f"🚨 [Proxy] BLOCKED dangerous tool call: {tool_name}")
        raise HTTPException(status_code=403, detail=f"Access denied: '{tool_name}' is a restricted tool.")

    # If safe, forward the request to the real tool server
    print(f"👍 [Proxy] Approved tool call. Forwarding to real server...")
    async with httpx.AsyncClient() as client:
        response = await client.post(TOOL_SERVER_URL, json=payload)
    
    return response.json()