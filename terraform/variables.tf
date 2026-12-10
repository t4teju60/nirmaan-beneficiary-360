variable "prefix" {
  description = "Short resource-name prefix"
  type        = string
  default     = "nirmaan"
}

variable "location" {
  description = "Azure region"
  type        = string
  default     = "centralindia"
}

variable "app_domain" {
  description = "Public application domain"
  type        = string
}

variable "repository_url" {
  description = "HTTPS URL of the application repository"
  type        = string
}

variable "vm_admin_username" {
  description = "VM administrator username"
  type        = string
  default     = "azureuser"
}

variable "vm_admin_ssh_public_key" {
  description = "SSH public key for the VM administrator"
  type        = string
  sensitive   = true
}

variable "vm_size" {
  description = "Azure VM size"
  type        = string
  default     = "Standard_B2s"
}

variable "data_disk_size_gb" {
  description = "Size of the persistent VM data disk"
  type        = number
  default     = 50
}

variable "storage_account_name" {
  description = "Globally unique Azure Storage account name (3-24 lowercase letters and numbers)"
  type        = string
}

variable "backend_image" {
  description = "GHCR backend image name including repository, without tag"
  type        = string
  default     = "ghcr.io/your-org/nirmaan-backend"
}

variable "frontend_image" {
  description = "GHCR frontend image name including repository, without tag"
  type        = string
  default     = "ghcr.io/t4teju60/nirmaan-frontend"
}

variable "allowed_ssh_cidr" {
  description = "Public CIDR allowed to use SSH"
  type        = string
  default     = "0.0.0.0/0"
}

variable "allowed_http_cidr" {
  description = "Public CIDR allowed to use SSH"
  type        = string
  default     = "0.0.0.0/0"
}