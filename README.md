# End-to-End CI/CD for Microservices with Azure DevOps, Docker, AKS, and Helm

A beginner-friendly, hands-on lab for taking a microservices application from Git to Azure Kubernetes Service (AKS). It covers Azure Repos, Azure Pipelines, automated tests, Docker images in Azure Container Registry (ACR), Helm releases, gated Dev/QA/Production deployments, and secrets from Azure Key Vault.

> **Cost and safety:** Azure resources cost money. AKS, ACR, Key Vault, PostgreSQL, networking, and monitoring can all incur charges. Use a disposable subscription, check current prices and quotas, use synthetic data, and follow the cleanup section when finished. Do not commit credentials, `.env` files, Terraform state, or rendered secret values.

## What you will build

```text
Developer push / pull request
        |
        v
Azure Repos -> Azure Pipeline
                 |-- lint and unit-test each service
                 |-- build immutable Docker images
                 |-- push images to private ACR
                 |-- deploy the same image tag with Helm
                         |-- Dev (automatic after main)
                         |-- QA (approval)
                         |-- Production (approval and restricted permissions)
AKS workload identity -> Key Vault CSI driver -> secret mounted in application pods
```

### Starter application included in this lab

This folder now includes a six-component sample application:

- `catalog-api`, `orders-api`, `customers-api`, `inventory-api`, and `notifications-api`
- `frontend`
- Helm chart at `deploy/helm/microservices`
- Terraform infrastructure at `infra/terraform`
- Azure Pipelines definition at [azure-pipelines.yml](./azure-pipelines.yml)
- Reusable Dev/QA/Production Helm deployment stage at [pipelines/deploy-stage.yml](./pipelines/deploy-stage.yml)
- Basic API health and request-validation tests under each API's `tests` folder

The included infrastructure is deliberately **private**. A private AKS API, ACR, Key Vault, and PostgreSQL require an Azure DevOps **self-hosted Linux agent with approved VNet connectivity**. A Microsoft-hosted agent cannot reach those private endpoints by default.

The chart expects a PostgreSQL database and a workload identity. Provision those dependencies using [STARTER-README.md](./STARTER-README.md) (Sections 2–5) before deploying it. Do not expose private resources to the internet as a shortcut.

## 1. Install the tools

Run these commands in Windows PowerShell. Install Docker Desktop and start it before building images.

```powershell
winget install --id Git.Git --exact
winget install --id Microsoft.AzureCLI --exact
winget install --id Docker.DockerDesktop --exact
winget install --id Helm.Helm --exact
winget install --id Kubernetes.kubectl --exact
winget install --id Hashicorp.Terraform
```

Restart PowerShell, then check the tools:

```powershell
git --version
az version
docker version
helm version
kubectl version --client
terraform version
```

You also need:

- An Azure subscription with permission to create the lab resources and role assignments.
- An Azure DevOps organization and permission to create a project, service connection, agent pool, and environments.
- A Linux VM or other Linux host connected to the private Azure VNet for the self-hosted pipeline agent.

## 2. Create the Azure DevOps project and repository

1. In Azure DevOps, create a project named `microservices-aks-cicd`.
2. Select **Repos → Files → Initialize** to create an empty `main` branch.
3. Copy the HTTPS clone URL from **Repos → Clone**.
4. In PowerShell, from the parent folder containing this lab folder, clone the Azure Repos repository and copy the lab files into it. The lab includes its source, Helm chart, Terraform configuration, and tests; it does not include `.env`, Terraform state, or provider caches.

```powershell
Set-Location 'C:\Users\hp\Documents\Project'
git clone 'PASTE_AZURE_REPOS_HTTPS_URL_HERE' 'microservices-aks-cicd'
$lab = (Resolve-Path '.\azure-devops-aks-microservices-cicd-lab').Path
$repo = (Resolve-Path '.\microservices-aks-cicd').Path
Get-ChildItem $lab -Force | Copy-Item -Destination $repo -Recurse -Force
Set-Location $repo
```

Check that the code and pipeline files are present and that no local secret file or Terraform state exists:

