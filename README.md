<div align="center">

# DataForge ğŸ”¬

**Real-time scientific and sensor data processing, with anomaly detection you can explain.**

CERN ALICE collision events and radar, LIDAR and telemetry streams go in.<br>
Fused, scored and explained events come out.

[![CI](https://github.com/Jeylani-2526/dataforge/actions/workflows/ci.yml/badge.svg)](https://github.com/Jeylani-2526/dataforge/actions/workflows/ci.yml)
[![Milestone](https://img.shields.io/badge/milestone-M8%20%C2%B7%20Explainable%20AI-blue)](#-where-we-stand)
[![TRL](https://img.shields.io/badge/TRL-4%E2%80%935%20prototype-orange)](#-at-a-glance)
[![Python](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Docker Compose](https://img.shields.io/badge/run%20with-Docker%20Compose-2496ED?logo=docker&logoColor=white)](docker-compose.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[How it works](#-how-it-works) Â·
[Where we stand](#-where-we-stand) Â·
[Quick start](#-quick-start) Â·
[Modules](#-modules) Â·
[Docs](#-documentation-map) Â·
[Contributing](#-contributing)

</div>

---

## ğŸ“Œ At a glance

- **Ingests** CERN ALICE Run 1 event data and synthetic radar, LIDAR and telemetry streams.
- **Streams and cleans** them through Kafka and PySpark Structured Streaming, with event-time watermarks.
- **Fuses** the streams onto one timeline (Â±500 ms join window) and stores the result in TimescaleDB.
- **Detects anomalies** with an Isolation Forest plus robust z-score model, and **explains** each alarm with SHAP.

> [!NOTE]
> DataForge is a **TRL 4â€“5 research prototype**. It is built to prove that the pipeline and the AI logic are
> correct on laptop hardware with Docker Compose. It is not a production deployment.

### ğŸ§­ Why ALICE OÂ²?

ALICE OÂ² (Onlineâ€“Offline) is CERN's system for processing millions of particle collisions per second, in
parallel and with fault tolerance. Radar, LIDAR and telemetry sensors produce the same kind of continuous,
time-sensitive, event-like data. DataForge adapts that proven scientific architecture to industrial and
defence sensor systems.

---

## ğŸ”§ How it works

```mermaid
flowchart LR
    subgraph SRC["ğŸ“¡ Sources"]
        A["ALICE Run 1<br/>events"]
        S["Synthetic sensors<br/>radar Â· LIDAR Â· telemetry"]
    end
    subgraph PIPE["ğŸ”„ Pipeline"]
        AD["Adaptation<br/>Avro Â· Parquet"]
        K["Kafka<br/>KRaft"]
        SP["Spark<br/>clean Â· sync"]
        F["Fusion<br/>Â±500 ms join"]
    end
    subgraph STORE["ğŸ—„ï¸ Storage"]
        DB[("TimescaleDB")]
    end
    subgraph AI["ğŸ§  Intelligence"]
        ML["Anomaly detection<br/>IForest + z-score"]
        X["Explainable AI<br/>SHAP"]
    end
    subgraph OUT["ğŸ–¥ï¸ Delivery Â· M9"]
        API["FastAPI"]
        UI["React dashboard"]
    end
    A --> AD
    S --> AD
    AD --> K --> SP --> F --> DB
    DB --> ML --> X --> DB
    DB --> API --> UI
```

| Stage | What happens |
|---|---|
| ğŸ“¡ **Sources** | ALICE events are pulled from the CERN Open Data Portal. Python generators produce sensor streams with labelled, injected anomalies. |
| ğŸ”„ **Adaptation** | Records are validated against versioned Avro schemas and stored as Parquet. |
| ğŸšš **Streaming** | Kafka carries each source on its own topic. Spark cleans and windows them on event time. |
| ğŸ”— **Fusion** | ALICE and sensor events are joined into `fused_events`, with checkpointed, replay-safe writes. |
| ğŸ§  **Detection** | Each stream gets a 0â€“1 `risk_score`, an alarm line at a 1% false-alarm budget, and a confidence value. |
| ğŸ’¬ **Explanation** | Every alarm gets the features that drove it, their direction, and a sentence an operator can read. |
| ğŸ–¥ï¸ **Delivery** | A FastAPI backend and a React dashboard show live alerts and their explanations (M9). |

<details>
<summary><b>Full architecture diagram</b></summary>
<br>

![DataForge architecture](docs/architecture/DataForge_Architecture.png)

The written description is in [`docs/architecture/ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md), and module ownership is in
[`module_ownership_map.md`](docs/architecture/module_ownership_map.md).

</details>

---

## ğŸ“Š Where we stand

**Now:** M8 Â· Explainable AI, 23 November â€“ 20 December 2026.
The plan is in [`m8_kickoff_notes.md`](docs/milestones/milestone7/m8_kickoff_notes.md).

| # | Milestone | Dates | Status |
|---|---|---|---|
| M1 | Project Understanding & Requirements | 11 May â€“ 7 Jun 2026 | âœ… Completed |
| M2 | Data Schema & Model Design | 8 Jun â€“ 5 Jul 2026 | âœ… Completed |
| M3 | Data Generation & Preprocessing | 6 Jul â€“ 2 Aug 2026 | âœ… Completed |
| M4 | Data Adaptation Layer | 3 Aug â€“ 30 Aug 2026 | âœ… Completed, with open items |
| M5 | Streaming Pipeline | 31 Aug â€“ 27 Sep 2026 | âœ… Completed, with open items |
| M6 | Data Fusion & Synchronization | 28 Sep â€“ 8 Nov 2026 | âœ… Completed, with open items |
| M7 | AI/ML Anomaly Detection | 2 Nov â€“ 22 Nov 2026 | âœ… Completed, with open items |
| **M8** | **Explainable AI Layer** | **23 Nov â€“ 20 Dec 2026** | **ğŸ”„ In progress** |
| M9 | Dashboard, API & Integration | 21 Dec 2026 â€“ 14 Feb 2027 | â³ Upcoming |
| M10 | Testing & Final Delivery | 15 Feb â€“ 9 Apr 2027 | â³ Upcoming |

The week-by-week plan is in the [Roadmap document](docs/milestones/DataForge_Roadmap.docx), and every milestone package is listed in
[`docs/milestones/`](docs/milestones/).

### ğŸ¯ Prototype performance bar

These targets were agreed with the project supervisor for laptop-Docker hardware. They are **not** the
industrial targets of the full 36-month proposal. "Completed" on a milestone does not mean every bar is met:
gaps are measured, given a named cause, and carried forward to M10.

| Metric | Target | Latest measured | Status |
|---|---|---|---|
| Data loss | â‰¤ 1% | 0.0% (M5, M6) | âœ… Met |
| Model AUC | â‰¥ 0.85 | 0.997 pooled, 0.992 worst stream (M7) Â¹ | âœ… Met |
| False-positive rate | â‰¤ 5% | 0.88% pooled, 0.94% worst stream (M7) Â¹ | âœ… Met |
| Throughput | â‰¥ 10,000 events/sec | 1,417 events/sec like-for-like, ~3,650 pipeline capacity (M5) | âš ï¸ Not met â†’ M10 |
| Latency (p95) | â‰¤ 500 ms | 5.7 s streaming (M5), 19.3 s fused path (M6), structural to the trigger interval | âš ï¸ Not met â†’ M10 |
| Time sync (software) | Â± 1 ms | p95 96 ms, from sensor event spacing rather than clock error (M6) | âš ï¸ Not met â†’ M10 |

Â¹ Measured on **synthetic** anomalies.

<details>
<summary><b>Milestone notes, M4 â€“ M7</b></summary>

#### M4 Â· Data Adaptation Layer
- **Delivered:** the adaptation layer, schema-versioning enforcement, format conversion, staging-to-production promotion and TimescaleDB port-config fixes. Marked Completed after the M5 review on 30 September 2026.
- **Carried forward:** the throughput bar, now tracked as M5 Open Item 1. Items 1, 3 and 4 remain open.
- **Details:** [`m4_package_cover_note.md`](docs/milestones/milestone4/m4_package_cover_note.md) and [`open_items_m4.md`](docs/milestones/milestone4/open_items_m4.md).

#### M5 Â· Streaming Pipeline
- **Delivered:** live Kafka (KRaft) producers on all four topics, the Spark Structured Streaming consumer with event-time watermarks and windows, schema-versioning enforcement on every streamed record, and the throughput benchmark with its root-cause fix. Accepted at the review on 30 September 2026.
- **Carried forward:** throughput (Open Item 1) and end-to-end latency (Open Item 6). Open Items 2 and 9, checkpointing and clean shutdown, were resolved in M6W21T2.
- **Details:** [`m5_package_cover_note.md`](docs/milestones/milestone5/m5_package_cover_note.md), [`m5_validation_report.md`](docs/milestones/milestone5/m5_validation_report.md) and [`open_items_m5.md`](docs/milestones/milestone5/open_items_m5.md).

#### M6 Â· Data Fusion & Synchronization
- **Delivered:** live fusion of the ALICE and sensor streams with a Â±500 ms join window, checkpointed and replay-safe writes to `fused_events`, conformance PASS and 100% fused-reference resolution, with zero duplicates and zero watermark drops. Closed on 8 November 2026 after an 18-day pause.
- **Carried forward:** fused-path latency (Open Item 5) and timestamp alignment.
- **Details:** [`m6_package_cover_note.md`](docs/milestones/milestone6/m6_package_cover_note.md) and [`open_items_m6.md`](docs/milestones/milestone6/open_items_m6.md).

#### M7 Â· AI/ML Anomaly Detection
- **Delivered:** model v2 per stream (Isolation Forest plus a per-feature robust z-score, with telemetry integrity rules), the evaluation report, the baseline comparison, and batch scoring of 12,123 aligned fused rows verified by SQL. Closed on 22 November 2026.
- **Carried forward:** live scoring inside the fusion stream moves to M8, and the PyTorch deep model is deferred to M10.
- **Details:** [`m7_package_cover_note.md`](docs/milestones/milestone7/m7_package_cover_note.md), [`m7_evaluation_report.md`](docs/milestones/milestone7/m7_evaluation_report.md) and [`open_items_m7.md`](docs/milestones/milestone7/open_items_m7.md).

GitHub tags mark each milestone close, for example `M6-W26-abdalla`, `M6-W26-beyza` and `M6-W26-omer`.

</details>

---

## ğŸš€ Quick start

### Prerequisites

| Tool | Version |
|---|---|
| Docker Desktop | 4.x or later, running |
| Git | any recent version |
| Python | 3.11 or later (for the ML scripts and tests) |
| Java | 17 (only for running the PySpark tests outside Docker) |

### 1. Clone and configure

```bash
git clone https://github.com/Jeylani-2526/dataforge.git
cd dataforge
cp .env.example .env    # the defaults work for local development
```

### 2. Start the infrastructure

```bash
docker compose up -d
```

With no profile flags, Compose starts only the always-on services:

| Service | Address | Notes |
|---|---|---|
| Kafka | `localhost:9092` | KRaft mode, no ZooKeeper |
| Kafka UI | http://localhost:8080 | Browse topics and messages |
| TimescaleDB | `localhost:5433` | Mapped to 5433 on the host so it does not clash with a local PostgreSQL. Inside the Docker network it is `timescaledb:5432` |
| Adminer | http://localhost:8081 | Database UI. Server `timescaledb`, user and password from `.env` |

### 3. Start the pipeline

Each pipeline service sits behind a milestone profile. Profiles do not cascade, so list every one you need:

```bash
docker compose \
  --profile m3-and-above --profile m4-and-above \
  --profile m5-and-above --profile m6-and-above \
  up --build -d
```

| Profile | Adds |
|---|---|
| `m3-and-above` | `sensor-generators` |
| `m4-and-above` | `adaptation-layer` |
| `m5-and-above` | `alice-ingestion`, `spark-processor` |
| `m6-and-above` | `fusion-engine` |
| `m7-and-above` Â· `m8-and-above` | Placeholders. M7 and M8 code runs from `services/ml/` (step 4) |
| `m9-and-above` | `api` on http://localhost:8000 and `dashboard` on http://localhost:3000, arriving in M9 |

> [!WARNING]
> **Restarting `alice-ingestion` while `spark-processor` keeps running** makes the windowed ALICE counts
> drop records as late. Restarting only `spark-processor` does not fix it, because its checkpoint
> restores the saved watermark (M5 Open Item 8). Use this order:
>
> ```bash
> docker compose stop spark-processor
> docker compose restart alice-ingestion
> docker compose run --rm --no-deps --entrypoint sh spark-processor -c "rm -rf /app/checkpoints/alice_throughput"
> docker compose up -d spark-processor
> ```
>
> Staging writes and the fusion join are not affected.

### 4. Train the model and score fused events

```bash
pip install -r services/ml/requirements.txt

# Train model v2. The .joblib files are not committed, so every machine builds its own.
python services/ml/model_v2.py train

# Score fused rows from a point in time. Add --dry-run to report without writing.
python services/ml/batch_score.py --since 2026-11-12T07:06:00Z
```


### 5. Known stack gotchas

Three issues found during M6-M8 integration testing. Each one produces a silent failure rather than
an obvious error, so they are worth knowing before the first run.

#### 12.2 · Empty `.env` values swallow trailing comments

Bash and Docker Compose treat everything after `=` as the value, including `# ...` text. An empty
value with a trailing comment assigns the comment string as the value:

```bash
# Wrong — KAFKA_BOOTSTRAP_SERVERS gets the value "# broker address"
KAFKA_BOOTSTRAP_SERVERS=   # broker address

# Correct — comment on its own line, value on the next
# broker address
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
```

Compare your local `.env` against `.env.example` if a service cannot reach Kafka or TimescaleDB
after a fresh clone. The defaults in `.env.example` are safe for local development and have no
trailing comments.

#### 12.3 · `spark-processor` must run whenever `fusion-engine` runs

`fusion-engine` joins ALICE events against sensor events that `spark-processor` writes to the
staging tables. If `spark-processor` is stopped while fusion is running, the join window finds no
matching sensor rows and fusion produces orphaned ALICE-only rows that never fuse (confirmed in
M8W29T3, commit 67998aa).

Always start both together:

```bash
docker compose \
  --profile m5-and-above --profile m6-and-above \
  up --build -d
```

If `spark-processor` stops unexpectedly, restart it before restarting fusion:

```bash
docker compose restart spark-processor
# wait ~10 s for the Kafka consumer to reconnect
docker compose restart fusion-engine
```

#### 12.5 · Seeding ALICE events on a fresh volume

A fresh `docker compose up` creates an empty `events` table. The ingestion script must run before
fusion can produce any fused rows:

```bash
# 1. Load the ALICE sample into staging (68 events)
python scripts/ingestion/staging_ingestion_script.py \
  data/synthetic/alice.jsonl

# 2. Promote staging rows to production
python scripts/ingestion/promote_to_production.py

# 3. Confirm the row count
docker exec dataforge-timescaledb \
  psql -U dataforge -d dataforge \
  -c "SELECT COUNT(*) FROM events;"
#  count
# -------
#     68
```

Run step 1-2 once per fresh volume, before starting the pipeline (step 3 above). Re-running them
on a populated volume is safe — the promotion script skips rows that already exist.

The scripts connect to `localhost:5433` with the default credentials from `.env.example`.

---

## ğŸ§ª Running tests

Each service keeps its own `requirements.txt`. Install the ones you need, then run pytest from the repo root.
This matches what CI runs:

```bash
pip install pytest \
  -r services/adaptation-layer/requirements.txt \
  -r services/streaming/spark/requirements.txt \
  -r services/ml/requirements.txt

pytest services/ -v
```

> [!TIP]
> The Spark and fusion tests need **Java 17**. PySpark 3.5 fails on Java 23 and later.

CI ([`ci.yml`](.github/workflows/ci.yml)) runs on every push and pull request to `develop` and `main`. It runs flake8,
validates `docker-compose.yml` and runs the Python tests. JavaScript lint switches on once the dashboard lands in M9.

---

## ğŸ§© Modules

| # | Module | Folder | Tech | Status |
|---|---|---|---|---|
| 1 | ğŸ“¡ ALICE event ingestion | [`services/data-sources/alice-ingestion/`](services/data-sources/alice-ingestion/) | CERN Open Data Portal (Run 1) | âœ… |
| 2 | ğŸ“¡ Sensor generators | [`services/data-sources/sensor-generators/`](services/data-sources/sensor-generators/) | Python: radar, LIDAR, telemetry | âœ… |
| 3 | ğŸ”„ Data adaptation | [`services/adaptation-layer/`](services/adaptation-layer/) | Avro, Parquet, versioned schemas | âœ… |
| 4 | ğŸšš Streaming | [`docker-compose.yml`](docker-compose.yml) | Apache Kafka (Confluent `cp-kafka` 7.6, KRaft) | âœ… |
| 5 | ğŸ§¹ Cleaning & sync | [`services/streaming/spark/`](services/streaming/spark/) | PySpark 3.5 Structured Streaming, watermarks | âœ… |
| 6 | ğŸ”— Data fusion | [`services/fusion/`](services/fusion/) | PySpark window join, TimescaleDB | âœ… |
| 7 | ğŸ§  Anomaly detection | [`services/ml/`](services/ml/) | scikit-learn: Isolation Forest + robust z-score | âœ… |
| 8 | ğŸ’¬ Explainable AI | [`services/ml/`](services/ml/) | SHAP | ğŸ”„ M8 |
| 9 | ğŸ–¥ï¸ Dashboard & API | [`services/dashboard/`](services/dashboard/) | FastAPI, React | â³ M9, specs and wireframes ready |
| 10 | âœ… Testing & validation | [`services/testing/`](services/testing/) | pytest, Locust, custom performance harness | â³ M10 |

**Storage:** TimescaleDB 2.x on PostgreSQL 16 Â· **Serialization:** Apache Avro, Parquet Â·
**Infrastructure:** Docker Compose

---

## ğŸ“ Repository layout

```text
dataforge/
â”œâ”€â”€ .github/               CI workflow, issue templates, PR template
â”œâ”€â”€ data/                  ALICE and synthetic samples, training splits, alignment output
â”œâ”€â”€ docs/                  Architecture, requirements, schemas, database, API, milestones
â”œâ”€â”€ infrastructure/
â”‚   â”œâ”€â”€ docker/            One Dockerfile per service
â”‚   â””â”€â”€ scripts/           init-db.sql and database migrations
â”œâ”€â”€ schemas/               Avro schemas (.avsc), test records, schema validator
â”œâ”€â”€ scripts/               Data quality checks and one-off generators
â”œâ”€â”€ services/
â”‚   â”œâ”€â”€ data-sources/      Modules 1â€“2: alice-ingestion, sensor-generators
â”‚   â”œâ”€â”€ adaptation-layer/  Module 3
â”‚   â”œâ”€â”€ streaming/spark/   Module 5
â”‚   â”œâ”€â”€ fusion/            Module 6
â”‚   â”œâ”€â”€ ml/                Modules 7â€“8: features, models, scoring, XAI
â”‚   â”œâ”€â”€ dashboard/         Module 9: backend, frontend, specs, wireframes
â”‚   â”œâ”€â”€ testing/           Module 10
â”‚   â””â”€â”€ ai-ml/             Retired stubs (M8 decision D4). Code lives in services/ml/
â”œâ”€â”€ .env.example           Environment variable template
â”œâ”€â”€ docker-compose.yml     Full-stack orchestration with milestone profiles
â””â”€â”€ CONTRIBUTING.md        Branching, commits, PR process
```

---

## ğŸ“š Documentation map

| Looking forâ€¦ | Go to |
|---|---|
| Architecture and module ownership | [`docs/architecture/`](docs/architecture/) |
| Requirements and the prototype bar | [`docs/requirements/`](docs/requirements/) |
| Data specs, ALICE field inventory, anomaly injection | [`docs/data/`](docs/data/) |
| Avro schema specs | [`docs/schemas/`](docs/schemas/) |
| Database ERD, tables and contracts | [`docs/database/`](docs/database/) |
| API contracts for the dashboard | [`docs/api/`](docs/api/) |
| Milestone packages and open items | [`docs/milestones/`](docs/milestones/) |
| Testing strategy | [`docs/Dataforge Testing Strategy.md`](<docs/Dataforge Testing Strategy.md>) |
| Glossary | [`docs/glossary.md`](docs/glossary.md) |

---

## ğŸ‘¥ Team

| Member | Role | Focus |
|---|---|---|
| **Abdalla** | Project lead | Architecture, AI/ML, XAI, documentation, coordination |
| **Beyza** | Full-stack developer | TimescaleDB, FastAPI, React dashboard, UI/UX |
| **Omer** | Data engineer | Kafka, Spark, Docker, data simulation, performance testing |

**Supervisor:** Emrah Uysal, Dataseed YazÄ±lÄ±m Elektronik<br>
**Scientific advisor:** Prof. Dr. Ayben Karasu Uysal, YÄ±ldÄ±z Teknik Ãœniversitesi

---

## ğŸ¤ Contributing

The full guide is in [CONTRIBUTING.md](CONTRIBUTING.md). In short:

- Branch from `develop`. `main` and `develop` are both protected, and every change goes through a pull request.
- Work is tracked by task ID, `M<milestone>W<week>T<n>` (for example `M8W29T4`), which goes in the branch name and the commit message.
- Commit format: `type(scope): message`, for example `feat(kafka): add topic config for sensor stream`.
- Every PR needs at least one review before it merges into `develop`. `main` is updated at each milestone close.

---

## ğŸ“„ License

Released under the [MIT License](LICENSE).
