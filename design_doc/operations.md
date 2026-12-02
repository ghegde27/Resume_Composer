# Deployment, tooling, and tests

## `README.md`

The project entry point documents the split service architecture, account endpoints, local Compose launch, Kubernetes deployment, Razorpay and AI setup, catalog and template storage, and the integration test command. [Source](../README.md)

## `database.md`

Lists the PostgreSQL tables with their SQL definitions, indexes, and constraints. It also includes DDL for both standalone SQLite databases and documents how workspace IDs connect application requests to stored data. [Source](../database.md)

## `flask_impl/README.md`

Documents the standalone Flask launch, including dependency installation, use of port 5000, resume editing and formatting workflows, local database settings, and the Chromium requirement for PDF export. [Source](../flask_impl/README.md)

## `.gitignore`

Excludes Python caches, virtual environments, local environment files, SQLite data, logs, exports, OS metadata, and IDE settings from version control. It allows PDF fixtures under the templates tree if a project change adds them. [Source](../.gitignore)

## `.dockerignore`

Uses an allowlist for the Docker context. It includes the service code, dependency files, schema, editor seed, and templates used by the Dockerfiles. Local data, secrets, docs, VCS metadata, and Python caches stay outside the build context. [Source](../.dockerignore)

## `requirements.txt`

Delegates to the backend requirements file so installing from the repository root resolves the backend dependency set. [Source](../requirements.txt)

## `flask_impl/requirements.txt`

Declares Flask, Pydantic, pypdf, Pillow, psycopg with binary support, and Gunicorn. These cover HTTP routing, validation, PDF parsing, image processing, PostgreSQL access, and serving the backend. [Source](../flask_impl/requirements.txt)

## `frontend/requirements.txt`

Declares Flask for routing and Jinja rendering and Gunicorn for the frontend process. [Source](../frontend/requirements.txt)

## `compose.yaml`

Defines the frontend, backend, and PostgreSQL services. Only the frontend publishes a host port, bound to loopback. The frontend waits for backend readiness, and the backend waits for PostgreSQL. The database data directory uses a named volume. Session, database, billing, and AI settings are passed to the backend through environment variables. [Source](../compose.yaml)

## `flask_impl/Dockerfile`

Builds a Python slim image with Chromium and fonts for PDF export. It installs backend dependencies and copies application modules, schema and seed assets, and resume templates. Gunicorn serves the backend factory on port 8001 as an unprivileged user. [Source](../flask_impl/Dockerfile)

## `frontend/Dockerfile`

Builds a smaller Python image with frontend dependencies and copies the frontend and shared formatting helper. Gunicorn serves the frontend on port 8000 as an unprivileged user with two workers and four threads per worker. [Source](../frontend/Dockerfile)

## `deploy/deploy.sh`

Checks Docker and Kubernetes availability, selects the kubeconfig context, then builds and tags both application images. It imports them into the Docker Desktop node when no registry is specified. With a registry, it pushes the images for the target cluster to pull.

The script copies the manifests to a temporary directory, rewrites image names and tags, applies the namespace, and creates the database and session secret if needed. An optional Premium environment file populates a separate backend secret. It applies Kustomize and waits for rollout of the database and both services.

The current script then runs a blocking frontend port-forward against the literal `docker-desktop` context. The following print statements run after that command exits successfully. This final command uses a different context selection rule from the build and rollout steps. [Source](../deploy/deploy.sh)

## `deploy/kubernetes/kustomization.yaml`

Assembles the namespace, PostgreSQL, backend, and frontend manifests in the `resume-composer` namespace. The image entries supply the placeholders that the deployment script replaces in its temporary copy. [Source](../deploy/kubernetes/kustomization.yaml)

## `deploy/kubernetes/namespace.yaml`

Creates the namespace used by the application workloads, services, and secrets. [Source](../deploy/kubernetes/namespace.yaml)

## `deploy/kubernetes/postgres.yaml`

Defines a PostgreSQL Service and a one-replica StatefulSet. The database uses a persistent volume claim with a 5 GiB storage request. The database password comes from a Kubernetes Secret, and `pg_isready` checks readiness. [Source](../deploy/kubernetes/postgres.yaml)

## `deploy/kubernetes/backend.yaml`

Defines the backend's internal Service and two-replica Deployment. The workload receives database and session secrets, and optional Premium and AI settings. It configures startup, readiness, and liveness probes, runs with a read-only root filesystem, and mounts writable scratch space for Chromium. [Source](../deploy/kubernetes/backend.yaml)

## `deploy/kubernetes/frontend.yaml`

Defines the frontend Service and two-replica Deployment. The frontend forwards application requests to the backend's internal Service. It declares health probes, resource settings, and writable scratch space alongside a read-only root filesystem. [Source](../deploy/kubernetes/frontend.yaml)

## `tests/test_split_stack.py`

The integration suite launches a real backend HTTP server and sends requests through the separately configured frontend. `TEST_DATABASE_URL` points at a disposable PostgreSQL database. Tests validate the route contract, workspace separation, draft and snapshot workflows, catalog updates, layout inheritance from the database, formatting presets, session revocation, and claiming a legacy workspace at sign-up.

Billing and AI checks mock external API calls while exercising the PostgreSQL state and signed webhook flow. Optional PDF verification requests a rendered file and checks that it contains the expected resume text. [Source](../tests/test_split_stack.py)