```powershell
Get-ChildItem -Force
Test-Path '.\azure-pipelines.yml'
Get-ChildItem '.\infra\terraform' -Recurse -File |
  Where-Object { $_.Name -match 'tfstate|\.env$' }
```

The pipeline check should return `True`; the final command should return no files. The included `STARTER-README.md` has additional infrastructure details.

Commit the starter files:

```powershell
git status --short
git add .
git commit -m "Add microservices AKS CI/CD lab starter"
git push -u origin main
```

## 3. Run the application and tests locally

Run the application locally before connecting Azure resources:

```powershell
Copy-Item '.\.env.example' '.\.env'
docker compose up --build
```

Open `http://localhost:8080`. Use only the synthetic sample data. Stop the containers with `Ctrl+C`; to remove the local database volume as well:

```powershell
docker compose down -v
```

Basic health and request-validation tests are included for all five APIs. Run the tests from the project root:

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

These tests do not connect to PostgreSQL. Add database-backed and business-logic tests as the services grow.

## 4. Provision the Azure resources

Use the included Terraform project in `infra/terraform`. It provisions a private AKS cluster, private ACR, Key Vault, PostgreSQL, networking, and workload identity. Follow [STARTER-README.md](./STARTER-README.md), Sections 2–5, for remote state, required permissions, configuration, apply, and database bootstrap. In short:

1. Sign in and select the intended subscription:

   ```powershell
   az login
   az account list --output table
   az account set --subscription '<subscription-id>'
   az account show --output table
   ```

2. Create the remote Terraform state storage as described by `STARTER-README.md`. Never commit `terraform.tfstate` or local `.terraform` data.
3. Copy the example Terraform variables file and edit the subscription, region, and resource prefix:

   ```powershell
   Set-Location '.\infra\terraform'
   Copy-Item '.\terraform.tfvars.example' '.\terraform.tfvars'
   notepad '.\terraform.tfvars'
   ```

4. Initialize, validate, review the plan, and apply only after checking all planned resources and costs:

   ```powershell
   terraform init -backend-config=backend.hcl
   terraform fmt -check -recursive
   terraform validate
   terraform plan -out=tfplan
   terraform show tfplan
   terraform apply tfplan
   ```

5. Record the non-secret Terraform outputs in a secure place. You will need the resource group, AKS name, ACR name/login server, Key Vault name, PostgreSQL FQDN, tenant ID, and workload identity client ID.
6. Follow `STARTER-README.md` to create the restricted PostgreSQL application login and save its password in Key Vault.

Do not paste Terraform output that contains secrets into chat, tickets, screenshots, or source control. The Terraform state is sensitive even when the password is stored in Key Vault.

## 5. Prepare Azure DevOps connectivity and permissions

### 5.1 Create a private self-hosted agent pool

In Azure DevOps, open **Organization settings → Agent pools → Add pool**. Name it `aks-private-agents`. Install and configure a Linux Azure Pipelines agent on a host that can reach the private AKS API, ACR, Key Vault, and PostgreSQL endpoints. Install Docker Engine, Azure CLI, `kubectl`, `kubelogin`, and Helm on that host.

The agent should use a managed identity or a workload identity federation service connection, not a long-lived client secret. Restrict who can administer and use the pool. Do not run builds on a shared or publicly exposed server.

On the agent host, verify private DNS and connectivity before running the pipeline:

```bash
az version
docker version
kubectl version --client
kubelogin --version
helm version
```

### 5.2 Create the Azure service connection

In Azure DevOps, go to **Project settings → Service connections → New service connection → Azure Resource Manager**:

1. Choose **Workload identity federation** (automatic if available).
2. Select the lab subscription and resource group scope where possible.
3. Name it `aks-cicd-azure`.
4. Grant access only to the pipeline that needs it; do not grant subscription-wide Owner.
5. Record the service connection's service-principal **object ID**. This is an identifier, not a secret. Set it as `pipeline_identity_object_id` in `infra/terraform/terraform.tfvars`, then run `terraform plan`, review the role assignments, and apply. The Terraform grants scoped ACR push and AKS deployment roles to that identity. For extra QA/Production clusters or registries, provision the corresponding scoped roles too. Follow your organization's least-privilege model; avoid broad Contributor/Owner grants.

