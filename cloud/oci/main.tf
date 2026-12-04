# Copyright 2026 opamp.info
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    oci = {
      source  = "oracle/oci"
      version = ">= 6.0, < 8.0"
    }
  }
}

provider "oci" {}

data "oci_identity_availability_domains" "available" {
  compartment_id = var.tenancy_ocid
}

locals {
  availability_domain = var.availability_domain != "" ? var.availability_domain : data.oci_identity_availability_domains.available.availability_domains[0].name
  tags                = { Project = "opamp", Purpose = "github-regression-runner" }
}

resource "oci_core_vcn" "runner" {
  compartment_id = var.compartment_ocid
  cidr_blocks    = [var.vcn_cidr]
  display_name   = "${var.name_prefix}-runner-vcn"
  dns_label      = "opamprunner"
  freeform_tags  = local.tags
}

resource "oci_core_internet_gateway" "runner" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.runner.id
  display_name   = "${var.name_prefix}-runner-internet"
  enabled        = true
  freeform_tags  = local.tags
}

resource "oci_core_route_table" "runner" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.runner.id
  display_name   = "${var.name_prefix}-runner-routes"
  route_rules {
    destination       = "0.0.0.0/0"
    destination_type  = "CIDR_BLOCK"
    network_entity_id = oci_core_internet_gateway.runner.id
  }
  freeform_tags = local.tags
}

resource "oci_core_security_list" "runner" {
  compartment_id = var.compartment_ocid
  vcn_id         = oci_core_vcn.runner.id
  display_name   = "${var.name_prefix}-runner-security"

  ingress_security_rules {
    protocol = "6"
    source   = var.ssh_source_cidr
    tcp_options {
      min = 22
      max = 22
    }
  }

  egress_security_rules {
    protocol    = "all"
    destination = "0.0.0.0/0"
  }
  freeform_tags = local.tags
}

resource "oci_core_subnet" "runner" {
  compartment_id             = var.compartment_ocid
  vcn_id                     = oci_core_vcn.runner.id
  cidr_block                 = var.subnet_cidr
  display_name               = "${var.name_prefix}-runner-subnet"
  dns_label                  = "runner"
  route_table_id             = oci_core_route_table.runner.id
  security_list_ids          = [oci_core_security_list.runner.id]
  prohibit_public_ip_on_vnic = false
  freeform_tags              = local.tags
}

resource "oci_core_instance" "runner" {
  availability_domain = local.availability_domain
  compartment_id      = var.compartment_ocid
  display_name        = "${var.name_prefix}-github-runner"
  shape               = "VM.Standard.A1.Flex"
  shape_config {
    ocpus         = 2
    memory_in_gbs = 12
  }
  create_vnic_details {
    subnet_id        = oci_core_subnet.runner.id
    assign_public_ip = true
  }
  source_details {
    source_type             = "image"
    source_id               = var.ubuntu_arm_image_ocid
    boot_volume_size_in_gbs = var.boot_volume_size_gb
  }
  metadata = {
    ssh_authorized_keys = var.ssh_public_key
    user_data           = base64encode(file("${path.module}/cloud_init.yaml"))
  }
  instance_options {
    are_legacy_imds_endpoints_disabled = true
  }
  freeform_tags = local.tags
}

data "oci_core_vnic_attachments" "runner" {
  compartment_id = var.compartment_ocid
  instance_id    = oci_core_instance.runner.id
}

data "oci_core_vnic" "runner" {
  vnic_id = data.oci_core_vnic_attachments.runner.vnic_attachments[0].vnic_id
}

output "runner_public_ip" {
  description = "SSH address for runner enrollment and maintenance."
  value       = data.oci_core_vnic.runner.public_ip_address
}

output "runner_instance_ocid" {
  description = "OCI instance identifier for capacity and lifecycle checks."
  value       = oci_core_instance.runner.id
}
