terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.110"
    }
    local = {
      source  = "hashicorp/local"
      version = "~> 2.5"
    }
  }

  backend "azurerm" {
    resource_group_name  = "rg-innovatech-nca3"
    storage_account_name = "stinnovatechtf28688"
    container_name       = "tfstate"
    key                  = "workstations.terraform.tfstate"
  }
}

provider "azurerm" {
  features {}
}

variable "resource_group_name" {
  type    = string
  default = "rg-innovatech-nca3"
}

variable "location" {
  type    = string
  default = "austriaeast"
}

variable "admin_ssh_public_key" {
  type        = string
  description = "SSH public key for local administrative access"
}

variable "allowed_ssh_cidrs" {
  type        = list(string)
  description = "Trusted public IPv4 CIDR ranges allowed to reach the SSH jump host"
  default     = ["84.28.64.0/20", "145.93.0.0/16"]
}

variable "jump_host_employee_key" {
  type        = string
  description = "Map key of the workstation that holds the single Public IP jump endpoint"
  default     = "abdi"
}

variable "employees" {
  type = map(object({
    linux_username = string
    department     = string # "Engineering" or "Finance"
    ssh_public_key = optional(string, "")
  }))
  default = {}
}

# --- Isolated Workstation Network (REQ-NCA-P3-06) ---

resource "azurerm_virtual_network" "workstations_vnet" {
  name                = "vnet-innovatech-workstations"
  address_space       = ["10.20.0.0/16"]
  location            = var.location
  resource_group_name = var.resource_group_name
}

resource "azurerm_subnet" "workstations_subnet" {
  name                 = "snet-workstations"
  resource_group_name  = var.resource_group_name
  virtual_network_name = azurerm_virtual_network.workstations_vnet.name
  address_prefixes     = ["10.20.1.0/24"]
}

# --- Per-Employee Static Public IPs (1 Independent VM = 1 Public IP) ---

resource "azurerm_public_ip" "emp_pip" {
  for_each            = var.employees
  name                = "pip-emp-${each.key}"
  location            = var.location
  resource_group_name = var.resource_group_name
  allocation_method   = "Static"
  sku                 = "Standard"
}

# --- Department-Specific Network Security Groups (REQ-NCA-P3-07) ---

resource "azurerm_network_security_group" "engineering_nsg" {
  name                = "nsg-workstation-engineering"
  location            = var.location
  resource_group_name = var.resource_group_name

  security_rule {
    name                       = "Allow-VNet-SSH"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = "VirtualNetwork"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Allow-Home-CIDR-SSH"
    priority                   = 105
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefixes    = var.allowed_ssh_cidrs
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Allow-Dev-HTTPS-Outbound"
    priority                   = 110
    direction                  = "Outbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "443"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_network_security_group" "finance_nsg" {
  name                = "nsg-workstation-finance"
  location            = var.location
  resource_group_name = var.resource_group_name

  security_rule {
    name                       = "Allow-VNet-SSH"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = "VirtualNetwork"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "Allow-Home-CIDR-SSH"
    priority                   = 105
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefixes    = var.allowed_ssh_cidrs
    destination_address_prefix = "*"
  }

  # Zero Trust micro-segmentation: Finance VMs cannot reach AKS or internal cloud subnets
  security_rule {
    name                       = "Deny-Internal-Cloud-Subnets"
    priority                   = 110
    direction                  = "Outbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "10.0.0.0/8"
  }
}

# --- Dynamic Per-Employee VMs (Each Employee Gets Own NIC + Public IP) ---

resource "azurerm_network_interface" "emp_nic" {
  for_each            = var.employees
  name                = "nic-emp-${each.key}"
  location            = var.location
  resource_group_name = var.resource_group_name

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.workstations_subnet.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.emp_pip[each.key].id
  }
}

resource "azurerm_network_interface_security_group_association" "emp_nsg_assoc" {
  for_each                  = var.employees
  network_interface_id      = azurerm_network_interface.emp_nic[each.key].id
  network_security_group_id = each.value.department == "Engineering" ? azurerm_network_security_group.engineering_nsg.id : azurerm_network_security_group.finance_nsg.id
}

resource "azurerm_linux_virtual_machine" "emp_vm" {
  for_each            = var.employees
  name                = "vm-emp-${each.key}"
  resource_group_name = var.resource_group_name
  location            = var.location
  size                = "Standard_D2_v2_Promo"
  admin_username      = "azureadmin"
  network_interface_ids = [
    azurerm_network_interface.emp_nic[each.key].id
  ]

  admin_ssh_key {
    username   = "azureadmin"
    public_key = var.admin_ssh_public_key
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "0001-com-ubuntu-server-jammy"
    sku       = "22_04-lts"
    version   = "latest"
  }

  tags = {
    project    = "innovatech-cs3"
    employee   = each.key
    department = each.value.department
  }
}

output "provisioned_vms" {
  value = {
    for k, vm in azurerm_linux_virtual_machine.emp_vm : k => {
      vm_name        = vm.name
      public_ip      = azurerm_public_ip.emp_pip[k].ip_address
      private_ip     = azurerm_network_interface.emp_nic[k].private_ip_address
      department     = var.employees[k].department
      nsg            = var.employees[k].department == "Engineering" ? azurerm_network_security_group.engineering_nsg.name : azurerm_network_security_group.finance_nsg.name
      linux_username = var.employees[k].linux_username
    }
  }
}
