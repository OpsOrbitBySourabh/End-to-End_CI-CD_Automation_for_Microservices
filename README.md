# End-to-End CI/CD Automation for Microservices Using Azure DevOps, Docker, AKS and Helm

This hands-on lab shows how to move a small microservices application from source control into Azure Kubernetes Service (AKS). Azure Repos (or GitHub) stores the code; Azure Pipelines validates and tests it, builds Docker images, pushes those images to Azure Container Registry (ACR), and deploys them to AKS with Helm. Workloads access database credentials through Azure Key Vault and AKS Workload Identity.

> **Cost and safety:** Azure resources in this lab can incur significant charges, especially private AKS, Premium ACR, PostgreSQL, private endpoints, and monitoring. Check current pricing, region availability, and quota before provisioning. Use synthetic data and a disposable subscription. Never commit passwords, `.env`, Terraform state, plan files, kubeconfig files, or secret output. Follow the teardown section when finished.

## What you will build

```text
Azure Repos / GitHub
        |
        v
Azure Pipelines
  1. Pull-request validation, tests, and Helm lint
  2. Build six Docker images and push commit-SHA tags to ACR
  3. Deploy to Development
  4. Deploy the same image tag to QA after approval
  5. Deploy the same image tag to Production after approval
        |
        v
AKS + Helm -- Workload Identity / Key Vault CSI -- PostgreSQL
```

### Application components

| Component | Purpose |
|---|---|
| `catalog-api` | Product listing and product lookup |
| `orders-api` | Submit and retrieve demo orders |
| `customers-api` | Demo customer profile endpoints |
| `inventory-api` | Read stock and reserve sample inventory |
| `notifications-api` | Record a demo notification request |
| `frontend` | Nginx storefront that calls the APIs |

This is a learning application, not a production commerce system. It has no customer authentication, payment processing, or actual email/SMS delivery. The APIs use a shared database for simplicity. Do not use real customer data.

The backend services now follow the same `src/` convention as the frontend:

```text
apps/
  catalog-api/
    src/
      __init__.py
      main.py
    tests/
      test_api.py
    Dockerfile
    requirements.txt
  orders-api/          # same src/, tests/, Dockerfile, requirements.txt layout
  customers-api/
  inventory-api/
  notifications-api/
  frontend/
    src/
      app.js
      index.html
      styles.css
    Dockerfile
    nginx.conf
```

Each API container starts `src.main:app`; tests run from that service's directory and import from `src`.

## Project files

| Path | Purpose |
|---|---|
| `apps/` | Five FastAPI services organized with `src/` and `tests/`, plus the Nginx frontend with its `src/` assets |
| `azure-pipelines.yml` | PR validation, image build/push, and environment promotion stages |
| `pipelines/deploy-stage.yml` | Reusable Helm deployment stage template |
| `deploy/helm/microservices/` | Kubernetes Deployments, Services, probes, autoscaling, and Key Vault CSI configuration |
| `infra/terraform/` | Private AKS, ACR, Key Vault, PostgreSQL, networking, and identities |
| `scripts/` | Local run, namespace, AKS feature, and PostgreSQL setup helpers |
| `docker-compose.yml` | Local development stack; does not create Azure resources |

This is the project's single README guide. The delivery workflow is defined in Azure Pipelines.

## 1. Install the tools

Run these commands in Windows PowerShell. Install and start Docker Desktop before building containers:

```powershell
winget install --id Git.Git --exact
winget install --id Microsoft.AzureCLI --exact
winget install --id Docker.DockerDesktop --exact
winget install --id Helm.Helm --exact
winget install --id Kubernetes.kubectl --exact
winget install --id Hashicorp.Terraform
```

Restart PowerShell and verify:

```powershell
git --version
az version
docker version
helm version
kubectl version --client
terraform version
```

You will also need:

- An Azure subscription and permission to create the resources and required role assignments.
- An Azure DevOps organization and permission to create a project, service connection, agent pool, pipeline, variable groups, and environments.
- A Linux self-hosted Azure Pipelines agent connected to the Azure VNet. The AKS API, ACR, Key Vault, and PostgreSQL in this lab are private. Microsoft-hosted agents cannot reach those endpoints by default.
- `kubelogin`, `psql`, and Docker Engine on the private agent or your connected Linux administration host.

