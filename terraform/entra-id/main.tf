data "azuread_client_config" "current" {}

# Deterministic UUIDs for Entra ID App Roles & OAuth2 Scope
resource "random_uuid" "role_hr_admin" {}
resource "random_uuid" "role_employee_engineering" {}
resource "random_uuid" "role_employee_finance" {}
resource "random_uuid" "scope_access_as_user" {}

# 1. Entra ID App Registration (OIDC + OAuth 2.0 v2.0 JWTs with roles claims)
resource "azuread_application" "hr_portal" {
  display_name     = "innovatech-hr-portal"
  sign_in_audience = "AzureADMyOrg"
  owners           = [data.azuread_client_config.current.object_id]
  identifier_uris  = ["api://innovatech-hr-portal"]

  single_page_application {
    redirect_uris = var.spa_redirect_uris
  }

  api {
    mapped_claims_enabled          = true
    requested_access_token_version = 2

    oauth2_permission_scope {
      admin_consent_description  = "Allow the HR Portal SPA to access the FastAPI backend on behalf of the signed-in employee."
      admin_consent_display_name = "Access Innovatech HR API"
      enabled                    = true
      id                         = random_uuid.scope_access_as_user.result
      type                       = "User"
      user_consent_description   = "Access the Innovatech HR Self-Service API"
      user_consent_display_name  = "Access Innovatech HR API"
      value                      = "access_as_user"
    }
  }

  app_role {
    allowed_member_types = ["User", "Application"]
    description          = "Full /api/employees CRUD and onboarding/offboarding webhook dispatch"
    display_name         = "HR Administrator"
    enabled              = true
    id                   = random_uuid.role_hr_admin.result
    value                = "HR.Admin"
  }

  app_role {
    allowed_member_types = ["User"]
    description          = "Self-service profile access and Engineering workspace provisioning"
    display_name         = "Employee - Engineering"
    enabled              = true
    id                   = random_uuid.role_employee_engineering.result
    value                = "Employee.Engineering"
  }

  app_role {
    allowed_member_types = ["User"]
    description          = "Self-service profile access and Finance workspace provisioning"
    display_name         = "Employee - Finance"
    enabled              = true
    id                   = random_uuid.role_employee_finance.result
    value                = "Employee.Finance"
  }

  optional_claims {
    access_token {
      name = "email"
    }
    access_token {
      name = "preferred_username"
    }
    id_token {
      name = "email"
    }
    id_token {
      name = "preferred_username"
    }
  }

  web {
    implicit_grant {
      access_token_issuance_enabled = false
      id_token_issuance_enabled     = false
    }
  }
}

# Pre-authorize the SPA client to request access_as_user without extra consent prompts
resource "azuread_application_pre_authorized" "spa_to_api" {
  application_id       = azuread_application.hr_portal.id
  authorized_client_id = azuread_application.hr_portal.client_id
  permission_ids       = [random_uuid.scope_access_as_user.result]
}

# Enterprise Application (Service Principal) — Zero Trust assignment required
resource "azuread_service_principal" "hr_portal" {
  client_id                    = azuread_application.hr_portal.client_id
  app_role_assignment_required = true
  owners                       = [data.azuread_client_config.current.object_id]
}

# 2. Infrastructure RBAC Security Group (mapped to k8s RoleBinding hr-portal-operator)
resource "azuread_group" "hr_portal_operators" {
  display_name     = "sg-innovatech-hr-portal-operators"
  description      = "Kubernetes namespace operators scoped strictly to innovatech-hr"
  security_enabled = true
  owners           = [data.azuread_client_config.current.object_id]
  members          = [data.azuread_client_config.current.object_id]
}

# 3. Personas (Zinan = HR.Admin, Abdi = Employee.Engineering, Obida = Employee.Finance)
locals {
  personas = {
    zinan = {
      display_name = "Zinan"
      mail_nick    = "zinan.hr"
      department   = "Human Resources"
      job_title    = "HR Staff"
      role_id      = random_uuid.role_hr_admin.result
    }
    abdi = {
      display_name = "Abdi"
      mail_nick    = "abdi.eng"
      department   = "Engineering"
      job_title    = "Platform Engineer"
      role_id      = random_uuid.role_employee_engineering.result
    }
    obida = {
      display_name = "Obida"
      mail_nick    = "obida.fin"
      department   = "Finance"
      job_title    = "Financial Controller"
      role_id      = random_uuid.role_employee_finance.result
    }
  }
}

resource "azuread_user" "demo" {
  for_each = var.create_demo_users ? local.personas : {}

  user_principal_name   = "${each.value.mail_nick}@${var.tenant_domain}"
  display_name          = each.value.display_name
  mail_nickname         = each.value.mail_nick
  department            = each.value.department
  job_title             = each.value.job_title
  password              = var.demo_user_initial_password
  force_password_change = false
}

data "azuread_user" "existing" {
  for_each = var.create_demo_users ? {} : local.personas

  user_principal_name = var.existing_user_upns[each.key]
}

resource "azuread_app_role_assignment" "persona_roles" {
  for_each = local.personas

  app_role_id         = each.value.role_id
  principal_object_id = var.create_demo_users ? azuread_user.demo[each.key].object_id : data.azuread_user.existing[each.key].object_id
  resource_object_id  = azuread_service_principal.hr_portal.object_id
}