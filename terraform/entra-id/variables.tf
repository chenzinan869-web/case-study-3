variable "spa_redirect_uris" {
  description = "Allowed OIDC redirect URIs for the HR Portal MSAL SPA"
  type        = list(string)
  default = [
    "http://localhost:8080/",
    "https://hr.innovatech.local/"
  ]
}

variable "create_demo_users" {
  description = "Set true to provision Zinan, Abdi, and Obida in Entra ID; set false to bind existing tenant UPNs"
  type        = bool
  default     = true
}

variable "tenant_domain" {
  description = "Verified Entra ID domain (e.g., contoso.onmicrosoft.com) used when create_demo_users = true"
  type        = string
}

variable "demo_user_initial_password" {
  description = "Initial password for provisioned demo accounts (change on first login or disable after token test)"
  type        = string
  sensitive   = true
  default     = "Innovatech!NCA3#2026"
}

variable "existing_user_upns" {
  description = "Existing UPNs if create_demo_users = false"
  type = object({
    zinan = string
    abdi  = string
    obida = string
  })
  default = {
    zinan = ""
    abdi  = ""
    obida = ""
  }
}
