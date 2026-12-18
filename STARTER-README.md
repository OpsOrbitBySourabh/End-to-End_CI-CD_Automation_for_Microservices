# Northstar: Azure AKS microservices blueprint

A step-by-step learning blueprint for a three-tier shopping application on Azure Kubernetes Service (AKS), with GitHub source control, Jenkins CI/CD, a private Azure Container Registry (ACR), managed PostgreSQL, Gateway API ingress, and Prometheus/Grafana monitoring.

> **Scope and implementation status:** This starter now contains a storefront and five independently deployed API services. It is a production-pattern learning project, **not a production-ready commerce system**: the APIs share a database and login, customer APIs have no authentication/authorization, and the notifications service persists requests but does not send messages or use a broker. The final section lists the important gaps to close before using real customer data or payments.

> **Before you start:** Azure resources cost money. This design uses private AKS, PostgreSQL, and Key Vault. Terraform, Kubernetes administration, and the deployment pipeline must run from a machine connected to the Azure virtual network (VNet), such as a configured self-hosted VM/agent or a connected VPN. A normal laptop or Microsoft-hosted pipeline agent cannot access these private endpoints by default. Plan private networking and review costs before applying Terraform.

## What you will build

![Northstar Azure architecture](./docs/architecture.svg)

```text
GitHub -> Jenkins on a private Azure VM/agent -> private ACR -> private AKS
Browser -- HTTPS --> AKS-managed Gateway API controller --> storefront
                                                        --> catalog-api
                                                        --> orders-api
                                                        --> customers-api       (internal)
                                                        --> inventory-api       (internal)
                                                        --> notifications-api   (internal)
AKS workload identity -> Key Vault CSI driver -> application secret file
Five backend services -> managed PostgreSQL (starter layout; see data-isolation note)
AKS -> Azure Monitor managed Prometheus -> Grafana dashboards
```

The three tiers are:

| Tier | Responsibility | Components |
|---|---|---|
| Presentation | Serve the web UI and accept HTTPS traffic | Browser, AKS-managed Gateway API ingress, Nginx storefront |
| Application | Own business capabilities and expose internal APIs | Catalog, orders, customers, inventory, and notifications APIs |
| Data | Persist application state and protect credentials | Azure Database for PostgreSQL Flexible Server, Azure Key Vault |

### The five backend microservices

| Service | Main responsibility | Example API routes | Current status |
|---|---|---|---|
| `catalog-api` | Product descriptions and catalog reads | `GET /api/catalog/products`, `GET /api/catalog/products/{id}` | Implemented |
| `orders-api` | Validate checkout requests and store orders | `POST /api/orders`, `GET /api/orders/{id}` | Implemented |
| `customers-api` | Customer profile reads and creation | `POST /api/customers`, `GET /api/customers/{id}` | Implemented; demo only, no authentication |
| `inventory-api` | Read stock and atomically reserve available quantity | `GET /api/inventory/{productId}`, `POST /api/inventory/reservations` | Implemented; seeded sample inventory |
| `notifications-api` | Persist notification requests for later processing | `POST /api/notifications`, `GET /api/notifications/{id}` | Implemented; no email/SMS delivery or queue worker |

The web frontend is a presentation component, not one of the five backend microservices. Only the catalog and orders routes are exposed through the public Gateway route; customers, inventory, and notifications are internal ClusterIP services. In a production implementation, services should own their data and identities, communicate through versioned contracts, and use an asynchronous broker such as Azure Service Bus for notification work. This starter uses a shared PostgreSQL database and login to keep the learning setup smaller; that is **not** the recommended production data-isolation model.

The application APIs use a restricted `shopapp` PostgreSQL account, not the database administrator. PostgreSQL is Azure Database for PostgreSQL Flexible Server, privately networked (not a pod). AKS workload identity reads the app password from Key Vault and mounts it into API containers. The password is not a Helm value or checked into Git. Public Gateway resources are disabled by default; configure DNS and TLS before enabling public access.

## Follow this order

1. Run the app locally with Docker Compose.
2. Prepare Azure access and a machine connected to the VNet.
3. Create protected Terraform state storage.
4. Configure Terraform, review its plan, and create the Azure foundation.
5. Create the PostgreSQL application login.
6. Push the repository to GitHub and configure Jenkins on a private, VNet-connected agent.
7. Deploy, verify, and capture portfolio evidence.
8. Destroy the demo resources when finished, if you no longer need them.

