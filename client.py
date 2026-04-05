"""
MCP Client — implements the full sampling flow from the diagram:

  ┌──────┐   ┌──────┐   ┌────────┐   ┌────────┐
  │  LLM │   │ User │   │ Client │   │ Server │
  └──────┘   └──────┘   └────────┘   └────────┘
                                          │
                              (1) Server initiates sampling
                                          │──sampling/createMessage──▶│
                              (2) Human-in-the-loop review (request)
                                          │◀──Present request──────────│
                                          │──Approve/modify────────────▶│
                              (3) Model interaction
                 │◀──Forward approved request──────────────────────────│
                 │──Return generation──────────────────────────────────▶│
                              (4) Response review
                                          │◀──Present response─────────│
                                          │──Approve/modify────────────▶│
                              (5) Complete request
                                          │◀──Return approved response──│

Usage:
  python client.py
"""

import asyncio
import sys
from dotenv import load_dotenv

load_dotenv()

import anthropic
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp import types


# ── Anthropic client (used by the client to interact with the LLM) ─────────
llm = anthropic.Anthropic()
MODEL = "claude-opus-4-6"


def human_review_request(
    messages: list[types.SamplingMessage],
    system_prompt: str | None,
    max_tokens: int,
) -> tuple[list[types.SamplingMessage], str | None] | None:
    """
    Human-in-the-loop: present the sampling REQUEST to the user for review.
    Returns (possibly modified) messages + system_prompt, or None to abort.
    """
    print("\n" + "═" * 60)
    print("  HUMAN REVIEW — Sampling Request")
    print("═" * 60)
    if system_prompt:
        print(f"  System prompt : {system_prompt}")
    for i, msg in enumerate(messages):
        text = msg.content.text if hasattr(msg.content, "text") else repr(msg.content)
        print(f"  Message [{i}]   : [{msg.role}] {text}")
    print(f"  Max tokens    : {max_tokens}")
    print("─" * 60)
    print("  Options: [A]pprove  [M]odify  [R]eject")
    choice = input("  Your choice: ").strip().lower()

    if choice == "r":
        print("  ✗ Request rejected by user.")
        return None

    if choice == "m":
        new_text = input("  Enter modified message text: ").strip()
        messages = [
            types.SamplingMessage(
                role=messages[0].role,
                content=types.TextContent(type="text", text=new_text),
            )
        ]
        print("  ✓ Request modified and approved.")
    else:
        print("  ✓ Request approved.")

    return messages, system_prompt


def human_review_response(response_text: str) -> str | None:
    """
    Human-in-the-loop: present the LLM RESPONSE to the user for review.
    Returns (possibly modified) response text, or None to abort.
    """
    print("\n" + "═" * 60)
    print("  HUMAN REVIEW — LLM Response")
    print("═" * 60)
    print(f"  LLM response:\n\n  {response_text}\n")
    print("─" * 60)
    print("  Options: [A]pprove  [M]odify  [R]eject")
    choice = input("  Your choice: ").strip().lower()

    if choice == "r":
        print("  ✗ Response rejected by user.")
        return None

    if choice == "m":
        new_text = input("  Enter modified response text: ").strip()
        print("  ✓ Response modified and approved.")
        return new_text

    print("  ✓ Response approved.")
    return response_text


async def sampling_callback(
    context,
    params: types.CreateMessageRequestParams,
) -> types.CreateMessageResult:
    """
    The client's sampling handler — called when the server sends
    sampling/createMessage. Implements every step of the diagram.
    """
    print("\n[CLIENT] Received sampling/createMessage from server.")

    # ── Step 2: Human-in-the-loop review of the REQUEST ────────────────────
    review = human_review_request(
        messages=list(params.messages),
        system_prompt=params.systemPrompt,
        max_tokens=params.maxTokens or 1024,
    )

    if review is None:
        # User rejected — return an error message to the server
        return types.CreateMessageResult(
            role="assistant",
            content=types.TextContent(
                type="text",
                text="[Sampling request was rejected by the user.]",
            ),
            model=MODEL,
            stopReason="end_turn",
        )

    approved_messages, approved_system = review

    # ── Step 3: Model interaction — forward to LLM ─────────────────────────
    print(f"\n[CLIENT] Forwarding approved request to LLM ({MODEL})...")

    anthropic_messages = [
        {
            "role": msg.role,
            "content": msg.content.text if hasattr(msg.content, "text") else str(msg.content),
        }
        for msg in approved_messages
    ]

    response = llm.messages.create(
        model=MODEL,
        max_tokens=params.maxTokens or 1024,
        system=approved_system or "You are a helpful assistant.",
        messages=anthropic_messages,
    )

    llm_text = next(
        (block.text for block in response.content if block.type == "text"), ""
    )
    print(f"[CLIENT] LLM generation received.")

    # ── Step 4: Response review ─────────────────────────────────────────────
    approved_response = human_review_response(llm_text)

    if approved_response is None:
        approved_response = "[Response was rejected by the user.]"

    # ── Step 5: Return approved response to server ─────────────────────────
    print("\n[CLIENT] Returning approved response to server.")
    return types.CreateMessageResult(
        role="assistant",
        content=types.TextContent(type="text", text=approved_response),
        model=MODEL,
        stopReason=response.stop_reason,
    )


async def run_demo():
    print("=" * 60)
    print("  MCP Sampling Primitive Demo")
    print("  Model: Claude Opus 4.6  |  Human-in-the-loop enabled")
    print("=" * 60)

    # Launch the MCP server as a subprocess
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["server.py"],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(
            read,
            write,
            sampling_callback=sampling_callback,
        ) as session:
            await session.initialize()
            print("\n[CLIENT] Connected to MCP server.")

            # List available tools
            tools_result = await session.list_tools()
            tool_names = [t.name for t in tools_result.tools]
            print(f"[CLIENT] Available tools: {tool_names}")

            # ── The server's tool triggers sampling/createMessage ───────────
            print("\n[CLIENT] Calling server tool 'ask_llm'...")
            result = await session.call_tool(
                "ask_llm",
                {"question": "What are the three laws of robotics?"},
            )

            print("\n" + "=" * 60)
            print("  FINAL RESULT")
            print("=" * 60)
            for content in result.content:
                if hasattr(content, "text"):
                    print(f"  {content.text}")
            print("=" * 60)


if __name__ == "__main__":
    asyncio.run(run_demo())
