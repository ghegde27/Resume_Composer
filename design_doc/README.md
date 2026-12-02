# Resume Composer implementation guide

This guide covers each current project source, configuration, template, documentation, and test file. Local databases, logs, virtual environments, IDE state, and generated caches are per-installation artifacts.

| Guide | Coverage |
| --- | --- |
| [Backend and persistence](backend.md) | Flask routes, authentication, editor logic, drafts, PostgreSQL, billing, and rendering |
| [Frontend and templates](frontend.md) | HTTP gateway, browser interactions, page templates, and resume layouts |
| [Deployment, tooling, and tests](operations.md) | Root files, Docker images, Kubernetes manifests, deployment script, and integration tests |

## Request and rendering flow

```mermaid
flowchart LR
    Browser --> Frontend["Frontend Flask service"]
    Frontend --> Backend["Backend Flask service"]
    Backend --> Postgres["PostgreSQL"]
    Backend --> Chromium["Chromium PDF renderer"]
    Backend --> Razorpay["Razorpay subscription API"]
    Backend --> AI["Configured AI provider"]
    Razorpay --> Frontend
```

A browser request enters the frontend. The frontend forwards application routes to the backend, then renders structured workspace views into HTML. The backend returns the resume preview HTML and PDF attachments directly. PostgreSQL stores accounts, workspace data, billing state, the editor catalog, and the resume layout source. The standalone Flask launcher serves the UI and backend together and uses two local SQLite databases.

For exact column types and constraints, see [database.md](../database.md). For configuration and launch commands, see the [project README](../README.md).