## 1. Run locally (no Azure resources)

Install and start Docker Desktop or Docker Engine with the Compose plugin. Open PowerShell in the project folder:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\azure-aks-microservices-blueprint'
Copy-Item .env.example .env
docker compose up --build
```

Open [http://localhost:8080](http://localhost:8080). The catalog seeds six sample products. Add a product and submit synthetic details to test an order. The database is a local Docker volume. The additional APIs are bound to loopback-only ports for local testing and are not exposed to your LAN:

```powershell
Invoke-RestMethod http://localhost:8001/readyz
Invoke-RestMethod http://localhost:8002/api/inventory/1
Invoke-RestMethod -Method Post `
  -Uri http://localhost:8002/api/inventory/reservations `
  -ContentType 'application/json' `
  -Body '{"product_id":1,"quantity":1}'
Invoke-RestMethod -Method Post `
  -Uri http://localhost:8003/api/notifications `
  -ContentType 'application/json' `
  -Body '{"order_id":1,"event_type":"order-created","channel":"email"}'
```

Customer profile endpoints are available at `http://localhost:8001/api/customers`; use synthetic data only. FastAPI exposes API request metrics at `/metrics`, for example `http://localhost:8002/metrics`.

**Success check:** storefront loads, products appear, and an order can be submitted. Keep the terminal running. In another PowerShell window, logs are available with:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\azure-aks-microservices-blueprint'
docker compose logs -f postgres catalog-api orders-api customers-api inventory-api notifications-api frontend
```

Stop with `Ctrl+C`. Restart with `docker compose up`. To stop and **delete local database data**, use `docker compose down -v`; omit `-v` to retain data. The `.env` password is local-only; never reuse it in Azure.

## 2. Prepare Azure

### 2.1 Install tools

Install Azure CLI, Terraform 1.7+, Docker, Helm 3, `kubectl`, `kubelogin`, `psql`, and Git. The private deployment agent needs Azure CLI, Docker, Helm, `kubectl`, and `kubelogin`. Verify installations with commands such as `az version`, `terraform version`, `docker --version`, `helm version`, `kubectl version --client`, and `psql --version`.

### 2.2 Sign in and choose a subscription

```powershell
az login
az account list --output table
az account set --subscription '<subscription-id-or-name>'
az account show --query '{subscription:name,id:id,tenant:tenantId}' --output table
```

Confirm the right subscription is selected. Check region support, quota, organizational policy, and current pricing. AKS nodes, PostgreSQL, ACR, monitoring, and networking can all incur charges. Set a budget alert and plan teardown before provisioning.

### 2.3 Plan for private network access

You need an operator/runner with route and DNS access to the project VNet. Terraform must reach the private Key Vault to save generated passwords. Jenkins uses a private agent connected to the VNet for both ACR push and private AKS deployment. If you do not yet have this connectivity, stop here and arrange it before Terraform deployment.

The Terraform identity needs rights to create the selected resources and required role assignments, plus access to Terraform state. Use least-privilege roles. Jenkins authenticates from its Azure VM agent with managed identity, not a long-lived client secret.

## 3. Create remote Terraform state storage

Terraform state contains infrastructure metadata and generated database passwords. Treat it as secret: never commit, email, or screenshot it. Create a dedicated Storage account and blob container before `terraform init`; limit access, use Entra authentication, enable blob versioning and soft delete, and restrict network access to approved operators/runners.

The sample commands create a separate resource group and Storage account and may incur a small charge. Change the sample names first; the Storage account name must be globally unique, lowercase, and 3-24 characters.

```powershell
$location = 'eastus2'
$stateResourceGroup = 'rg-northstar-tfstate'
$stateStorageAccount = 'stnorthstar123456' # Replace with a unique name
$stateContainer = 'tfstate'

