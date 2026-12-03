# GB operator licence pipeline

Gets the Great Britain goods and PSV operator licence records (DVSA / Traffic Commissioners,
[data.gov.uk](https://www.data.gov.uk/dataset/2a67d1ee-8f1b-43a3-8bc6-e8772d162a3c/traffic-commissioners-goods-and-public-service-vehicle-operator-licence-records))
into a database, as an indicator of the GB truck market for Refuels.

```
8 regional CSVs (weekly)          Python pipeline (Docker)                     PostgreSQL
data.gov.uk / DVSA  ──────▶  EXTRACT ─▶ TRANSFORM ─▶ LOAD  ──────▶  licence_records
                             new release?  validate    1 transaction       file_releases
                             (ETag/hash)   + clean     per region
```

## Results

| | Value |
|---|---|
| Rows in database (`licence_records`) | **179,920** |
| Total Heavy Goods Vehicles **specified**, valid licences only | **378,763** |
| Run date | 3 December 2026 (GitHub Actions, "Ingest operator licences" #1) |

Sanity check: 179,920 rows but only 69,038 distinct licences (one row per director/partner).
Without de-duplication the sum would be 8,946,345, far more than the ~534,000 licensed HGVs in the UK,
so de-duplicating by licence is required. 63,999 licences are goods (`O`), 5,039 are PSV (`P`).
Statuses in the export: valid 178,857 rows, curtailed 1,050, suspended 13 (only `lsts_valid` counted).

How the HGV total is calculated (`pipeline/report.py`):

1. **One row per licence first.** The CSV has one row per director/partner, so the same licence
   appears several times. Summing raw rows would count the same vehicles several times
   (the report also prints this "naive" sum to show the difference).
2. **Goods licences only:** licence numbers starting with `O` are goods vehicle (HGV) licences;
   `P` are PSV (bus/coach) licences.
3. **Valid only:** `LicenceStatus = 'lsts_valid'` (configurable with `VALID_STATUSES`).
4. Sum of `VehiclesSpecified` (vehicles actually specified on the licence, not the maximum authorised).

## Run it

```bash
cp .env.example .env            # set POSTGRES_PASSWORD
docker compose up --build       # starts PostgreSQL and runs the pipeline; prints the report
```

Without Docker: `pip install -r requirements.txt` then `python -m pipeline.main`
(defaults to a local SQLite file). Tests: `pip install -r requirements-dev.txt && pytest`.

## Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///operator_licences.db` | **Secret.** SQLAlchemy connection string |
| `ALERT_WEBHOOK_URL` | empty | **Secret.** Teams/Slack webhook for failure alerts |
| `SOURCE_URLS` | the 8 regional CSVs | Comma-separated list |
| `VALID_STATUSES` | `lsts_valid` | Which statuses count as valid/active |
| `GOODS_LICENCE_PREFIX` | `O` | Prefix of goods (HGV) licences |
| `MAX_ROW_DROP_PCT` | `20` | Refuse a release that lost more than this % of rows |
| `HTTP_TIMEOUT` | `120` | Seconds |
| `FORCE_RELOAD` | `false` | Reload even if the file did not change |

## How it works

- **Extract** (`extract.py`): downloads each regional CSV.
- **Transform** (`transform.py`): checks the columns are the expected 16 (schema), the file is not empty,
  every row has a licence number, and vehicle counts are numbers ≥ 0. Then cleans and types the data.
- **Load** (`load.py`): for each region, **delete that region's rows and insert the new ones in one
  transaction**. Each file is a full snapshot, so this is idempotent: re-running gives the same result, and a
  failure half-way leaves the previous data untouched.

## New release identification

The files keep the same URL and are overwritten weekly, so a release is detected by **content**:

1. `HEAD` request: if the `ETag` equals the one stored for the last load → skip (no download).
2. Otherwise download and compute a **SHA-256 hash**; same hash as last time → skip.
3. Different → new release: validate, load, and record it in `file_releases`
   (file, hash, ETag, Last-Modified, row count, time). This table is also the audit trail of releases.

## Fails loudly: how and when

The run exits with **code 1** (so cron / GitHub Actions / Azure marks it as failed, and GitHub emails the
owner) and sends an alert to `ALERT_WEBHOOK_URL` when:

- the site is down or returns an HTTP error, or a download is empty
- the CSV schema changed (missing columns)
- the file has no rows, or rows without a licence number, or invalid/negative vehicle counts
- a new release has **> 20 % fewer rows** than the previous one (probably a broken export) → not loaded
- the database is unreachable

One failing region does not stop the others, but the run as a whole still fails. Bad data is never loaded.

## Scheduling

The source updates **weekly**, but we check **daily** (`.github/workflows/ingest.yml`, cron `17 6 * * *`):
unchanged files are skipped cheaply, so a new release is picked up within a day.
In production at Refuels I would run the same Docker image as an **Azure Container Apps Job** with a cron
schedule (or Azure Data Factory / Airflow if many pipelines need orchestration).

## Secrets

- **Never in the code or in Git.** Config comes from environment variables; `.env` is in `.gitignore`;
  `.env.example` documents the variables without values.
- **Locally:** `.env` file.
- **GitHub Actions:** repository/environment **secrets** (`DATABASE_URL`, `ALERT_WEBHOOK_URL`), masked in logs.
- **Azure production:** secrets in **Azure Key Vault**; the container job uses a **Managed Identity** to read
  them (no password stored anywhere). GitHub logs in to Azure with **OIDC**, without a stored client secret.
- Least privilege: the pipeline's database user can only write to its own tables. Rotate secrets regularly.

## Moving to Snowflake

The code uses SQLAlchemy, so the first step is configuration only:

```
pip install snowflake-sqlalchemy
DATABASE_URL=snowflake://<user>@<account>/<database>/<schema>?warehouse=<wh>&role=<role>
```

For better performance and Snowflake best practice I would then:

1. Write each validated CSV to a **stage** (internal stage, or Azure Blob Storage as an external stage).
2. Load with **`COPY INTO`** a `raw` table (fast bulk load, keeps a load history).
3. Replace the region snapshot with a `MERGE` or delete+insert in one transaction, as today.
4. Use **key-pair authentication** for the service user (key in Key Vault), a small warehouse with
   **auto-suspend** for cost, and a role with access only to this schema.

## CI (GitHub Actions)

`ci.yml` on every push and pull request: **lint (ruff) → unit tests (pytest) → Docker build** tagged with the
commit SHA. Next step for CD: push the image to Azure Container Registry and deploy the job with Bicep.

## Next steps

- Persist the database on Azure (Azure Database for PostgreSQL) and push the image to ACR.
- Keep history of releases (slowly changing data) to see the market evolve week by week.
- Data-freshness alert if no new release arrives for more than 10 days.
