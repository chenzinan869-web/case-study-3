output "tenant_id" {
  description = "Microsoft Entra ID Tenant ID"
  value       = data.azuread_client_config.current.tenant_id
}

output "hr_portal_client_id" {
  description = "Application (Client) ID for MSAL SPA and FastAPI JWT audience validation"
  value       = azuread_application.hr_portal.client_id
}

output "hr_portal_api_scope" {
  description = "OAuth 2.0 scope URI requested by the frontend"
  value       = "api://${azuread_application.hr_portal.client_id}/access_as_user"
}

output "hr_portal_operator_group_object_id" {
  description = "Entra ID Security Group Object ID for AKS RoleBinding (hr-portal-operator)"
  value       = azuread_group.hr_portal_operators.object_id
}

output "app_role_ids" {
  description = "Entra ID App Role UUIDs"
  value = {
    hr_admin             = random_uuid.role_hr_admin.result
    employee_engineering = random_uuid.role_employee_engineering.result
    employee_finance     = random_uuid.role_employee_finance.result
  }
}