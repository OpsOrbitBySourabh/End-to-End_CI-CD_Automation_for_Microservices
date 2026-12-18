variable "subscription_id" {
  description = "Azure subscription ID. Set with ARM_SUBSCRIPTION_ID or terraform.tfvars."
  type        = string
}

variable "location" {
  description = "Azure region for this environment. Check regional SKU and feature availability first."
  type        = string
  default     = "eastus2"

  validation {
    condition     = var.location == "eastus2"
    error_message = "This lab configuration currently requires eastus2, where the verified PostgreSQL and AKS SKUs are available."
  }
}

variable "name_prefix" {
  description = "Short lowercase prefix used in resource names."
  type        = string
  default     = "aksdemo"

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{2,8}$", var.name_prefix))
    error_message = "name_prefix must be 3-9 lowercase letters or digits and start with a letter."
  }
}

variable "environment" {
  description = "Deployment environment name."
  type        = string
  default     = "dev"

  validation {
    condition     = can(regex("^[a-z0-9]{2,5}$", var.environment))
    error_message = "environment must be 2-5 lowercase letters or digits."
  }
}

variable "postgresql_version" {
  description = "PostgreSQL major version supported by the selected region."
  type        = string
  default     = "16"

  validation {
    condition     = contains(["11", "12", "13", "14", "15", "16", "17", "18", "19"], var.postgresql_version)
    error_message = "postgresql_version must be one of the PostgreSQL versions offered by eastus2: 11 through 19."
  }
}

variable "kubernetes_version" {
  description = "Optional AKS Kubernetes version. Null selects the current supported default in the region."
  type        = string
  default     = null
}

variable "node_vm_size" {
  description = "VM size for the system node pool; confirm quota and availability in the selected region."
  type        = string
  default     = "Standard_B2ls_v2"

  validation {
    condition     = var.node_vm_size == "Standard_B2ls_v2"
    error_message = "This lab configuration requires Standard_B2ls_v2."
  }
}

variable "system_node_count" {
  description = "Initial system node count. Production should use at least 3 across availability zones when available."
  type        = number
  default     = 2
}

variable "system_node_min_count" {
  type    = number
  default = 2
}

variable "system_node_max_count" {
  type    = number
  default = 2
}

variable "pipeline_identity_object_id" {
  description = "Optional Entra principal/object ID for the CI agent to grant scoped cluster and ACR roles."
  type        = string
  default     = ""
}

variable "deployment_public_ip" {
  description = "Optional public IPv4 address or CIDR permitted to access Key Vault during Terraform deployment. Leave empty for private-endpoint-only access."
  type        = string
  default     = ""
}

variable "tags" {
  type        = map(string)
  description = "Tags applied to Azure resources."
  default = {
    managed-by = "terraform"
    workload   = "northstar-shopping-demo"
  }
}