The private agent must also be authorized to connect to the private cluster. For AKS using Azure RBAC, assign the appropriate AKS cluster user/deployment role and Kubernetes permissions according to your organization's policy.

### 5.3 Create deployment environments and approvals

In **Pipelines → Environments**, create:

- `microservices-dev`
- `microservices-qa`
- `microservices-production`

Open each environment's **Approvals and checks**:

- Dev: no manual approval; restrict deployment to the intended branch.
- QA: add a reviewer approval.
- Production: add required reviewers, restrict permitted branches to `main`, and consider a business-hours or change-management check.

Create the shared and environment-specific variable groups described in Step 7. Add **non-secret configuration only**:

| Variable | Example value |
|---|---|
| `azureServiceConnection` | `aks-cicd-azure` |
| `privateAgentPool` | `aks-private-agents` |
| `acrName` | Your ACR resource name, without `.azurecr.io` |
| `acrLoginServer` | Your ACR login server, for example `myregistry.azurecr.io` |
| `aksResourceGroup` | Terraform resource group output |
| `aksName` | Terraform AKS name output |
| `k8sNamespace` | Existing, Pod-Security-labeled namespace for this environment |
| `postgresFqdn` | Terraform PostgreSQL FQDN output |
| `keyVaultName` | Terraform Key Vault name output |
| `tenantId` | Entra tenant ID |
| `workloadIdentityClientId` | Terraform workload identity client ID |

Link the groups to the pipeline and authorize only this pipeline to use them. These values are identifiers/configuration, not passwords. Do **not** add the database password here: the workload reads it from Key Vault using workload identity and the CSI driver.

## 6. Configure secrets with Key Vault and workload identity

The starter Helm chart mounts the PostgreSQL password from Key Vault as a file; it does not put the password in Helm values or a pipeline variable. Before deployment, verify:

1. AKS has the Key Vault Secrets Store CSI add-on enabled.
2. AKS OIDC issuer and workload identity are enabled.
3. The managed identity has `Key Vault Secrets User` access to the required secret.
4. A federated identity credential matches the service account's exact Kubernetes subject, including namespace.
5. The namespace contains the chart's `SecretProviderClass`, and its Key Vault name, tenant, secret name, and identity client ID are correct.

For the starter's default `shopping` namespace, follow the identity and CSI setup in [STARTER-README.md](./STARTER-README.md). **Do not assume the same federation automatically works in QA or Production.** A federated credential is namespace/service-account specific. Create a separate identity and scoped Key Vault permissions for each environment, or use separate environment clusters with correctly configured identities. Validate the chart and identity values for each environment before promoting.

Create and label the Dev namespace before the first deployment. The helper applies the restricted Pod Security Admission labels expected by the chart:

```powershell
.\scripts\bootstrap-namespace.ps1 -Namespace shopping
kubectl get namespace shopping --show-labels
```

Create and label the QA and Production namespaces the same way after their cluster access is ready. Do not rely on Helm to create unlabeled namespaces.

## 7. Add and run the multi-stage Azure Pipeline

Before running the included YAML, create three Azure DevOps variable groups:

- `aks-cicd-shared`: `privateAgentPool`, `azureServiceConnection`, `acrName`, and `acrLoginServer`.
- `aks-cicd-dev`: `aksResourceGroup`, `aksName`, `k8sNamespace`, `postgresFqdn`, `keyVaultName`, `tenantId`, and `workloadIdentityClientId`.
- `aks-cicd-qa` and `aks-cicd-production`: the same environment-specific AKS, namespace, database, Key Vault, and identity values as Dev.

Authorize only this pipeline to use the groups. The shared `azureServiceConnection` needs ACR push and AKS deployment permissions for the selected environment; use separate environment-scoped connections if preferred and define their names in the environment variable groups. Do not store passwords in these groups.

