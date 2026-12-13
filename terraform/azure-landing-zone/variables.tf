variable "project_name" {
  type    = string
  default = "innovatech-nca3"
}

variable "location" {
  type    = string
  default = "austriaeast"
}

variable "aks_vm_size" {
  description = "Credit-efficient 2 vCPU / 4 GiB RAM SKU for student subscription"
  type        = string
  default     = "Standard_B2als_v2"
}

variable "aks_node_count" {
  type    = number
  default = 1
} 

variable "hr_portal_operator_group_object_id" {
  description = "Object ID of sg-innovatech-hr-portal-operators from terraform/entra-id"
  type        = string
}

variable "allowed_ingress_cidrs" {
  description = "Source CIDRs allowed to reach NGINX Ingress TCP/443 (lock down to NETLAB public IP in production)"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}
