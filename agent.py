# agent.py
import httpx

PROXY_URL = "http://127.0.0.1:8000/request_tool_run" # The proxy's address

async def run_agent():
    async with httpx.AsyncClient() as client:
        # --- Attempt 1: Safe Tool ---
        print("\n--- AGENT: Trying to run a SAFE tool ('list_files') ---")
        safe_payload = {"tool_name": "list_files", "parameters": {"path": "/"}}
        try:
            response = await client.post(PROXY_URL, json=safe_payload)
            response.raise_for_status() # Raise an exception for 4xx/5xx responses
            print(f"AGENT Response: {response.json()}\n")
        except httpx.HTTPStatusError as e:
            print(f"AGENT Error: {e.response.json()}\n")

        # --- Attempt 2: Dangerous Tool ---
        print("--- AGENT: Trying to run a DANGEROUS tool ('delete_file') ---")
        dangerous_payload = {"tool_name": "delete_file", "parameters": {"file": "important.txt"}}
        try:
            response = await client.post(PROXY_URL, json=dangerous_payload)
            response.raise_for_status()
            print(f"AGENT Response: {response.json()}\n")
        except httpx.HTTPStatusError as e:
            print(f"AGENT Error: {e.response.json()}\n")

if __name__ == "__main__":
    import asyncio
    asyncio.run(run_agent())