> **Important:** The starter Terraform deploys a single private cluster and `shopping` namespace. The Dev stage can use that starter setup. QA and Production need their own environment infrastructure/configuration and workload-identity federation, or the Terraform must be extended to create isolated namespaces, identities, and permissions. Do not deploy all three stages to the same namespace and call them separate environments.

The pipeline publishes each image once to the shared ACR and deploys that same tag everywhere. Ensure every environment's AKS cluster has `AcrPull` access and private network/DNS connectivity to that ACR. If each environment has its own registry, add an image-copy/promotion step that preserves the image digest; do not rebuild the image for QA or Production.

The working pipeline files are included: [azure-pipelines.yml](./azure-pipelines.yml) defines validation, build, and the three environment promotions; [pipelines/deploy-stage.yml](./pipelines/deploy-stage.yml) contains the reusable Helm deployment job. Review them and set the variable groups described above. The expanded example below shows the same flow inline if you prefer to keep each deployment stage in the root YAML. Both approaches validate PRs, publish images from `main`, and promote the same commit-SHA image through Dev, QA, and Production.

```yaml
trigger:
  branches:
    include:
      - main

pr:
  branches:
    include:
      - main

variables:
  - group: aks-cicd-shared

stages:
  - stage: Validate
    displayName: Validate, lint, and test
    jobs:
      - job: Tests
        pool:
          vmImage: ubuntu-latest
        steps:
          - checkout: self
          - task: UsePythonVersion@0
            inputs:
              versionSpec: '3.11'
          - script: |
              set -euo pipefail
              python -m pip install --upgrade pip
              for service in catalog-api orders-api customers-api inventory-api notifications-api; do
                python -m pip install -r "apps/$service/requirements.txt" pytest httpx
                (
                  cd "apps/$service"
                  python -m pytest tests -q \
                    --junitxml="$(Agent.TempDirectory)/$service-tests.xml"
                )
              done
            displayName: Run API unit tests
          - task: PublishTestResults@2
            condition: succeededOrFailed()
            inputs:
              testResultsFormat: JUnit
              testResultsFiles: '$(Agent.TempDirectory)/*-tests.xml'
              failTaskOnFailedTests: true
          - task: HelmInstaller@1
            inputs:
              helmVersionToInstall: '3.14.0'
          - script: |
              helm lint deploy/helm/microservices
            displayName: Lint Helm chart

  - stage: Build
    displayName: Build and publish immutable images
    dependsOn: Validate
    condition: and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))
    jobs:
      - job: BuildImages
        pool:
          name: $(privateAgentPool)
        steps:
          - checkout: self
          - task: AzureCLI@2
            displayName: Build and push images to ACR
            inputs:
              azureSubscription: $(azureServiceConnection)
              scriptType: bash
              scriptLocation: inlineScript
              inlineScript: |
                set -euo pipefail
                az acr login --name "$(acrName)"
                for service in catalog-api orders-api customers-api inventory-api notifications-api frontend; do
                  image="$(acrLoginServer)/northstar/$service:$(Build.SourceVersion)"
                  docker build --pull --tag "$image" "apps/$service"
                  docker push "$image"
                done

  - stage: Deploy_Dev
    displayName: Deploy to Dev
    dependsOn: Build
    condition: and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))
    variables:
      - group: aks-cicd-dev
    jobs:
      - deployment: HelmDev
        environment: microservices-dev
        pool:
          name: $(privateAgentPool)
        strategy:
          runOnce:
            deploy:
              steps:
                - checkout: self
                - task: AzureCLI@2
                  displayName: Deploy Dev with Helm
                  inputs:
                    azureSubscription: $(azureServiceConnection)
                    scriptType: bash
                    scriptLocation: inlineScript
                    inlineScript: |
                      set -euo pipefail
                      az aks get-credentials --resource-group "$(aksResourceGroup)" --name "$(aksName)" --overwrite-existing
                      kubelogin convert-kubeconfig -l azurecli
                      helm upgrade --install northstar deploy/helm/microservices \
                        --namespace "$(k8sNamespace)" \
                        --wait --timeout 10m \
                        --set-string images.repository="$(acrLoginServer)/northstar" \
                        --set-string images.tag="$(Build.SourceVersion)" \
                        --set-string database.host="$(postgresFqdn)" \
                        --set-string keyVault.name="$(keyVaultName)" \
                        --set-string keyVault.tenantId="$(tenantId)" \
                        --set-string keyVault.workloadIdentityClientId="$(workloadIdentityClientId)" \
                        --set gateway.enabled=false
                      for deployment in frontend catalog-api orders-api customers-api inventory-api notifications-api; do
                        kubectl rollout status "deployment/$deployment" --namespace "$(k8sNamespace)" --timeout=5m
                      done

  - stage: Deploy_QA
    displayName: Deploy to QA
    dependsOn: Deploy_Dev
    condition: and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))
    variables:
      - group: aks-cicd-qa
    jobs:
      - deployment: HelmQA
        environment: microservices-qa
        pool:
          name: $(privateAgentPool)
        strategy:
          runOnce:
            deploy:
              steps:
                - checkout: self
                - task: AzureCLI@2
                  displayName: Deploy QA with Helm
                  inputs:
                    azureSubscription: $(azureServiceConnection)
                    scriptType: bash
                    scriptLocation: inlineScript
                    inlineScript: |
                      set -euo pipefail
                      az aks get-credentials --resource-group "$(aksResourceGroup)" --name "$(aksName)" --overwrite-existing
                      kubelogin convert-kubeconfig -l azurecli
                      helm upgrade --install northstar deploy/helm/microservices \
                        --namespace "$(k8sNamespace)" \
                        --wait --timeout 10m \
                        --set-string images.repository="$(acrLoginServer)/northstar" \
                        --set-string images.tag="$(Build.SourceVersion)" \
                        --set-string database.host="$(postgresFqdn)" \
                        --set-string keyVault.name="$(keyVaultName)" \
                        --set-string keyVault.tenantId="$(tenantId)" \
                        --set-string keyVault.workloadIdentityClientId="$(workloadIdentityClientId)" \
                        --set gateway.enabled=false
                      for deployment in frontend catalog-api orders-api customers-api inventory-api notifications-api; do
                        kubectl rollout status "deployment/$deployment" --namespace "$(k8sNamespace)" --timeout=5m
                      done

  - stage: Deploy_Production
    displayName: Deploy to Production
    dependsOn: Deploy_QA
    condition: and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))
    variables:
      - group: aks-cicd-production
    jobs:
      - deployment: HelmProduction
        environment: microservices-production
        pool:
          name: $(privateAgentPool)
        strategy:
          runOnce:
            deploy:
              steps:
                - checkout: self
                - task: AzureCLI@2
                  displayName: Deploy Production with Helm
                  inputs:
                    azureSubscription: $(azureServiceConnection)
                    scriptType: bash
                    scriptLocation: inlineScript
                    inlineScript: |
                      set -euo pipefail
                      az aks get-credentials --resource-group "$(aksResourceGroup)" --name "$(aksName)" --overwrite-existing
                      kubelogin convert-kubeconfig -l azurecli
                      helm upgrade --install northstar deploy/helm/microservices \
                        --namespace "$(k8sNamespace)" \
                        --wait --timeout 10m \
                        --set-string images.repository="$(acrLoginServer)/northstar" \
                        --set-string images.tag="$(Build.SourceVersion)" \
                        --set-string database.host="$(postgresFqdn)" \
                        --set-string keyVault.name="$(keyVaultName)" \
                        --set-string keyVault.tenantId="$(tenantId)" \
                        --set-string keyVault.workloadIdentityClientId="$(workloadIdentityClientId)" \
                        --set gateway.enabled=false
                      for deployment in frontend catalog-api orders-api customers-api inventory-api notifications-api; do
                        kubectl rollout status "deployment/$deployment" --namespace "$(k8sNamespace)" --timeout=5m
                      done
```

