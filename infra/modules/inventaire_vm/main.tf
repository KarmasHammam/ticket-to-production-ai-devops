locals {
  admin_username = "hsadmin"

  tags = merge(
    {
      project       = "hackshield"
      managed_by    = "terraform"
      instance_id   = var.instance_id
      request_id    = var.request_id
      deployment_id = var.deployment_id
      release_id    = var.release_id
      team          = var.team
      disposable    = tostring(startswith(var.instance_id, "inv-e"))
    },
    { for key, value in { verified_at = var.verified_at } : key => value if value != null }
  )
}

# --- Network ---------------------------------------------------------------

resource "azurerm_virtual_network" "this" {
  name                = "vnet-${var.instance_id}"
  resource_group_name = var.resource_group_name
  location            = var.location
  address_space       = ["10.10.0.0/24"]
  tags                = local.tags
}

resource "azurerm_subnet" "this" {
  name                 = "snet-app"
  resource_group_name  = var.resource_group_name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = ["10.10.0.0/27"]

  # The VM reaches the Internet only through its own public IP
  default_outbound_access_enabled = false
}

# --- Firewall --------------------------------------------------------------
# Every other inbound port is denied by the Azure default rules.

resource "azurerm_network_security_group" "this" {
  name                = "nsg-${var.instance_id}"
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = local.tags

  security_rule {
    name                       = "allow-http"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    source_address_prefix      = "Internet"
    destination_port_range     = "80"
    destination_address_prefix = "*"
  }

  security_rule {
    name                       = "allow-ssh-admin"
    priority                   = 110
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    source_address_prefix      = var.admin_cidr
    destination_port_range     = "22"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "this" {
  subnet_id                 = azurerm_subnet.this.id
  network_security_group_id = azurerm_network_security_group.this.id
}

# --- Public address --------------------------------------------------------

resource "azurerm_public_ip" "this" {
  name                = "pip-${var.instance_id}"
  resource_group_name = var.resource_group_name
  location            = var.location
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_network_interface" "this" {
  name                = "nic-${var.instance_id}"
  resource_group_name = var.resource_group_name
  location            = var.location
  tags                = local.tags

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.this.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.this.id
  }
}

# --- Virtual machine -------------------------------------------------------

resource "azurerm_linux_virtual_machine" "this" {
  name                  = "vm-${var.instance_id}"
  resource_group_name   = var.resource_group_name
  location              = var.location
  size                  = "Standard_D2als_v6"
  network_interface_ids = [azurerm_network_interface.this.id]
  tags                  = local.tags

  admin_username                  = local.admin_username
  disable_password_authentication = true

  admin_ssh_key {
    username   = local.admin_username
    public_key = var.ssh_public_key
  }

  # Only signed boot components can start
  secure_boot_enabled = true
  vtpm_enabled        = true

  os_disk {
    name                 = "disk-${var.instance_id}"
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = var.image_version
  }

  # The firewall must be active before the VM starts
  depends_on = [azurerm_subnet_network_security_group_association.this]
}
