terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }

    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Configure this backend in GitHub Actions or after the one-time state resources exist.
  backend "azurerm" {}
}

provider "azurerm" {
  features {}

  storage_use_azuread = true
}