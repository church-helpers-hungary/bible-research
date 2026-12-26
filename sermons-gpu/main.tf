terraform {
  required_version = ">= 1.6"

  required_providers {
    upcloud = {
      source  = "UpCloudLtd/upcloud"
      version = "~> 5.31"
    }
  }
}

variable "zone" {
  description = "UpCloud zone offering NVIDIA L40S GPU plans."
  type        = string
  default     = "fi-hel2"
}

variable "plan" {
  description = "UpCloud GPU server plan (NVIDIA L40S 48 GB VRAM)."
  type        = string
  default     = "GPU-8xCPU-64GB-1xL40S"
}

variable "ssh_key_path" {
  description = "Path to local SSH public key."
  type        = string
  default     = "~/.ssh/id_rsa.pub"
}

provider "upcloud" {}

resource "upcloud_server" "sermons" {
  hostname = "bible-sermons"
  zone     = var.zone
  plan     = var.plan
  metadata = true

  template {
    # Ubuntu Server 24.04 LTS (with NVIDIA drivers & CUDA pre-installed)
    storage = "01000000-0000-4000-8000-000030700200"
    size    = 150
  }

  network_interface {
    type = "public"
  }

  login {
    user            = "root"
    keys            = [file(pathexpand(var.ssh_key_path))]
    create_password = false
  }

  user_data = file("${path.module}/cloud-init.yaml")
}

output "ip" {
  value = upcloud_server.sermons.network_interface[0].ip_address
}
