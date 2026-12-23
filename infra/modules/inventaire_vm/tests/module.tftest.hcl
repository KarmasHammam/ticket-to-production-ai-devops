# Runs without Azure: the provider is simulated.
mock_provider "azurerm" {}

variables {
  instance_id         = "inv-e1"
  resource_group_name = "rg-test"
  location            = "italynorth"
  admin_cidr          = "203.0.113.10/32"
  ssh_public_key      = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGnpQ8xfwmr21c3YBA9BV9bmAxyrRymQ3rOX237tbOHS test-only"
  image_version       = "24.04.202612110"
  request_id          = "1"
  deployment_id       = "e1-1"
  team                = "myteam"
  release_id          = "test"
}

run "vm_follows_the_rules" {
  command = plan

  assert {
    condition     = azurerm_linux_virtual_machine.this.size == "Standard_D2als_v6"
    error_message = "Only the authorised VM size is allowed."
  }

  assert {
    condition     = azurerm_linux_virtual_machine.this.disable_password_authentication
    error_message = "Password login must stay disabled."
  }

  assert {
    condition     = azurerm_linux_virtual_machine.this.tags["disposable"] == "true"
    error_message = "A trial instance must be disposable."
  }

  assert {
    condition     = !contains(keys(azurerm_linux_virtual_machine.this.tags), "verified_at")
    error_message = "A new instance must not be marked as verified."
  }
}

run "only_http_is_public" {
  command = plan

  assert {
    condition = toset([
      for rule in azurerm_network_security_group.this.security_rule : rule.destination_port_range
      if rule.source_address_prefix != var.admin_cidr
    ]) == toset(["80"])
    error_message = "Port 80 must be the only public port."
  }
}

run "delivered_instance_is_not_disposable" {
  command = plan

  variables {
    instance_id = "inv-t42"
  }

  assert {
    condition     = azurerm_linux_virtual_machine.this.tags["disposable"] == "false"
    error_message = "A delivered instance must never be disposable."
  }
}

run "ssh_open_to_everyone_is_refused" {
  command = plan

  variables {
    admin_cidr = "0.0.0.0/0"
  }

  expect_failures = [var.admin_cidr]
}

run "free_text_name_is_refused" {
  command = plan

  variables {
    instance_id = "inv-t1 and more text"
  }

  expect_failures = [var.instance_id]
}

run "latest_image_is_refused" {
  command = plan

  variables {
    image_version = "latest"
  }

  expect_failures = [var.image_version]
}
