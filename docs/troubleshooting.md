# Troubleshooting

Start with state, events, and logs before changing resources. Run `kubectl` commands from a machine that can resolve and reach the private AKS API. Never paste secrets, access tokens, or customer data into tickets or screenshots.

## Local Docker Compose

**The site loads but products do not.** Check `docker compose ps`, then `docker compose logs catalog-api postgres`. The API creates the demo schema and products at startup. A stale or invalid local `.env` password can prevent the DB connection; use a local-only development value and restart the stack.

**Checkout reports catalog unavailable.** Check `docker compose logs orders-api catalog-api`; confirm the `catalog-api` service is healthy and reachable by its Compose DNS name. The browser must use the Nginx `/api/orders` proxy, not a container-only hostname.

## AKS scheduling and images

**ImagePullBackOff.** Confirm the image tag exists in ACR and the exact `images.repository`/`images.tag` values are set. Verify the AKS kubelet identity has `AcrPull`, the private ACR endpoint resolves from AKS nodes, and the private Azure Pipelines agent can resolve and reach the registry. ACR admin credentials are intentionally disabled. Inspect `kubectl describe pod` and recent events.

**Pods stay Pending or are evicted.** Check `kubectl describe pod`, `kubectl get nodes`, `kubectl describe node`, and `kubectl top pods`. Compare requests/limits with node capacity, autoscaler bounds, quota, and PodDisruptionBudget. HPA also needs metrics-server data.

**Private AKS API cannot be reached.** Use the approved private self-hosted agent or a connected admin host; confirm VPN/peering, private DNS resolution, NSG/route policy, and `kubelogin` configuration. A Microsoft-hosted build agent cannot ordinarily reach this private API.

## Key Vault CSI and identity

**MountVolume.SetUp failed / SecretProviderClass not found.** Confirm the AKS Key Vault CSI add-on is enabled and the `shopping-postgres` SecretProviderClass was installed in namespace `shopping` before inspecting the pod. Check the Key Vault name, tenant, secret object name, and private endpoint DNS/connectivity.

**Forbidden from Key Vault or token exchange failure.** Check the service-account annotation client ID, pod label `azure.workload.identity/use: "true"`, federated subject `system:serviceaccount:shopping:<service-account>`, exact AKS OIDC issuer, and `Key Vault Secrets User` role assignment. Role assignments can take several minutes to propagate; restart pods only after fixing the underlying grant.

**Credential rotation does not take effect.** The CSI provider rotates the mounted file on its configured interval. Restart the application pod if the process/database connection pool still holds old connections. Do not copy secrets into Kubernetes manifests or pipeline variables.

## PostgreSQL connectivity and permissions

**Connection timeout or DNS lookup failure.** Confirm `PGHOST` is the Terraform output FQDN, PostgreSQL is in `Ready` state, AKS and the delegated subnet share the intended VNet, private DNS zone is linked, and NSG rules allow TCP 5432. `public_network_access_enabled = false` is deliberate; a laptop outside the VNet should not connect directly.

**Password authentication fails.** The `shopapp` login is intentionally separate from the server administrator. Follow the one-time role bootstrap in the README from a private-network-connected host and set it to the `postgres-app-password` Key Vault secret. Ensure Helm references that secret name and mounted path `/mnt/secrets-store/postgres-password`.

**Permission denied creating tables.** Verify role bootstrap granted `CONNECT` on database `shop` plus `USAGE, CREATE` on schema `public`. The example app uses SQLAlchemy `create_all` for a demo; use a migration tool and controlled deployment identity for real production schema changes.

**TLS handshake / certificate verification issue.** Ensure `PGSSLMODE=verify-full` in AKS and that the container trusts the current Azure PostgreSQL server certificate chain. Do not downgrade production to `require` or `disable`; the demo's local Compose network alone uses `disable`.

## Helm and ingress

**Helm says a value is missing or resources use placeholders.** Supply Terraform outputs for ACR, PostgreSQL FQDN, Key Vault, tenant, and workload identity. Inspect rendered manifests with `helm template` before applying. Never put a password in `values.yaml`.

**Gateway / HTTPRoute is not programmed.** The Gateway is disabled by default. Enable both the AKS Application Routing add-on and its managed Gateway API implementation, verify the `approuting-istio` GatewayClass, provision a TLS certificate secret, then set the chart gateway values. Check `kubectl describe gateway,httproute` and controller events. A DNS record alone does not create TLS or an ingress controller.

Useful commands:

```bash
kubectl get pods,svc,hpa,pdb -n shopping -o wide
kubectl get events -n shopping --sort-by=.lastTimestamp
kubectl describe pod -n shopping <pod-name>
kubectl logs -n shopping deploy/catalog-api --all-containers --tail=100
kubectl logs -n shopping deploy/orders-api --all-containers --tail=100
kubectl logs -n shopping deploy/customers-api --all-containers --tail=100
kubectl logs -n shopping deploy/inventory-api --all-containers --tail=100
kubectl logs -n shopping deploy/notifications-api --all-containers --tail=100
helm status northstar -n shopping
```
