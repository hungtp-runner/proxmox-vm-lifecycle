# Dedicated lab setup

## Prerequisites

- A dedicated Proxmox lab, a node and storage you control, and an unallocated
  target VMID. The runner supports QEMU only, not LXC or cross-node cloning.
- An existing lab pool named in the create spec. Clone passes this pool explicitly
  so allocation permissions can be scoped to the intended pool.
- An unlocked cloud-init template prepared separately. It must already have the
  intended bootstrap user/key configuration, a valid cloud-init drive, bootable
  disk and `scsi0` for disk growth. Prepare it with your own tooling or the optional
  independent [proxmox-golden-templates](https://github.com/hungtp-runner/proxmox-golden-templates)
  project. This repository does not import images or prepare/seal guests.
- Sufficient CPU topology and compatible hotplug settings for the requested
  vCPU/RAM change. The tool verifies configuration, not guest hotplug behavior.
- An assigned free IP, gateway and DNS on the guest network. Validation checks
  syntax and subnet consistency, not IP availability or reservations.
- A privilege-separated API token with audited permissions for the lab targets,
  template, storage and requested operations. Inventory visibility must include
  those targets. An empty visible inventory is not proof that an entire cluster
  is empty. The project does not create Proxmox accounts or ACLs.
- Trusted TLS certificates. For a lab CA, pass `PROXMOX_CA_FILE`; TLS certificate
  verification cannot be disabled through this CLI.

Check the API schema and privilege requirements against your lab version using
the official [API viewer](https://pve.proxmox.com/pve-docs/api-viewer/).
The upstream [QEMU API implementation](https://github.com/proxmox/qemu-server/blob/master/src/PVE/API2/Qemu.pm)
also documents clone/config/resize/delete parameters and asynchronous tasks.

## Configuration

Copy the relevant example spec into the ignored `local/` directory and edit it
for your lab. Credentials never belong in a spec; unknown spec fields are rejected.

| Environment variable | Purpose |
| --- | --- |
| PROXMOX_URL | HTTPS origin, such as `https://pve.lab.example.com:8006` |
| PROXMOX_TOKEN_ID | API token identity in `user@realm!token` form |
| PROXMOX_TOKEN_SECRET | Token secret; inject through your secret manager/environment |
| PROXMOX_CA_FILE | Optional PEM CA path; standard trust store is the default |

Do not put secrets in shell command arguments or Git. The token authentication
format follows the official [Proxmox permissions documentation](https://github.com/proxmox/pve-docs/blob/master/pveum.adoc).

## Read-only plan

After configuring the environment, read current lab state:

```bash
python3 -m vm_lifecycle live-plan --spec local/create.json
```

Unlike the offline plan, this requires API access. It reads inventory and config
without creating, modifying, starting, stopping or deleting VMs.

## Explicit execution

The runner requires a confirmation matching both operation and VMID:

```text
python3 -m vm_lifecycle execute --spec local/create.json --confirm CREATE-<VMID>
python3 -m vm_lifecycle execute --spec local/resize.json --confirm RESIZE-<VMID>
python3 -m vm_lifecycle execute --spec local/delete.json --confirm DELETE-<VMID>
```

Replace `<VMID>` deliberately; these are patterns, not commands to copy blindly.
For Ansible, pass `lifecycle_mode=execute`, `lifecycle_allow_execute=true`,
`lifecycle_confirmation=ACTION-VMID` and an absolute `spec_file`. The subprocess
inherits the controller's API environment. `live-plan` uses the same wrapper
with `lifecycle_mode=live-plan`.

Successful API readback confirms Proxmox configuration and observed power state
or inventory absence. It does not verify an application's health, SSH access,
guest filesystem capacity or directory-service access.
