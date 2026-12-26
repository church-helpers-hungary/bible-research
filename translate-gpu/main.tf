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
  type    = string
  default = "fi-hel2"
}

variable "plan" {
  description = "1 x NVIDIA RTX PRO 6000 (96 GB): open models up to about 120B at 4-bit in GPU memory; larger ones through colibri."
  type        = string
  default     = "GPU-16xCPU-80GB-1xRTXPRO6000"
}

variable "ssh_key_path" {
  type    = string
  default = "~/.ssh/id_rsa.pub"
}

provider "upcloud" {}

resource "upcloud_server" "translate" {
  hostname = "bible-translate-test"
  zone     = var.zone
  plan     = var.plan
  metadata = true

  template {
    # Ubuntu Server 24.04 LTS (with NVIDIA drivers & CUDA pre-installed) - same image as alignment-gpu
    storage = "01000000-0000-4000-8000-000030700200"
    size    = 600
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
  value = upcloud_server.translate.network_interface[0].ip_address
}
