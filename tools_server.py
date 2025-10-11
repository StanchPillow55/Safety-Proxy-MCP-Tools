# tools_server.py
from fastapi import FastAPI, Body

app = FastAPI()

@app.post("/run_tool")
async def run_tool(payload: dict = Body(...)):
    tool_name = payload.get("tool_name")
    params = payload.get("parameters")
    print(f"✅ [Tool Server] Received and EXECUTED tool: {tool_name} with params: {params}")
    return {"status": "success", "result": f"Tool '{tool_name}' ran successfully."}