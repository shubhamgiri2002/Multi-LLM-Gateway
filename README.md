# Multi-LLm Gateway

A lightweight FastAPI gateway that automatically routes chat requests between **Google Gemini** and a local **Ollama** model.

Gemini is the primary provider. If Gemini fails, times out, reaches a rate limit, or is temporarily unavailable, the router tries Ollama. The browser UI shows which provider answered and displays the route taken for every request.

> This project is stateless by design: chat history stays in the browser, and usage statistics are kept in memory only.

## What this project does

- Sends a chat request to Gemini first.
- Automatically falls back to Ollama when Gemini cannot answer.
- Skips repeatedly failing providers with a circuit breaker.
- Records response time, provider outcomes, fallback count, and recent requests.
- Provides a simple web interface for chatting, checking provider health, and testing fallback behavior.
- Supports a demo switch that simulates a Gemini outage without changing the real provider configuration.

## System architecture

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart TD
    subgraph User["User Interface"]
        Browser["Web Browser"]
        UI["Chat and Route Dashboard"]
    end

    subgraph Gateway["FastAPI Gateway"]
        API["API Endpoints"]
        Router["LLM Router"]
        Breaker["Circuit Breaker"]
        Metrics["In-Memory Metrics"]
    end

    subgraph Providers["LLM Providers"]
        Gemini["Google Gemini"]
        Ollama["Local Ollama"]
    end

    Browser -->|"chat request"| UI
    UI -->|"POST /api/chat"| API
    API -->|"messages"| Router
    Router -->|"try primary"| Gemini
    Router -->|"try fallback"| Ollama
    Router -->|"provider state"| Breaker
    API -->|"record outcome"| Metrics
    Router -->|"reply and route"| API
    API -->|"JSON response"| UI
```

The frontend sends the current chat history and the new message to `/api/chat`. The router tries providers in priority order, records each attempt, and returns the answer plus its route. The server does not save conversation history or usage data.

## Project workflow

This diagram shows the complete path of one user request, from the browser to the final response.

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart TD
    subgraph Client["Browser"]
        wfBrowser["User enters a query"]
        wfHistory["Existing chat history"]
    end

    subgraph Gateway["FastAPI Gateway"]
        wfRequest["POST /api/chat"]
        wfValidate["Validate message"]
        wfBuild["Build message list"]
        wfRouter["LLM Router"]
        wfMetrics["Record metrics"]
        wfBreaker["Circuit Breaker"]
    end

    subgraph Providers["LLM Providers"]
        wfGemini["Gemini primary"]
        wfOllama["Ollama fallback"]
    end

    subgraph Result["Response"]
        wfReply["Build provider reply"]
        wfError["Build HTTP 503"]
        wfUI["Show answer and route"]
    end

    wfBrowser -->|"send query"| wfRequest
    wfHistory -->|"include history"| wfRequest
    wfRequest -->|"check request"| wfValidate
    wfValidate -->|"valid"| wfBuild
    wfBuild -->|"messages"| wfRouter
    wfRouter -->|"try Gemini first"| wfGemini
    wfGemini -->|"success"| wfReply
    wfGemini -->|"failure"| wfOllama
    wfOllama -->|"success"| wfReply
    wfOllama -->|"failure"| wfError
    wfReply -->|"record success"| wfMetrics
    wfError -->|"record failure"| wfMetrics
    wfMetrics -->|"JSON response"| wfUI
    wfRouter -.->|"check provider state"| wfBreaker
    wfBreaker -.->|"skip failed provider"| wfOllama
```

The workflow is:

1. The browser sends the query together with its existing chat history.
2. FastAPI validates the request and creates the message list.
3. The router tries Gemini first.
4. If Gemini fails, the router tries Ollama.
5. The circuit breaker can skip a provider that has failed repeatedly.
6. The result is recorded in the in-memory metrics store.
7. The browser displays the answer, provider used, latency, and route.

## Request routing flow

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart LR
    Request["Chat Request"] --> Gemini["Try Gemini"]
    Gemini -->|"success"| Reply["Return Reply"]
    Gemini -->|"failure or timeout"| Ollama["Try Ollama"]
    Ollama -->|"success"| Reply
    Ollama -->|"failure"| Error["Return HTTP 503"]
    Gemini -.->|"repeated failures"| Breaker["Open Circuit"]
    Breaker -.->|"skip Gemini"| Ollama
```

The circuit breaker changes provider behavior after repeated failures:

| State | Behavior |
|---|---|
| Closed | Provider is available and normal requests are sent to it. |
| Open | Provider is skipped during the configured cooldown period. |
| Half-open | One trial request is allowed after cooldown. A success closes the circuit; a failure opens it again. |

## Project structure

```text
multi-llm-routing-system/
├── app/
│   ├── main.py             FastAPI application and API routes
│   ├── config.py           Environment settings
│   ├── metrics.py          In-memory counters and recent-request log
│   ├── router.py           Provider priority, fallback, and circuit breaker
│   └── providers/
│       ├── base.py          Shared provider interface and errors
│       ├── gemini.py       Google Gemini REST client
│       └── ollama.py       Local Ollama chat client
├── static/
│   ├── index.html          Web interface
│   ├── app.js              Frontend API calls and route visualization
│   └── style.css           Interface styling
├── tests/
│   └── test_router.py      Routing and circuit-breaker tests
├── requirements.txt        Python dependencies
└── .env                    Local configuration, created by you
```

## Requirements

- Windows 10 or later
- Python 3.10 or later
- A Google Gemini API key for cloud responses
- Ollama for local fallback responses

You can run the app without a Gemini key, but Gemini will fail configuration checks and Ollama will handle requests.

## Installation

Open PowerShell in the project folder.

### 1. Create and activate a virtual environment

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
```