## 2. Create the Azure DevOps project and add the source

1. In Azure DevOps, create a project named `microservices-aks-cicd`.
2. Select **Repos → Files → Initialize**. Copy the HTTPS clone URL for the new repository.
3. Clone the Azure Repos repository into a sibling folder named `microservices-aks-cicd` under `C:\Users\hp\Documents\Project`. Keep it beside `azure-devops-aks-microservices-cicd-lab`, not inside the lab folder. `git clone` creates this folder for you. Then copy the lab files into the clone:

```powershell
Set-Location 'C:\Users\hp\Documents\Project'
$lab = Join-Path (Get-Location).Path 'azure-devops-aks-microservices-cicd-lab'
$repo = Join-Path (Get-Location).Path 'microservices-aks-cicd'
git clone '<HTTPS clone URL>' $repo
Get-ChildItem -LiteralPath $lab -Force |
  Where-Object { $_.Name -ne '.git' } |
  Copy-Item -Destination $repo -Recurse -Force
Set-Location $repo
```

If the repository is already cloned, skip the `git clone` line and set `$repo` to that clone's path. Do not copy a `.git` folder into another Git repository.

Confirm the pipeline and source are present, and that no local secrets or Terraform state were copied:

```powershell
Test-Path '.\azure-pipelines.yml'
Get-ChildItem '.\apps' -Directory
Get-ChildItem '.\infra\terraform' -Recurse -File |
  Where-Object { $_.Name -match 'tfstate|\.env$|\.tfplan$' }
```

The first command should return `True`; the last should return no files. The project `.gitignore` excludes local environment files, Terraform state/plans, provider caches, and kubeconfig.

Commit and push the source:

```powershell
git status --short
git add .
git commit -m "Add Azure DevOps AKS microservices lab"
git push -u origin main
```

If the remote already has a commit, pull and resolve that history normally. Do not force-push.

## 3. Run the application and tests locally

Start the local demo stack:

```powershell
Copy-Item '.\.env.example' '.\.env'
docker compose up --build
```

