# URL Shortener & AI Reliability Agent

A URL shortening service built with C# and .NET, extended with
an AI-powered reliability agent capable of investigating service
degradation, retrieving historical incidents, recommending
remediation, and verifying system recovery.

The project explores distributed systems, backend engineering,
service reliability, AI agents, and Retrieval-Augmented Generation
(RAG).

## Live Demo

- [Test the AI Reliability Agent](https://url-shortener-agent-543807386452.us-central1.run.app/)
- [URL Shortener Backend](https://url-shortener-service-543807386452.us-central1.run.app/)
- [Devpost Hackathon Submission](https://devpost.com/software/urlshortener-health-check-agent-cf08rn)

## Motivation

Production systems can experience performance degradation,
cache failures, and unexpected increases in error rates.

Traditional monitoring systems can identify symptoms, but
investigating their root causes often requires additional
manual intervention.

This project explores how AI agents can assist engineers by
combining live system diagnostics, historical operational
knowledge, and controlled remediation workflows.

## Architecture

```mermaid
flowchart TD
    U[User] --> A[Reliability Agent - FastAPI]
    C[API Client] --> S[URL Shortener - .NET]
    A <--> L[Gemini LLM]
    A --> R[RAG Retrieval Layer]
    R <--> D[(CockroachDB Incident Memory)]
    A --> T[Diagnostic Tools]
    T <--> S
    A --> H[Human Approval]
    H --> M[Controlled Remediation]
    M --> S
    M --> V[Post-remediation Verification]
    V --> A
```

## Core Components

### 1. URL Shortener

A backend service responsible for creating shortened URLs,
managing URL mappings, and redirecting requests to their
original destinations.

Features:

- REST API endpoints
- URL creation and retrieval
- HTTP redirects
- In-memory URL mappings
- Cache behavior simulation
- Service health monitoring
- Performance and diagnostic endpoints
- Simulated service degradation

### 2. AI Reliability Agent

A Python-based agent powered by Google Gemini and FastAPI.

The agent investigates operational issues by selecting and
executing diagnostic tools based on the user's request,
historical incidents, and live system evidence.

Features:

- Dynamic, LLM-driven diagnostic tool selection
- Multi-step incident investigation
- System health analysis
- Cache performance analysis
- Redirect latency and error rate analysis
- Evidence-based incident diagnosis
- Human-approved remediation
- Post-remediation verification

The language model proposes tool calls, while the Python
runtime validates and executes authorized tools.

### 3. Persistent Operational Memory

CockroachDB provides persistent storage for operational
incident history.

Historical incident information helps the agent recognize
recurring problems and contextualize new investigations.

Unlike temporary conversational memory, persistent incident
memory can remain available across separate investigations.

### 4. Retrieval-Augmented Generation (RAG)

The retrieval layer extends the agent's ability to use
historical operational knowledge during investigations.

The current retrieval approach includes:

- Query-based search term extraction
- Service-specific incident retrieval
- Bounded candidate selection
- Relevance scoring
- Ranking historical incidents
- Providing relevant incident context to the agent

Historical incidents are used as supporting context rather
than definitive evidence. The agent must validate its
diagnosis against current system conditions.

The retrieval layer is designed to support future semantic
search and vector-based retrieval without requiring major
changes to the agent's investigation workflow.

## Agent Investigation Workflow

1. The user reports a performance or reliability issue.
2. Relevant historical incidents are retrieved.
3. Gemini evaluates the available context.
4. The agent selects appropriate diagnostic tools.
5. The Python runtime validates and executes tool calls.
6. Live system metrics are analyzed.
7. The agent identifies a likely root cause.
8. A remediation action is proposed.
9. The user approves the proposed action.
10. The remediation is executed.
11. System metrics are checked to verify recovery.

## Available Diagnostic Tools

| Tool | Responsibility |
| --- | --- |
| `get_system_health` | Retrieve overall service health |
| `get_redirect_metrics` | Analyze redirect performance and errors |
| `get_cache_status` | Inspect cache availability and performance |

## Example Investigation

The following metrics illustrate a simulated cache failure
and a healthy system state.

| Metric | Degraded State | Healthy State |
| --- | ---: | ---: |
| Cache hit rate | 3% | 93% |
| Average latency | 780 ms | 45 ms |
| P95 latency | 2,150 ms | 90 ms |
| Error rate | 8% | 0.2% |

The agent investigates the relationship between cache
performance, redirect latency, and error rates before
recommending an appropriate remediation.

These metrics represent simulated demonstration scenarios,
not production benchmarks.

## Technology Stack

| Technology | Purpose |
| --- | --- |
| C# | Backend service development |
| .NET | URL Shortener runtime |
| Python | Agent orchestration and retrieval |
| FastAPI | Agent API |
| Google Gemini | LLM reasoning and tool selection |
| CockroachDB | Persistent operational memory |
| Google Cloud Run | Cloud deployment |
| Google Cloud Build | Container build infrastructure |
| Artifact Registry | Container image storage |
| Secret Manager | Cloud credential management |
| Git | Version control |

## Engineering Principles

This project applies several backend and software engineering
principles:

- Separation of concerns
- Service-oriented architecture
- API-driven communication
- Modular retrieval architecture
- Persistent state management
- Observability
- Fault simulation and recovery
- Human-in-the-loop automation
- Controlled AI tool execution
- Evidence-based decision-making
- Cloud-native deployment

## Security and Safety

The reliability agent operates within controlled boundaries:

- Diagnostic tools are explicitly allowlisted.
- Tool calls are validated by the application runtime.
- Remediation requires human approval.
- Historical information is verified against live evidence.
- System recovery is checked after remediation.
- Credentials should be managed outside the source code.

## Running Locally

### Prerequisites

- .NET SDK compatible with the URL Shortener project
- Python
- Gemini API credentials
- CockroachDB instance
- Git

### Backend Service

Open the .NET solution in Visual Studio, restore the project
dependencies, and start the URL Shortener service.

### Reliability Agent

1. Navigate to the Python agent directory.
2. Create and activate a Python virtual environment.
3. Install the required Python dependencies.
4. Configure Gemini and CockroachDB credentials.
5. Configure the URL Shortener service endpoint.
6. Start the FastAPI application.

The backend and agent must be able to communicate with each
other for live investigations and remediation.

Never commit API keys, database credentials, private keys,
or environment files containing secrets.

## Roadmap

- [x] URL shortening and redirection
- [x] Service health and diagnostic endpoints
- [x] Cache failure simulation
- [x] AI-driven diagnostic tool selection
- [x] Persistent incident memory
- [x] Human-approved remediation
- [x] Post-remediation verification
- [x] Google Cloud Run deployment
- [x] Initial historical incident retrieval and ranking
- [ ] Semantic search and vector-based retrieval
- [ ] Redis-backed distributed caching
- [ ] Expanded automated integration testing
- [ ] Improved support for user-provided data
- [ ] Support for monitoring additional backend services
- [ ] RAG retrieval quality evaluation

## Author

**Bryan Simbafo**

Software Engineer interested in backend engineering,
distributed systems, service reliability, and AI automation.