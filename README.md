# DE04 — HealthTech Analytics

## Project overview

An AmaliTech Data Engineering engagement to design,
implement and evaluate a PostgreSQL reporting layer
for HealthTech Analytics.

## Business context

The clinical database is designed for recording patient
care, but analytical reporting interferes with clinical
operations.

The reporting layer must support leadership decisions
without modifying the clinical source system.

## Business questions

1. Monthly encounter volumes and distinct patients
   by specialty and visit type.
2. Common diagnosis and procedure combinations.
3. Thirty-day patient readmission rates by specialty.
4. Monthly revenue by specialty.

## Constraints

- PostgreSQL 16.15.
- One CPU.
- 1 GB container memory.
- shared_buffers = 128MB.
- No new infrastructure or products.
- Clinical source remains untouched.
- Provider department history must be tracked.
- Performance claims must be supported by measurements.
- Database passwords must remain in an ignored .env file.

## Development environment

- Windows with Ubuntu WSL2.
- Visual Studio Code.
- Docker Desktop.
- Docker Engine 29.9.3.
- Docker Compose v5.7.0.
- Python 3.14.4.

## Project organization

- M04_Resources/ — original, untouched lab resources.
- sql/ — analytical and reporting SQL.
- decisions/ — architecture decision records.
- docs/ — final assessed documents.
- diagrams/ — entity relationship diagrams.
- evidence/ — measurements and verification results.
- scripts/ — supporting scripts.
- generated/ — scaled datasets.
- docker-compose.yml — local database configuration.
- .env.example — environment variable template.
- .env — private database credentials.

## Setup

### Prerequisites

- Docker Desktop or Docker Engine with Compose.
- Original HealthTech resources in M04_Resources/.

### Start the database

Copy .env.example to .env and configure a local password.

    docker compose config --quiet
    docker compose up -d
    docker compose ps

The PostgreSQL service must report healthy.

### Verified server environment

| Setting | Value |
|---|---|
| PostgreSQL | 16.15 |
| CPU | 1 |
| Memory | 1 GiB |
| Shared buffers | 128MB |
| Host port | 5436 |

## Documentation

Final assessed documentation will be added as the project progresses.

## Project status

PostgreSQL environment verified. Clinical data loaded successfully.

Database measurements and design decisions have not
yet been validated.

### Initialize the local clinical extract

Run these commands from the project root:

    docker compose exec -T db psql -X -v ON_ERROR_STOP=1 -U healthtech -d healthtech -f /lab/schema.sql

    docker compose exec -T db psql -X -v ON_ERROR_STOP=1 -U healthtech -d healthtech -f /lab/load.sql

Warning: schema.sql resets the clinical schema.
Only execute it against the disposable local lab database.

### Verify the initial data load

| Table | Measured rows |
|---|---:|
| Specialties | 12 |
| Departments | 33 |
| Providers | 318 |
| Patients | 40,520 |
| Encounters | 138,688 |
| Diagnoses | 255,612 |
| Procedures | 126,377 |
| Billing | 136,612 |
| Total | 698,172 |

These counts represent the original supplied clinical
extract before scaling.
