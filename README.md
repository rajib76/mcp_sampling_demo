# MCP Sampling Primitive Demo

A Python demonstration of the **sampling primitive** in the [Model Context Protocol (MCP)](https://modelcontextprotocol.io/).

---

## What is MCP Sampling?

MCP sampling is a mechanism that allows an **MCP Server** to request an LLM completion from the **MCP Client**, rather than making the LLM call itself. This inverts the usual direction — the server asks the client to talk to the LLM on its behalf.

This design gives the client full control over:
- **Which LLM** is used (and the credentials/billing for it)
- **Human-in-the-loop review** of both the request and the response
- **Safety and compliance policies** before anything reaches the model

### Sampling Flow

```
  ┌──────┐   ┌──────┐        ┌────────┐             ┌────────┐
  │  LLM │   │ User │        │ Client │             │ Server │
  └──┬───┘   └──┬───┘        └───┬────┘             └───┬────┘
     │          │                │                       │
     │          │                │   (1) Server          │
     │          │                │   initiates sampling  │
     │          │                │◀── sampling/          │
     │          │                │    createMessage ─────│
     │          │                │                       │
     │          │   (2) Human-in-the-loop review         │
     │          │◀── Present request ───────────────────-│
     │          │─── Review and approve/modify ─────────▶│
     │          │                │                       │
     │   (3) Model interaction   │                       │
     │◀── Forward approved ──────│                       │
     │    request                │                       │
     │─── Return generation ────▶│                       │
     │          │                │                       │
     │          │   (4) Response review                  │
     │          │◀── Present response ──────────────────-│
     │          │─── Review and approve/modify ─────────▶│
     │          │                │                       │
     │          │                │   (5) Complete        │
     │          │                │   request             │
     │          │                │─── Return approved ──▶│
     │          │                │    response           │
```

### Steps Explained

| Step | Actor | Description |
|------|-------|-------------|
| 1 | Server | Calls `sampling/createMessage` — requests the client to run an LLM completion |
| 2 | Client → User | Presents the request for human review. User can approve, modify, or reject |
| 3 | Client → LLM | Forwards the approved request to Claude via the Anthropic API |
| 4 | Client → User | Presents the LLM response for human review. User can approve, modify, or reject |
| 5 | Client → Server | Returns the approved response — server receives it as the result of its `create_message()` call |

---

## Project Structure

```
mcp_sampling_example/
├── server.py        # MCP Server — exposes the ask_llm tool, initiates sampling
├── client.py        # MCP Client — handles sampling callback with human review
├── .env             # Your API key (never committed to git)
├── .gitignore       # Excludes .env, .venv, __pycache__
├── requirements.txt # Python dependencies
└── README.md        # This file
```

### `server.py`

- Defines an MCP server with a single tool: `ask_llm`
- When `ask_llm` is called, it calls `session.create_message()` to send a `sampling/createMessage` request **back to the client** over the stdio transport
- Waits for the client to return an approved response, then returns it as the tool result

### `client.py`

- Launches `server.py` as a subprocess and connects via stdio
- Registers a `sampling_callback` that is invoked whenever the server sends `sampling/createMessage`
- Inside the callback:
  1. Shows the **request** to the user for approval/modification/rejection
  2. Calls the **Anthropic API** (Claude Opus 4.6) with the approved request
  3. Shows the **response** to the user for approval/modification/rejection
  4. Returns the approved response to the server

---

## Prerequisites

- Python 3.10+
- An [Anthropic API key](https://console.anthropic.com/)

---

## Setup

### 1. Clone / open the project

```bash
cd /path/to/mcp_sampling_example
```

### 2. Create and activate a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate         # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Add your Anthropic API key

Edit the `.env` file (already created, never committed to git):

```
ANTHROPIC_API_KEY=sk-ant-your-key-here
```

---

## Running the Demo

```bash
python client.py
```

You do **not** need to start `server.py` manually — `client.py` launches it automatically as a subprocess.

### Example Session

```
============================================================
  MCP Sampling Primitive Demo
  Model: Claude Opus 4.6  |  Human-in-the-loop enabled
============================================================

[CLIENT] Connected to MCP server.
[CLIENT] Available tools: ['ask_llm']
[CLIENT] Calling server tool 'ask_llm'...

[SERVER] Tool called: ask_llm
[SERVER] Initiating sampling for question: 'What are the three laws of robotics?'
[CLIENT] Received sampling/createMessage from server.

════════════════════════════════════════════════════════════
  HUMAN REVIEW — Sampling Request
════════════════════════════════════════════════════════════
  System prompt : You are a concise, helpful assistant...
  Message [0]   : [user] What are the three laws of robotics?
  Max tokens    : 1024
────────────────────────────────────────────────────────────
  Options: [A]pprove  [M]odify  [R]eject
  Your choice: a
  ✓ Request approved.

[CLIENT] Forwarding approved request to LLM (claude-opus-4-6)...
[CLIENT] LLM generation received.

════════════════════════════════════════════════════════════
  HUMAN REVIEW — LLM Response
════════════════════════════════════════════════════════════
  LLM response:

  Asimov's Three Laws of Robotics are: 1) A robot may not
  injure a human being...
────────────────────────────────────────────────────────────
  Options: [A]pprove  [M]odify  [R]eject
  Your choice: a
  ✓ Response approved.

[CLIENT] Returning approved response to server.
[SERVER] Received approved response from client.

============================================================
  FINAL RESULT
============================================================
  Asimov's Three Laws of Robotics are: ...
============================================================
```

### Human Review Options

At each review prompt you have three choices:

| Key | Action |
|-----|--------|
| `a` | **Approve** — pass through as-is |
| `m` | **Modify** — type a replacement before forwarding |
| `r` | **Reject** — abort; a rejection notice is returned instead |

---

## Key Concept: Why the Server Doesn't Call the LLM Directly

In MCP, servers are intentionally kept **LLM-agnostic**. The server has no API key and no knowledge of which model the client is using. This means:

- The **client** decides which LLM to use and pays for it
- The **client** enforces safety, compliance, and human oversight policies
- The **server** stays portable — it works with any MCP client regardless of the LLM behind it

The `sampling/createMessage` call travels over the same **stdio pipe** that the client opened to talk to the server — the direction just reverses for this one request.

---

## Dependencies

| Package | Purpose |
|---------|---------|
| `mcp` | MCP server/client SDK |
| `anthropic` | Anthropic Python SDK (calls Claude) |
| `python-dotenv` | Loads `ANTHROPIC_API_KEY` from `.env` |