Open [http://localhost:8080](http://localhost:8080). Use synthetic data only. Stop with `Ctrl+C`. Stop and delete the local database volume with:

```powershell
docker compose down -v
```

The five API services include health and request-validation tests. Run them from the repository root:

```powershell
foreach ($service in @('catalog-api','orders-api','customers-api','inventory-api','notifications-api')) {
  Push-Location ".\apps\$service"
  python -m pip install -r requirements.txt pytest httpx
  if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed for $service" }
  python -m pytest tests -q
  if ($LASTEXITCODE -ne 0) { throw "Tests failed for $service" }
  Pop-Location
}
```

The tests do not require PostgreSQL. They are starter tests; add tests for business rules, database operations, and integration behavior as you extend the services.

## 4. Sign in to Azure and plan private networking

```powershell
az login
az account list --output table
az account set --subscription '<subscription-id>'
az account show --output table
```

Confirm the selected subscription and region. Check organizational policy, quotas, and pricing. Terraform creates private AKS, private ACR, private Key Vault, private PostgreSQL, a VNet, private endpoints, and monitoring resources. Terraform operations that need private Key Vault access and all AKS operations must run from a machine that can reach the VNet. Plan a connected operator host and self-hosted pipeline agent before provisioning.

The Azure identity used for Terraform needs permission to create the resources and role assignments. Use least privilege. Register providers if your subscription administrator requires it:

```powershell
az provider register --namespace Microsoft.ContainerService
az provider register --namespace Microsoft.ContainerRegistry
az provider register --namespace Microsoft.KeyVault
az provider register --namespace Microsoft.ManagedIdentity
az provider register --namespace Microsoft.DBforPostgreSQL
```

Check registration before continuing:

```powershell
az provider show --namespace Microsoft.ContainerService --query registrationState --output tsv
```

## 5. Create protected Terraform state storage

Terraform state contains infrastructure metadata and generated database passwords. Store it in a private Azure Storage container, restrict access to approved operators and agents, use Entra authentication, and keep it until after destroy completes. Never commit state or plan files.

Choose a globally unique, lowercase Storage account name (3–24 letters/numbers). These commands create a separate billable state resource group and Storage account:

```powershell
$location = 'eastus'
$stateResourceGroup = 'rg-cicd-lab-tfstate'
$stateStorageAccount = 'REPLACEWITHUNIQUEACCOUNT'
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

Grant the Terraform identity the **Storage Blob Data Contributor** role at the narrowest approved scope. The identity running `terraform init` must reach the blob endpoint. Do not make the container public or share account keys. Ask your Azure administrator to grant access if you do not have permission.

## 6. Provision the Azure infrastructure with Terraform

Open PowerShell in the Terraform folder:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\microservices-aks-cicd\infra\terraform'
Copy-Item '.\terraform.tfvars.example' '.\terraform.tfvars'
Copy-Item '.\backend.hcl.example' '.\backend.hcl'
notepad '.\terraform.tfvars'
notepad '.\backend.hcl'
```

In `terraform.tfvars`, set your subscription ID, an available Azure region, and a short lowercase prefix. Keep `environment = "dev"` for the initial lab deployment. Leave `pipeline_identity_object_id` empty until the Azure DevOps service connection exists. In `backend.hcl`, enter the state resource group, Storage account, container, and a unique key such as `microservices/dev.tfstate`.

Initialize and validate:

```powershell
terraform init -backend-config=backend.hcl
terraform fmt -check -recursive
terraform validate
```

Plan, inspect the resources and costs, and only then apply:

```powershell
terraform plan -out=tfplan
terraform show tfplan
terraform apply tfplan
```

Terraform creates the private network, AKS cluster, ACR, Key Vault, PostgreSQL Flexible Server, monitoring resources, and application workload identity. It generates database passwords and stores them in Key Vault. Treat the state and plan as sensitive.

Record non-secret outputs in a secure configuration store; do not paste secret outputs into logs, screenshots, source control, or chat:

```powershell
terraform output -raw resource_group_name
terraform output -raw aks_name
terraform output -raw acr_name
terraform output -raw acr_login_server
terraform output -raw key_vault_name
terraform output -raw key_vault_id
terraform output -raw postgres_fqdn
terraform output -raw shopping_workload_identity_client_id
az account show --query tenantId --output tsv
```

## 7. Create the PostgreSQL application login and prepare AKS

The application uses a restricted `shopapp` PostgreSQL login, not the database administrator. Think of this as giving the app its own small key instead of handing it the master key. Run the one-time setup from a PowerShell host that can reach the private VNet and PostgreSQL server. The operator also needs permission to read the two database passwords from Key Vault. Role changes can take several minutes to propagate.

Run these commands from this project folder. Replace the object ID placeholder with your own Entra user object ID:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\microservices-aks-cicd'
$vaultId = terraform -chdir=infra/terraform output -raw key_vault_id
$operatorObjectId = '<your-Entra-user-object-id>'
az role assignment create --role 'Key Vault Secrets User' --assignee-object-id $operatorObjectId --scope "$vaultId/secrets/postgres-admin-password"
az role assignment create --role 'Key Vault Secrets User' --assignee-object-id $operatorObjectId --scope "$vaultId/secrets/postgres-app-password"
```

Check that `psql` and Azure CLI are available. If PostgreSQL 18 is installed in its default Windows folder but `psql` is not recognized, add that folder to this PowerShell window's `PATH`:

```powershell
 $env:Path = "C:\Program Files\PostgreSQL\18\bin;$env:Path"
psql --version
az account show --query name --output tsv
```

Now run the project helper. It quietly reads both passwords from Key Vault, sets the `shopapp` database password to match the saved app password, and grants the app the permissions it needs. You do not type or display either password:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\microservices-aks-cicd'
$postgresAdmin = terraform -chdir=infra/terraform output -raw postgres_admin_login
$postgresFqdn = terraform -chdir=infra/terraform output -raw postgres_fqdn
$keyVaultName = terraform -chdir=infra/terraform output -raw key_vault_name
.\scripts\bootstrap-postgres-role.ps1 `
  -KeyVaultName $keyVaultName `
  -PostgresFqdn $postgresFqdn `
  -PostgresAdminUser $postgresAdmin
```

Never print, commit, or pass either password to Helm or Azure Pipeline variables. Remove temporary operator secret access when the bootstrap is complete, as appropriate for your access policy.

Connect to the private cluster and create the restricted `shopping` namespace:

```powershell
az aks get-credentials `
  --resource-group (terraform -chdir=infra/terraform output -raw resource_group_name) `
  --name (terraform -chdir=infra/terraform output -raw aks_name) `
  --overwrite-existing
kubelogin convert-kubeconfig -l azurecli
kubectl get nodes
.\scripts\bootstrap-namespace.ps1 -Namespace shopping
kubectl get namespace shopping --show-labels
```

The Terraform config enables AKS OIDC/workload identity and the Key Vault CSI driver. It grants the workload identity access to the application password and creates federated credentials for the chart's `shopping` service accounts. Do not work around private connectivity or permission problems by enabling public access.

### A simple explanation of the PostgreSQL pod issue

The API is like a visitor trying to enter the database:

- The CA certificate is the database's trusted ID card. The API checks it before connecting. The Helm chart now includes Azure's trusted CA certificates and gives each API pod a read-only copy. Keep `verify-full` enabled so the API checks both the certificate and the database name.
- The Key Vault app password is the visitor's password. The `shopapp` login inside PostgreSQL must have the same password. If they do not match, PostgreSQL refuses the login.
- When either check fails, the API exits before it can listen on port 8000. Kubernetes then reports `CrashLoopBackOff` and the startup probe sees “connection refused.” That message is a symptom; the container log gives the actual reason.

Use these commands from the project folder to check the pods and read the catalog API log. If an API is restarting, `--previous` asks Kubernetes for the log from its last failed run:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\microservices-aks-cicd'
kubectl get pods -n shopping
kubectl logs -n shopping deployment/catalog-api --previous --tail=50
kubectl get events -n shopping --sort-by=.lastTimestamp | Select-Object -Last 15
```

If the log says the root certificate file is missing or certificate verification failed, deploy the chart's CA bundle. This command uses the existing image and database settings saved in the Helm release:

```powershell
helm upgrade northstar '.\deploy\helm\microservices' `
  --namespace shopping `
  --reuse-values `
  --set-string database.sslrootcert='/etc/postgres-ca/azure-postgres-ca.pem' `
  --wait `
  --timeout 5m
```

If the log says `password authentication failed for user "shopapp"`, run the bootstrap helper above from a host connected to the private VNet. It sets the database login to the app password already in Key Vault. Do not fix this by putting a password in `values.yaml` or a Kubernetes manifest.

After fixing the certificate or password, restart the APIs and check that all their pods are ready:

```powershell
kubectl rollout restart deployment/catalog-api deployment/customers-api deployment/inventory-api deployment/notifications-api deployment/orders-api -n shopping
kubectl wait --for=condition=Available deployment --all -n shopping --timeout=5m
kubectl get deployments -n shopping
```

For each deployment, `READY` should show `2/2`. If it does not, check the container logs and events again rather than increasing the timeout immediately.

## 8. Configure Azure DevOps

### 8.1 Create a private self-hosted agent pool

In Azure DevOps, open **Organization settings → Agent pools → Add pool**. Create a pool named `aks-private-agents`. Install/configure a Linux Azure Pipelines agent on a host connected to the private VNet. Install Docker Engine, Azure CLI, `kubectl`, `kubelogin`, and Helm on that host. Verify its private DNS and network access to AKS and ACR before running pipeline jobs.

Use an approved managed identity or workload identity federation; do not use a long-lived client secret or ACR admin password. Restrict agent pool use and administration. The validation stage uses a Microsoft-hosted Ubuntu agent; image publishing and AKS deployments use the private self-hosted pool.

### 8.2 Create the Azure Resource Manager service connection

In **Project settings → Service connections → New service connection → Azure Resource Manager**:

1. Select **Workload identity federation**.
2. Scope the connection to the lab resource group where possible.
3. Name it `aks-cicd-azure`.
4. Do not grant subscription-wide Owner or Contributor just to make the pipeline pass.
5. Record the service connection identity's Entra **object ID**. In Terraform, set it as `pipeline_identity_object_id` in `terraform.tfvars`, then run `terraform plan`, inspect the role assignments, and apply. The sample Terraform assigns scoped ACR push and AKS deployment roles to this principal.

If the service connection is scoped to the resource group, ensure the identity still has the permissions it needs to push to ACR and deploy to AKS. Follow your organization's least-privilege model.

### 8.3 Create environments and approval checks

In **Pipelines → Environments**, create:

- `microservices-dev`
- `microservices-qa`
- `microservices-production`

Set environment checks:

- Dev: automatic deployment, restricted to `main`.
- QA: reviewer approval before deployment.
- Production: required reviewers and `main` branch restriction; add change-management checks if appropriate.

### 8.4 Create pipeline variable groups

Create and authorize these variable groups for this pipeline:

| Group | Variables |
|---|---|
| `aks-cicd-shared` | `azureServiceConnection`, `privateAgentPool`, `acrName`, `acrLoginServer` |
| `aks-cicd-dev` | `aksResourceGroup`, `aksName`, `k8sNamespace`, `postgresFqdn`, `keyVaultName`, `tenantId`, `workloadIdentityClientId` |
| `aks-cicd-qa` | The corresponding QA resource, namespace, database, Key Vault, and identity values |
| `aks-cicd-production` | The corresponding Production resource, namespace, database, Key Vault, and identity values |

Use Terraform outputs for identifiers and endpoints. `k8sNamespace` must already exist and have the restricted Pod Security labels; the starter chart's default namespace is `shopping`. Do **not** put a database password in these groups. The AKS workload retrieves it from Key Vault through Workload Identity and the CSI driver.

> **Environment warning:** The included Terraform example creates one Dev cluster and the `shopping` namespace. QA and Production need isolated clusters or deliberately isolated namespaces, their own Key Vault/DB configuration, matching workload-identity federation, ACR pull access, and private networking. The existing Terraform does not provision three complete environments. Do not deploy all three stages to the same namespace and call them separate environments.

## 9. Review and run the multi-stage pipeline

The included [azure-pipelines.yml](./azure-pipelines.yml) defines PR validation, tests, image build/push, and the Dev/QA/Production stages. The reusable deployment logic is in [pipelines/deploy-stage.yml](./pipelines/deploy-stage.yml).

The pipeline:

1. Runs API tests and Helm lint for pull requests.
2. Builds the five API images and the frontend on `main`.
3. Tags images with `$(Build.SourceVersion)` and pushes them to ACR.
4. Deploys the same commit-SHA images to Dev, then QA and Production after their environment approvals.
5. Waits for Helm and each Kubernetes Deployment rollout; a failed deployment fails the stage.

The images are built and pushed once. Every target AKS cluster must have `AcrPull` access and private network/DNS connectivity to the shared ACR. If you use separate registries, add an image-copy/promotion step that preserves the image digest; do not rebuild an image for QA or Production.

In Azure DevOps:

1. Select **Pipelines → New pipeline → Azure Repos Git** (or choose GitHub if that is your source repository).
2. Select the repository and choose **Existing Azure Pipelines YAML file**.
3. Select `/azure-pipelines.yml`.
4. Authorize the pipeline for `aks-cicd-shared`, the three environment variable groups, the service connection, and the self-hosted pool.
5. Confirm the three environments and their approval checks exist before merging code to `main`.

Run the validation pipeline on a branch and create a pull request to `main`. Confirm the PR runs tests and Helm lint but does not deploy. After approval and merge, follow the build and deployment logs. Approve QA and Production only after verifying the preceding environment.

Validate the chart locally before the first deployment:

```powershell
helm lint '.\deploy\helm\microservices'
helm template northstar '.\deploy\helm\microservices' `
  --namespace shopping `
  --set-string images.repository='YOUR_ACR.azurecr.io/northstar' `
  --set-string images.tag='local' `
  --set-string database.host='YOUR_POSTGRES_FQDN' `
  --set-string keyVault.name='YOUR_KEY_VAULT' `
  --set-string keyVault.tenantId='YOUR_TENANT_ID' `
  --set-string keyVault.workloadIdentityClientId='YOUR_IDENTITY_CLIENT_ID'
```

The rendered manifests must not contain a password.

## 10. Verify deployment and test the application

Run these commands from a VNet-connected administration host:

```powershell
kubectl get deployments,pods,services,hpa,pdb -n shopping -o wide
kubectl get events -n shopping --sort-by=.lastTimestamp
helm status northstar -n shopping
kubectl rollout status deployment/frontend -n shopping
kubectl rollout status deployment/catalog-api -n shopping
kubectl rollout status deployment/orders-api -n shopping
kubectl rollout status deployment/customers-api -n shopping
kubectl rollout status deployment/inventory-api -n shopping
kubectl rollout status deployment/notifications-api -n shopping
```

The chart uses internal services by default. To view the storefront privately, start a temporary port-forward:

```powershell
kubectl port-forward service/frontend 8080:80 -n shopping
```

Open [http://localhost:8080](http://localhost:8080) while the command is running. Stop it with `Ctrl+C`. This is an operator test, not a public endpoint.

## 11. Rolling updates and rollback

Kubernetes Deployments perform rolling updates when Helm changes the image tag. The pipeline waits for readiness probes and rollout completion. Check Helm release history:

```powershell
helm history northstar -n shopping
kubectl rollout history deployment/catalog-api -n shopping
```

After confirming the target revision, roll back:

```powershell
helm rollback northstar '<REVISION>' -n shopping --wait --timeout 10m
kubectl rollout status deployment/catalog-api -n shopping --timeout=5m
```

After a manual emergency rollback, restore the intended image tag in Git and run the pipeline so the source and cluster state agree.

## 12. Troubleshooting

| Symptom | First checks |
|---|---|
| Pipeline cannot connect to AKS | Confirm the deployment job uses `aks-private-agents`; check VNet route, private DNS, role assignment, and `kubelogin`. |
| `ImagePullBackOff` | Confirm the commit-SHA tag exists in ACR and the AKS kubelet identity has `AcrPull`. |
| Helm deployment times out | Run `kubectl get pods,events -n shopping` and `kubectl describe pod -n shopping <pod-name>`; check probes, image pull, resources, and database connectivity. |
| Key Vault mount fails | Check CSI add-on, `SecretProviderClass`, Key Vault secret name, identity role, OIDC issuer, and exact service-account federation subject. |
| Database connection fails | Check private DNS/VNet routing, PostgreSQL FQDN, TLS mode, app login, and Key Vault mounted secret. |
| QA/Production identity token is rejected | Create the federated credential for that environment's exact namespace/service account; the Dev `shopping` subject is not automatically valid elsewhere. |
| Test dependencies fail | Run `python -m pip install -r requirements.txt pytest httpx` inside the failing service directory and rerun `python -m pytest tests -q`. |

Use logs and events to diagnose before changing resources. Never paste passwords, access tokens, customer data, or secret manifests into tickets or screenshots.

## 13. Clean up

Destroy only resources dedicated to this lab. Keep the Terraform state backend until the destroy completes and the resources are confirmed gone. Review the destroy plan before applying:

```powershell
Set-Location 'C:\Users\hp\Documents\Project\microservices-aks-cicd\infra\terraform'
terraform plan -destroy -out=tf-destroy.tfplan
terraform show tf-destroy.tfplan
terraform apply tf-destroy.tfplan
```

Remove the Azure DevOps pipeline, environments, service connection, and agent registration if they are no longer needed. Do not delete shared resources used by another project. Key Vault purge protection may prevent immediate reuse of a deleted vault name.

## Expected outcome

A reviewed source change is tested, packaged into immutable Docker images, pushed to ACR, and deployed to AKS through Helm. Dev deploys automatically from `main`; QA and Production require their configured approvals. Application secrets remain in Key Vault and are consumed by AKS workloads through Workload Identity instead of being stored in Git, Helm values, or pipeline YAML.
