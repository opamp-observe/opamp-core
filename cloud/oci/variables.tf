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

variable "tenancy_ocid" {
  description = "Tenancy OCID used to discover availability domains."
  type        = string
}

variable "compartment_ocid" {
  description = "Compartment in the tenancy home region."
  type        = string
}

variable "availability_domain" {
  description = "Availability domain; empty selects the first domain."
  type        = string
  default     = ""
}

variable "ubuntu_arm_image_ocid" {
  description = "Pinned Ubuntu ARM64 image OCID in the tenancy home region."
  type        = string
}

variable "ssh_public_key" {
  description = "Public SSH key for the Ubuntu instance user."
  type        = string
}

variable "ssh_source_cidr" {
  description = "IPv4 CIDR allowed to reach SSH."
  type        = string
  validation {
    condition     = can(cidrhost(var.ssh_source_cidr, 0)) && var.ssh_source_cidr != "0.0.0.0/0"
    error_message = "ssh_source_cidr must be a restricted IPv4 CIDR."
  }
}

variable "boot_volume_size_gb" {
  description = "Boot volume size; verify remaining Always Free block storage."
  type        = number
  default     = 100
  validation {
    condition     = var.boot_volume_size_gb >= 50 && var.boot_volume_size_gb <= 200
    error_message = "The boot volume must be between 50 and 200 GB."
  }
}

variable "name_prefix" {
  description = "Prefix used for OCI resource names."
  type        = string
  default     = "opamp"
}

variable "vcn_cidr" {
  description = "VCN IPv4 address range."
  type        = string
  default     = "10.43.0.0/16"
}

variable "subnet_cidr" {
  description = "Runner subnet IPv4 address range within the VCN."
  type        = string
  default     = "10.43.0.0/24"
}
