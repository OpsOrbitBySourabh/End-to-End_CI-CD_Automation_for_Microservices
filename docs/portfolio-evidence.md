# Portfolio evidence checklist

The repository includes an architecture diagram at [`architecture.svg`](./architecture.svg) and this checklist. Live Azure deployment screenshots are intentionally not fabricated; capture them after deploying to your own subscription and remove tenant IDs, subscription IDs, public IPs, names, emails, and all secret values before publishing.

Suggested screenshots (store redacted images in `docs/screenshots/`):

1. `01-architecture.png` — the architecture diagram, with a short note that PostgreSQL is a managed private service rather than a StatefulSet.
2. `02-terraform-plan.png` — reviewed `terraform plan` summary showing modules/resources, with account and resource identifiers redacted.
3. `03-aks-workloads.png` — Azure portal AKS Overview or `kubectl get deployments,pods,hpa -n shopping` showing the frontend and five APIs ready.
4. `04-acr-images.png` — ACR repositories/tags for the six immutable commit-SHA application images.
5. `05-private-postgres.png` — PostgreSQL networking page showing private VNet integration and public access disabled; never show credentials.
6. `06-keyvault-identity.png` — workload identity/service-account and Key Vault role-assignment configuration, with principal IDs and vault details redacted.
7. `07-pipeline.png` — Azure Pipelines successful validation, build, and deployment stages, including the source commit and environment approvals.
8. `08-storefront.png` — running shopping storefront with product cards.
9. `09-checkout.png` — successful order confirmation using synthetic customer details only.
10. `10-monitoring.png` — a redacted Prometheus/Grafana or Azure Monitor dashboard with pod health, restarts, API request rates, and PostgreSQL availability.

For terminal evidence, capture command output rather than entire terminal history. Avoid `kubectl get secret -o yaml`, Terraform state, `az keyvault secret show` output, connection strings, access tokens, and screenshots of `.env` files. Keep the originals private and only commit reviewed, redacted images. Do not add empty or synthetic screenshots as if they prove a cloud deployment.