In Azure DevOps, open **Pipelines → New pipeline → Azure Repos Git**, select this repository, choose **Existing Azure Pipelines YAML file**, and select `/azure-pipelines.yml`. Authorize the pipeline to use the variable groups and service connection when prompted. Ensure the environments' approvals from Step 5 are configured before merging to `main`.

The test stage runs before publishing images. Basic health and request-validation tests are included under all five API `tests` directories; they do not connect to PostgreSQL. The frontend is built as an image but does not have a Python test step.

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

Rendered output should not contain a password. Do not publish a Helm `--debug` output if it contains sensitive values.

## 8. Run the pipeline and verify the rollout

1. Run the pipeline from a feature branch and confirm the validation/test stages complete.
2. Open a pull request to `main`; confirm the PR validation runs, but does not deploy.
3. Merge only after review. Confirm images are pushed with the commit SHA tag.
4. Confirm Dev deploys, and inspect its pipeline logs and environment history.
5. Approve QA and verify its rollout. Then approve Production only after QA verification.
6. Check the cluster from a VNet-connected terminal:

```powershell
az login
az aks get-credentials --resource-group '<resource-group>' --name '<aks-name>' --overwrite-existing
kubelogin convert-kubeconfig -l azurecli
kubectl get pods,services,deployments -n shopping
kubectl get events -n shopping --sort-by=.lastTimestamp
helm status northstar -n shopping
```