If PowerShell blocks the activation script, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Create the `.env` file

Create `.env` in the project root:

```dotenv
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash
GEMINI_TIMEOUT=20

OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
OLLAMA_TIMEOUT=120

BREAKER_THRESHOLD=3
BREAKER_COOLDOWN=30
MAX_HISTORY=10
```

Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey). The `.env` file is local configuration and should not be committed.

### 4. Install and start Ollama

Install Ollama from [ollama.com](https://ollama.com), then pull the configured model:

```powershell
ollama pull llama3.2
```

Start Ollama if it is not already running. The app expects it at `http://localhost:11434` by default.

### 5. Start the application

```powershell
uvicorn app.main:app --reload
```

Open:

- Web interface: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- Interactive API documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

## Configuration

| Variable | Default | Purpose |
|---|---:|---|
| `GEMINI_API_KEY` | Empty | Google Gemini API key. |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model used for generation. |
| `GEMINI_TIMEOUT` | `20` | Gemini request timeout in seconds. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama server URL. |
| `OLLAMA_MODEL` | `llama3.2` | Ollama model used for generation. |
| `OLLAMA_TIMEOUT` | `120` | Ollama request timeout in seconds. |
| `BREAKER_THRESHOLD` | `3` | Consecutive failures required to open a provider circuit. |
| `BREAKER_COOLDOWN` | `30` | Seconds a provider stays skipped after its circuit opens. |
| `MAX_HISTORY` | `10` | Maximum number of previous messages sent to a provider. |

## API reference

### `POST /api/chat`

Send a message and optional browser-side conversation history.

```json
{
  "message": "Explain circuit breakers in simple terms.",
  "history": [
    {
      "role": "user",
      "content": "What is a router?"
    },
    {
      "role": "assistant",
      "content": "A router chooses where a request should go."
    }
  ]
}
```

Successful response:

```json
{
  "reply": "A circuit breaker prevents repeated calls to a failing service...",
  "provider": "gemini",
  "fallback_used": false,
  "total_latency_ms": 842,
  "attempts": [
    {
      "provider": "gemini",
      "status": "success",
      "latency_ms": 842,
      "error": null,
      "error_kind": null
    }
  ]
}
```

If every provider fails, the endpoint returns HTTP `503` with details for every attempt.

### `GET /api/stats`

Returns total requests, success rate, fallback count, average latency, per-provider counters, circuit state, and the latest 50 request records.

### `GET /api/health`

Checks whether Gemini has a key and whether Ollama is reachable with the configured model. The Gemini health check does not consume API quota.

### `POST /api/simulate`

Simulates or clears a provider outage for demonstrations.

```json
{
  "provider": "gemini",
  "down": true
}
```

The simulated outage does not trip the real circuit breaker.

### `POST /api/stats/reset`

Clears all usage counters and recent-request records in memory.

## Try the fallback

1. Start the app and open [http://127.0.0.1:8000](http://127.0.0.1:8000).
2. Turn on **Simulate a Gemini outage** in the sidebar.
3. Send a query.
4. Watch the route panel show Gemini failing and Ollama answering.

You can also test fallback by removing `GEMINI_API_KEY`, stopping Gemini access, or stopping the Ollama server to observe the all-provider failure response.

## How provider errors are handled

Provider adapters convert network, timeout, HTTP, empty-response, and configuration problems into a common `ProviderError`. The router catches those errors and continues to the next provider.

The router also catches unexpected exceptions so that one provider cannot crash the full request. If all providers fail, it raises `AllProvidersFailed`, and `/api/chat` returns HTTP `503`.

## Tests

Run the routing tests:

```powershell
pytest
```

The tests cover:

- Direct success from the primary provider
- Automatic fallback after a rate limit
- HTTP `503` behavior when every provider fails
- Circuit-breaker skipping
- Simulated outages without affecting the real breaker

## Extending the system

To add another provider:

1. Create a class that extends `LLMProvider`.
2. Implement `generate()` and `health()`.
3. Add the provider instance to the `providers` list in `app/main.py`.

The provider order determines routing priority. The first provider is primary; later providers are fallbacks.

## Important notes

- Chat history is stored in the browser and sent with each request.
- Usage statistics reset whenever the server restarts.
- The project currently has no database and no persistent storage.
- The frontend polls `/api/stats` every five seconds and `/api/health` every twenty seconds.
- Keep API keys in `.env` and never commit secrets.