az group create --name $stateResourceGroup --location $location
az storage account create `
  --name $stateStorageAccount `
  --resource-group $stateResourceGroup `
  --location $location `
  --sku Standard_LRS `
  --kind StorageV2 `
  --https-only true `
  --min-tls-version TLS1_2 `
  --allow-blob-public-access false `
  --allow-shared-key-access false

az storage account blob-service-properties update `
  --account-name $stateStorageAccount `
  --resource-group $stateResourceGroup `
  --enable-versioning true `
  --enable-delete-retention true `
  --delete-retention-days 30

az storage container create `
  --name $stateContainer `
  --account-name $stateStorageAccount `
  --auth-mode login
```

Grant the Terraform identity **Storage Blob Data Contributor** access to the state data at the narrowest scope allowed by your policy. The identity running `terraform init` must be able to reach the blob endpoint. Do not make the container public or share account keys. If authorization fails, ask your Azure administrator to grant the required scoped role.

For example, an administrator can assign the role on the state Storage account (replace the placeholder with the Terraform operator's object ID):

```powershell
$stateAccountId = az storage account show --resource-group $stateResourceGroup --name $stateStorageAccount --query id --output tsv
az role assignment create --assignee-object-id '<terraform-operator-object-id>' --role 'Storage Blob Data Contributor' --scope $stateAccountId
```

## 4. Configure Terraform and provision Azure

### 4.1 Copy and edit the samples

```powershell
Set-Location 'C:\Users\hp\Documents\Project\azure-aks-microservices-blueprint\infra\terraform'
Copy-Item terraform.tfvars.example terraform.tfvars
Copy-Item backend.hcl.example backend.hcl
```

Edit `terraform.tfvars`: replace the subscription ID and choose a short name prefix and supported region. Learning defaults are not a promise of availability or low cost. Keep `pipeline_identity_object_id` empty until the Jenkins agent managed identity exists.

Edit `backend.hcl`: set the state Storage resource group, account, and container from Step 3. The `key` is the state file path; use a separate key per environment. Keep `terraform.tfvars`, `backend.hcl`, state, and plan files private and untracked.

### 4.2 Initialize and validate (does not create the app resources)

From `infra/terraform`:

```powershell
terraform init -backend-config=backend.hcl
terraform fmt -recursive
terraform validate
```

### 4.3 Preview, inspect, then apply

```powershell
terraform plan -out=tfplan
terraform show tfplan
```

Read the plan. Confirm subscription, region, names, private networking, node count, and database size. The plan file can contain sensitive data. If the plan is expected and you accept the cost, create resources:

```powershell
terraform apply tfplan
terraform output
```

This can take several minutes and starts billable resources. Terraform creates the VNet/subnets, private AKS, ACR, Azure Monitor resources, private Key Vault, and private Azure Database for PostgreSQL Flexible Server. It generates admin and app database passwords and stores them in Key Vault.

Record these output values securely: resource group, AKS name, ACR name/login server, Key Vault name/ID, PostgreSQL FQDN/database/admin login, and shopping workload identity client ID. Retrieve individual outputs, for example:

```powershell
terraform output -raw resource_group_name
terraform output -raw aks_name
terraform output -raw acr_name
terraform output -raw acr_private_endpoint_ip
terraform output -raw postgres_fqdn
terraform output -raw key_vault_name
terraform output -raw shopping_workload_identity_client_id
az account show --query tenantId --output tsv
```

### 4.4 Infrastructure included

- **Network:** VNet, AKS subnet, PostgreSQL delegated subnet, private-endpoint subnet.
- **AKS:** private API, managed identity, Azure RBAC, OIDC/workload identity, Key Vault CSI provider, autoscaling system pool, and ACR image pull.
- **ACR:** Premium container registry with its admin account disabled, public network access disabled, and a private endpoint/DNS zone. Premium/private endpoint pricing is higher than a public Standard registry; check current regional pricing before applying.
- **PostgreSQL:** managed Flexible Server, private DNS/networking, database, and generated Key Vault credentials.
- **Monitoring:** Log Analytics and Azure Monitor workspace.
- **Key Vault:** RBAC-enabled vault, private endpoint, and private DNS.

These are learning defaults, not production sizing advice. Production needs deliberate availability, backup/restore tests, capacity, alerting, SLOs, and operational ownership.

## 5. Create the PostgreSQL application login

The database administrator must create the separate `shopapp` login used by the APIs. Run this one-time setup on a private-network-connected operator machine. Do not run the app as the database administrator.

### 5.1 Grant temporary operator access to the two secrets

Use the Key Vault ID and your operator's object ID. Grant `Key Vault Secrets User` at the two secret scopes, rather than the whole vault:

```powershell
$vaultId = terraform output -raw key_vault_id
$operatorObjectId = '<your-user-or-service-principal-object-id>'
az role assignment create --role 'Key Vault Secrets User' --assignee-object-id $operatorObjectId --scope "$vaultId/secrets/postgres-admin-password"
az role assignment create --role 'Key Vault Secrets User' --assignee-object-id $operatorObjectId --scope "$vaultId/secrets/postgres-app-password"
```

If you are not in the Terraform directory, replace the `$vaultId` command with the full Key Vault resource ID. Role changes may take a few minutes to propagate. Terraform's identity also needs permission to write the generated secrets.

### 5.2 Run the bootstrap script

From the repository root, use your actual output values:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\azure-aks-microservices-blueprint'
./scripts/bootstrap-postgres-role.ps1 `
  -KeyVaultName '<key-vault-name>' `
  -PostgresFqdn '<postgres-fqdn>' `
  -PostgresAdminUser '<postgres-admin-login>'
```

The helper retrieves the admin password from Key Vault and prompts for the app password without printing it. Confirm the script finishes successfully. The entered app password must match the Key Vault `postgres-app-password`. The Linux helper is [scripts/bootstrap-postgres-role.sh](./scripts/bootstrap-postgres-role.sh). Remove temporary operator secret access when appropriate; keep admin access limited to approved operators.

## 6. Configure GitHub and Jenkins

The primary CI/CD example is [Jenkinsfile](./Jenkinsfile). Pull requests run validation and scanning; only protected `main` builds the five API images plus the frontend, tags them with the immutable Git commit SHA, pushes them to private ACR, and deploys to development from a private agent. The repository also contains [azure-pipelines.yml](./azure-pipelines.yml) as an older Azure DevOps example; it is not the primary path in this guide.

### 6.1 Push the source to GitHub

Create a private GitHub repository, then from the repository root:

```powershell
git init
git add .
git commit -m "Add AKS microservices blueprint"
git branch -M main
git remote add origin https://github.com/<your-account>/<your-repository>.git
git push -u origin main
```

If Git is already initialized, check `git status` and configure only the `origin` remote and branch as needed. Do not add `.env`, Terraform state, Terraform plan files, kubeconfig files, or credentials. Protect `main`: require pull requests, successful checks, and at least one reviewer for production changes.

### 6.2 Prepare a private Jenkins agent

1. Run the Jenkins controller separately from build agents. Do not run builds on the controller executor.
2. Use a dedicated Linux Azure VM/agent with private VNet routing and DNS access to AKS, Key Vault, and PostgreSQL where needed. Keep it in a separate subnet and restrict inbound access.
3. Install Docker Engine, Azure CLI, Helm 3, `kubectl`, `kubelogin`, Git, and Trivy on the agent. Pin and periodically update these tools.
4. Assign a **user-assigned managed identity** to the agent VM. Give it only the ACR push and AKS deployment roles needed for this environment. Do not use a client secret or ACR admin password.
5. From the agent, verify that it can resolve the private AKS API and Key Vault endpoint and can reach the private ACR endpoint. A generic cloud-hosted agent normally cannot reach these private endpoints.
6. In Jenkins, install the Pipeline and GitHub integration plugins. Add a GitHub App or another least-privilege GitHub credential for checkout and a webhook secret; keep both in Jenkins Credentials, never in the Jenkinsfile.
7. Configure a multibranch Pipeline to read this repository's `Jenkinsfile`, then configure a GitHub webhook to notify Jenkins. Use the `main` branch as the deployment branch.

### 6.3 Configure Jenkins values and Azure RBAC

Set these non-secret values in the Jenkins folder/job configuration:

| Variable | Value source |
|---|---|
| `AZURE_SUBSCRIPTION_ID` | Subscription selected for the demo |
| `AZURE_CLIENT_ID` | Client ID of the user-assigned identity attached to the agent VM |
| `ACR_NAME`, `ACR_LOGIN_SERVER` | Terraform outputs `acr_name`, `acr_login_server` |
| `AKS_RESOURCE_GROUP`, `AKS_NAME` | Terraform outputs for the AKS cluster |
| `K8S_NAMESPACE` | `shopping` |
| `POSTGRES_FQDN` | Terraform output `postgres_fqdn` |
| `KEY_VAULT_NAME`, `TENANT_ID` | Terraform output and `az account show --query tenantId --output tsv` |
| `WORKLOAD_IDENTITY_CLIENT_ID` | Terraform output `shopping_workload_identity_client_id` |
| `GATEWAY_ENABLED` | Optional; defaults to `false`. Set to `true` only after Gateway API, DNS, and TLS are configured |
| `GATEWAY_HOST`, `GATEWAY_TLS_SECRET_NAME` | Required only when `GATEWAY_ENABLED=true`; use a controlled DNS name and a pre-created TLS Secret in `shopping` |

Use the identity's **principal/object ID** for `pipeline_identity_object_id` in `infra/terraform/terraform.tfvars`. From `infra/terraform`, run `terraform plan`, review the role assignments, then apply the reviewed plan. This grants the narrowly scoped ACR push and AKS deployment roles in the sample. Confirm the Kubernetes RBAC role is suitable for your organization's policy; do not grant Owner or Contributor at subscription scope just to make the pipeline pass.

On the Jenkins agent, test managed identity login before enabling the job:

```bash
az login --identity --client-id "$AZURE_CLIENT_ID"
az account set --subscription "$AZURE_SUBSCRIPTION_ID"
az acr login --name "$ACR_NAME"
az aks get-credentials --resource-group "$AKS_RESOURCE_GROUP" --name "$AKS_NAME" --overwrite-existing
kubelogin convert-kubeconfig -l azurecli
kubectl get nodes
```

The machine must be connected to the private VNet. The managed identity client ID is not a secret, but it should be managed as deployment configuration rather than hard-coded in a shared pipeline.

### 6.4 Connect to AKS and prepare the namespace

From a VNet-connected admin machine:

```powershell
az aks get-credentials --resource-group '<aks-resource-group>' --name '<aks-name>' --overwrite-existing
kubelogin convert-kubeconfig -l azurecli
kubectl get nodes
```

Create the namespace from the repository root:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\azure-aks-microservices-blueprint'
./scripts/bootstrap-namespace.ps1 -Namespace shopping
kubectl get namespace shopping --show-labels
```

The helper applies the security labels expected by the chart. If access fails, check private connectivity/DNS, Azure RBAC, and `kubelogin` before running Jenkins.

## 7. Deploy and verify

### 7.1 Run and verify the Jenkins pipeline

Run the Jenkins multibranch pipeline from `main`. Review the build log and verify that the image tags are the current Git commit SHA. On a private admin machine:

```powershell
kubectl get deployments,pods,services,hpa,pdb -n shopping -o wide
kubectl rollout status deployment/frontend -n shopping
kubectl rollout status deployment/catalog-api -n shopping
kubectl rollout status deployment/orders-api -n shopping
kubectl rollout status deployment/customers-api -n shopping
kubectl rollout status deployment/inventory-api -n shopping
kubectl rollout status deployment/notifications-api -n shopping
kubectl get pods -n shopping -L app.kubernetes.io/component
helm status northstar -n shopping
```

The pipeline deploys the current chart to namespace `shopping` with Helm release `northstar`. The DB password is mounted from Key Vault; it is not passed to Helm.

The success check is six Ready Deployments (five APIs and the storefront). Run from a connected machine:

### 7.2 Open the private storefront

The chart does not expose a public endpoint by default. Start a temporary tunnel on the connected machine:

```powershell
kubectl port-forward service/frontend 8080:80 -n shopping
```

Open [http://localhost:8080](http://localhost:8080) while the command runs; stop it with `Ctrl+C`. This is an operator test, not a public endpoint.

### 7.3 Optional public HTTPS

Only proceed after private testing. You need a supported AKS Application Routing/Gateway API implementation, a DNS name you control, and an approved TLS certificate. Follow current [AKS Application Routing Gateway API guidance](https://learn.microsoft.com/azure/aks/app-routing-migration), run the feature helper if appropriate, and verify the Gateway class. Create the TLS Secret in namespace `shopping`, then set Jenkins `GATEWAY_ENABLED=true`, `GATEWAY_HOST`, and `GATEWAY_TLS_SECRET_NAME`. The pipeline enables TLS termination only when explicitly requested and requires the hostname and secret name. Do not publish a plain-HTTP production endpoint.

## 8. Enable ingress and monitoring

### 8.1 Gateway API ingress controller

This starter uses the AKS-managed Application Routing add-on with its Istio-based Gateway API implementation. This is the ingress/controller layer, but it uses the Kubernetes Gateway API (`Gateway` and `HTTPRoute`) rather than the older `Ingress` resource. The chart keeps the Gateway disabled by default; do not expose the app until DNS, TLS, access controls, and an operational owner are ready.

From a VNet-connected administration host, enable the cluster features:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\azure-aks-microservices-blueprint\infra\terraform'
$monitorWorkspaceId = terraform output -raw azure_monitor_workspace_id
$resourceGroup = terraform output -raw resource_group_name
$aksName = terraform output -raw aks_name
Set-Location 'C:\Users\hp\Documents\Project\azure-aks-microservices-blueprint'
./scripts/enable-aks-features.ps1 `
  -ResourceGroup $resourceGroup `
  -ClusterName $aksName `
  -AzureMonitorWorkspaceId $monitorWorkspaceId
kubectl get gatewayclass
```

Confirm the controller's `GatewayClass` is available. Set DNS to the Gateway's external address, provision a TLS certificate through your organization's approved certificate process, then update the chart's `gateway.hostname`, `gateway.tls.enabled`, and `gateway.tls.secretName` values. Review rendered YAML with `helm template` before release. For internet-facing production, place an approved WAF/edge control in front of the cluster; private AKS control-plane access alone does not make the application endpoint private.

### 8.2 Prometheus and Grafana

The Terraform foundation creates an Azure Monitor workspace, and `scripts/enable-aks-features.ps1` enables Azure Monitor managed Prometheus. For an Azure-managed deployment:

1. In Azure Portal, open the Azure Monitor workspace and confirm metrics are arriving from AKS.
2. Create or select an Azure Managed Grafana instance in the same operational environment.
3. Add the Azure Monitor workspace as a Prometheus data source and grant Grafana's managed identity only the required Monitoring Reader access.
4. Import reviewed AKS/Kubernetes dashboards, then add service-specific dashboards and alert rules. Restrict Grafana access using Entra ID and network controls; do not expose it publicly without an explicit security review.

For a disposable learning cluster only, an in-cluster Prometheus/Grafana stack can be installed instead. Do not enable both managed and in-cluster collection without deciding which one is authoritative; duplicate collection adds cost and operational complexity. Keep Grafana internal and use a temporary port-forward:

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
helm upgrade --install observability prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  --set grafana.service.type=ClusterIP \
  --set prometheus.service.type=ClusterIP \
  --set prometheus.prometheusSpec.retention=7d
kubectl --namespace monitoring port-forward service/observability-grafana 3000:80
```

Open `http://localhost:3000` only from the machine running the port-forward. The chart's default admin password is stored in a Kubernetes Secret; retrieve it only in your private terminal and never paste it into tickets or screenshots. This installs a third-party chart; review its version, values, permissions, storage, resource requests, retention, upgrades, and backup requirements before using it outside a disposable lab. The API services expose `/metrics`, and their Pods include Prometheus scrape annotations; confirm your selected Prometheus setup honors those annotations before relying on request/latency dashboards. These Bash commands can run on the Jenkins Linux agent or another connected Linux/WSL terminal.

### 8.3 Troubleshooting

Use [docs/troubleshooting.md](./docs/troubleshooting.md). Useful commands:

```powershell
kubectl get events -n shopping --sort-by=.lastTimestamp
kubectl describe pods -n shopping
kubectl logs deployment/catalog-api -n shopping --all-containers --tail=100
kubectl logs deployment/orders-api -n shopping --all-containers --tail=100
helm status northstar -n shopping
```

Common causes: private AKS connection failures usually mean the deploy agent is not VNet-connected; image-pull failures mean check the ACR image/tag and AKS pull identity; database readiness failures mean check private DNS/routing, TLS, `shopapp`, and the Key Vault app password; secret-mount failures mean check CSI, workload identity, service-account federation, Key Vault scope, and pod events. Do not enable public access to work around private DNS or RBAC errors.

Use Azure Monitor/Container Insights for cluster and container logs and Azure Monitor workspace for managed Prometheus metrics. Define alerts and retention intentionally; do not send real customer data to this demo.

## 9. Portfolio evidence

See the [architecture diagram](./docs/architecture.svg), [screenshot checklist](./docs/portfolio-evidence.md), and [troubleshooting guide](./docs/troubleshooting.md). After deploying, capture genuine screenshots of the storefront, pipeline, AKS workloads, ACR images, PostgreSQL private networking, Key Vault/workload identity, and monitoring. Redact subscription/tenant IDs, internal hostnames/IPs, user details, tokens, and secret values. No live deployment or Azure screenshots are included in this repository.

## Security and demo limitations

- AKS API, PostgreSQL, and Key Vault are private; PostgreSQL public networking is disabled.
- ACR admin credentials are disabled; AKS pulls images using managed identity.
- Use the Jenkins agent's managed identity and AKS workload identity; do not check in a service-principal secret.
- Terraform state contains sensitive metadata and generated passwords and must be protected.
- Containers run non-root with restrictive filesystem/capability settings, probes, resource requests/limits, autoscaling, and disruption budgets.
- This is not production commerce: no user authentication, authorization, payments, anti-fraud, rate limiting, WAF, controlled schema migrations, formal SLOs, or tested disaster recovery. Do not process real customer data or payments.
- APIs share the `shopapp` role and the sample auto-creates tables. Production should use service-specific database roles/databases, migration jobs, and narrower runtime permissions.
- Inventory reservation is a demo endpoint and is not part of the order checkout transaction; production needs idempotency, compensation/saga handling, and concurrency/load testing.
- The notification API only records a request. Production needs an authenticated event flow, durable broker such as Azure Service Bus, retries/dead-letter handling, provider integration, and delivery observability.
- Customer and notification endpoints have no authentication/authorization and must remain internal until protected by an approved identity-aware API gateway and application-level access controls.
- The Jenkins pipeline targets development. Production needs a separate environment, protected approvals, staged promotion of the same image digest, image signing/provenance, and verified rollback procedures.
- The Helm chart does not yet include Kubernetes NetworkPolicy resources; add and validate default-deny policies and explicit service-to-service paths before production.
- The provided Terraform values are learning defaults: production requires a reviewed zone-redundant design, separate user and system node pools, capacity/quota planning, private egress strategy, WAF, backup/restore drills, SLOs, alert ownership, and a tested disaster-recovery plan.

## Tear down Azure resources

Terraform destroy deletes the deployed resources and database contents. Save needed portfolio evidence first. Verify the directory, subscription, Terraform workspace, state, and environment before continuing. From `infra/terraform`, preview the deletion:

```powershell
terraform plan -destroy -out=tf-destroy.tfplan
terraform show tf-destroy.tfplan
```

Only if the plan targets the intended demo resources, run:

```powershell
terraform apply tf-destroy.tfplan
```

Key Vault purge protection may leave a soft-deleted vault and prevent immediate name reuse. Keep the state backend until destroy completes and resources are confirmed gone. Do not delete a shared state account/container as part of this demo.

## Repository map

```text
apps/
  catalog-api/                  Product listing and catalog API
  orders-api/                   Checkout and order retrieval API
  customers-api/                Customer profile demo API
  inventory-api/                Stock and reservation demo API
  notifications-api/            Persisted notification request demo API
  frontend/                     Storefront served by Nginx
deploy/helm/microservices/      Kubernetes deployments, services, and policies
infra/terraform/                Azure infrastructure and reusable modules
scripts/                        Local, namespace, feature, and database helpers
docs/architecture.svg           Architecture diagram
docs/troubleshooting.md          Operations and triage guide
docs/portfolio-evidence.md       Screenshot and redaction checklist
Jenkinsfile                     Jenkins build and deployment pipeline (primary guide)
azure-pipelines.yml             Legacy Azure DevOps alternative
docker-compose.yml              Local application stack
```
555555555555555555555556666666666666666666666666222222222