The starter chart defaults to namespace `shopping`. If you create distinct namespaces or clusters for Dev, QA, and Production, pass the matching namespace and environment-specific Key Vault identity to every deployment, and create the matching federated credential before deploying.

## 9. Rolling updates and rollback

Helm applies Kubernetes Deployment updates using rolling-update behavior. The pipeline should wait for Helm and all deployments to become ready; a failed health check or timeout must fail the deployment job.

Inspect release history:

```powershell
helm history northstar -n shopping
kubectl rollout history deployment/catalog-api -n shopping
```

Roll back to the previous Helm revision after confirming the change is safe:

```powershell
helm rollback northstar '<REVISION>' -n shopping --wait --timeout 10m
kubectl rollout status deployment/catalog-api -n shopping --timeout=5m
```

After an emergency manual rollback, restore the intended image/tag in Git and rerun the pipeline so the repository and cluster state agree.

## 10. Common issues

| Symptom | First checks |
|---|---|
| Pipeline cannot connect to AKS | Confirm the job uses the private self-hosted agent, VPN/VNet routing, private DNS, and `kubelogin`. |
| `ImagePullBackOff` | Check the image tag in ACR and that AKS has `AcrPull` access. |
| Helm times out | Run `kubectl get pods,events -n <namespace>` and `kubectl describe pod -n <namespace> <pod>`. Check image pulls, probes, resource requests, and database reachability. |
| Key Vault mount fails | Check CSI add-on, `SecretProviderClass`, secret name, identity role, OIDC issuer, and exact namespace/service-account federation subject. |
| Database connection fails | Check private DNS/VNet connectivity, PostgreSQL FQDN, TLS mode, app login, and that the password is available through the Key Vault mount. |
| QA/Prod identity token is rejected | Create a federated credential for that environment's exact namespace and service account; don't reuse the `shopping` subject blindly. |
| `pytest` fails because no tests exist | Add service tests under `apps/<service>/tests`; don't configure the pipeline to silently skip missing tests. |

## 11. Clean up

Delete the Azure resources only after you have finished and confirmed they are dedicated to this lab. Keep the Terraform state backend until the destroy operation has completed successfully.

```powershell
Set-Location '.\infra\terraform'
terraform plan -destroy -out=tf-destroy.tfplan
terraform show tf-destroy.tfplan
terraform apply tf-destroy.tfplan
```

Then remove the Azure DevOps pipeline, environments, service connection, and self-hosted agent registration if they are no longer needed. Do not delete a shared agent pool, service connection, or state account used by other projects.

## Expected outcome

At the end of the lab, a reviewed change pushed to `main` is tested, packaged into immutable images, published to ACR, and deployed to AKS through Helm. Dev deploys automatically; QA and Production require their configured approvals. Application credentials remain in Key Vault and are accessed by AKS workloads through workload identity rather than being stored in Git or pipeline YAML.
