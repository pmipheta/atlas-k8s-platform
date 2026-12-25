# Observability — authentic UI screenshots

Captured on **2026-12-24 around 05:26 +07** from the live timed EKS environment using normal Google Chrome in headless mode at1600×1050. Chrome connected only to temporary localhost port-forwards. These are real screenshots of the deployed Prometheus v3.17.0 UI and Grafana13.4.1 UI; they are not mockups. Credentials are not visible in any image. All paid resources were destroyed after capturing them on 2026-12-24; Terraform destroy exited0 at05:38:49 +07 and independent inventory at05:39:00 +07 confirmed no paid resources remained.

## Prometheus → Targets

![Prometheus target health showing Atlas UP](evidence/observability/prometheus-target-atlas-up.png)

The Atlas ServiceMonitor scrape pool is first on the page: **1 / 1 up**, endpoint http://10.42.55.105:8080/metrics, state **UP**, last scrape within about24 seconds and duration4ms. Labels include namespace atlas, service atlas-atlas-incident-api, container atlas-incident-api, endpoint http, pod atlas-atlas-incident-api-75f6885665-xj826. The page also shows Grafana, CoreDNS and kubelet targets UP.

## Prometheus → Query

![Prometheus query atlas_build_info returns version 0.5.0](evidence/observability/prometheus-query-build-info.png)

Query atlas_build_info, table view, returns one series with value **1** and label version="0.5.0", job="atlas-atlas-incident-api", namespace="atlas". This is a real query against stored telemetry, proving the application metric reached Prometheus.

## Grafana → Atlas API Overview

![Grafana Atlas API Overview with real values](evidence/observability/grafana-atlas-overview.png)

Grafana13.4.1, Data source Prometheus, dashboard **Atlas API Overview**, Last1 hour, refresh30s. Live values during capture:

- API request rate **0.300 req/s**
- Open incidents **2**
- Incident updates **4**
- 5xx error ratio **No data**
- Error responses by route **No data**
- HTTP request-rate timeseries grouped by route/status, including successful GET/POST requests, 200 responses, a 400 response, 409 conflict responses and an unmatched404 from the real API test traffic
- Incident activity shows opened total **3**, accepted updates total **4**, currently open **2**

**Why "No data" on the error panels?** The screenshots were taken after real successful requests and controlled invalid-request checks, but no HTTP5xx responses were generated. A no-data error ratio is expected and must not be presented as zero errors measured from 5xx traffic. Those panels need real5xx traffic to demonstrate their plotted values.

Incident metrics are process-local in the application; these numbers came from the current API process after it started for this run. They are not a durable cluster-wide incident total.

## Grafana → Data sources

![Grafana data sources page showing Prometheus as default](evidence/observability/grafana-datasources.png)

The Connections → Data sources page shows **Prometheus**, type Prometheus, internal service URL, marked **default**. An Alertmanager datasource entry is also auto-configured by the chart, but Alertmanager is intentionally disabled in this profile; its presence is not evidence of notifications or a running Alertmanager.

## Tuning discovered during capture

The original Grafana limits of250m CPU /256Mi memory allowed the HTTP API health check to pass, but the browser UI remained on its loading shell for more than three minutes under software rendering. Raising Grafana to requests100m CPU/256Mi and limits1CPU/512Mi in tracked values allowed both the dashboard and data-sources pages to render. This was a real performance finding; the larger limits are committed. The other monitoring workloads already fit on four t4g.small workers. The pod was restarted during tuning and all four screenshots above were captured from the final healthy instance with no application error or policy exemption.

The raw PNG files are committed under docs/evidence/observability/ as durable portfolio evidence. Temporary ignored headless-browser output and the random Grafana admin Secret are not committed.
