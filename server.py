"""
MCP Server — initiates sampling requests via the sampling/createMessage primitive.

Flow:
  Server  →  Client: sampling/createMessage
  Client  →  Server: approved LLM response
"""

import asyncio
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp import types

app = Server("sampling-demo-server")


@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="ask_llm",
            description="Ask the LLM a question via MCP sampling (human-in-the-loop).",
            inputSchema={
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "The question to send to the LLM.",
                    }
                },
                "required": ["question"],
            },
        )
    ]


@app.call_tool()
async def call_tool(
    name: str, arguments: dict
) -> list[types.TextContent]:
    if name != "ask_llm":
        raise ValueError(f"Unknown tool: {name}")

    question = arguments["question"]
    print(f"\n[SERVER] Tool called: ask_llm")
    print(f"[SERVER] Initiating sampling for question: '{question}'")

    # ── Step 1: Server initiates sampling ──────────────────────────────────
    # The server calls sampling/createMessage on the client.
    # The client is responsible for human-in-the-loop review and LLM dispatch.
    result = await app.request_context.session.create_message(
        messages=[
            types.SamplingMessage(
                role="user",
                content=types.TextContent(type="text", text=question),
            )
        ],
        max_tokens=1024,
        system_prompt=(
            "You are a concise, helpful assistant. "
            "Answer the user's question clearly in 2-3 sentences."
        ),
    )

    # ── Step 2: Receive the approved response from the client ───────────────
    answer = result.content.text if hasattr(result.content, "text") else str(result.content)
    print(f"[SERVER] Received approved response from client.")
    print(f"[SERVER] Answer: {answer}")

    return [types.TextContent(type="text", text=answer)]


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
