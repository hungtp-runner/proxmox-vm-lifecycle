# Proxmox VM Lifecycle

A portable portfolio for planning and orchestrating **create, resize and delete**
operations for lab QEMU VMs. Python owns the validation and API logic; an Ansible
playbook provides a repeatable controller entry point using the same engine.

The implementation adapts operational lifecycle practices into a smaller,
independent lab example. It is not a full copy of a company provisioning stack.
Company repositories, inventory, credentials, scripts and history remain separate.

## Architecture

```mermaid
flowchart LR
  Template[Existing prepared template] --> Spec
  Spec[JSON request] --> Validate[Validate identity and resources]
  Fixture[Observed-state fixture] --> Plan[Offline plan]
  Validate --> Plan
  Ansible[Ansible controller] --> CLI[Python CLI]
  CLI --> Plan
  CLI --> Live[Read current Proxmox inventory]
  Live --> Guard[Check VM name, tag, template and protection]
  Guard --> Confirm[Require exact action and VMID confirmation]
  Confirm --> API[Proxmox HTTPS API]
  API --> Task[Wait for task completion]
  Task --> Verify[Read back configuration or absence]
```

Offline planning does not construct an API client or need credentials. A
`live-plan` reads the API without writing. `execute` reads current state again
and requires explicit confirmation. It never consumes an offline plan as
authority to change a real VM.

## Run locally

Python 3.10+ is enough; the lifecycle engine has no third-party dependencies.
Run commands from the repository root:

```bash
python3 -m unittest discover -s tests -v
python3 -m vm_lifecycle plan --spec examples/create.json --state examples/absent-state.json
python3 -m vm_lifecycle plan --spec examples/resize.json --state examples/managed-state.json
python3 -m vm_lifecycle plan --spec examples/delete.json --state examples/managed-state.json
```

The fixtures use documentation addresses and synthetic names/IDs. They are not
inventory exports or evidence that lab resources exist.

Example resize plan:

```json
{
  "action": "resize",
  "vmid": 9101,
  "name": "lab-web-01",
  "steps": ["resize-cpu", "resize-memory", "grow-disk", "verify"]
}
```

## Ansible entry point

Install the optional controller dependencies into a virtual environment:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-ansible.txt
.venv/bin/ansible-playbook playbooks/lifecycle.yml --syntax-check
.venv/bin/ansible-playbook playbooks/lifecycle.yml
```

The default playbook runs the offline create example with `changed=0`. Override
`spec_file` and `state_file` with absolute paths for a different offline request.
Ansible `--check` skips the CLI task; use the explicit offline plan command to
inspect changes. The wrapper does not hide an API mutation in check mode.

The optional Ansible controller requires Python 3.12+ and is pinned to Core 2.21.7.
This is a separately tested portfolio baseline, not the company controller pin.

## Lifecycle behavior

| Operation | Behavior |
| --- | --- |
| Create | Full clone from an unlocked template; configure cloud-init; start; read back config/power state |
| Resize | Increase active vCPU count within existing topology, RAM and/or `scsi0` size; compare with observed resources |
| Delete | Check exact VM identity and tag; gracefully shut down if running; recheck protection/state; destroy; verify absence in visible inventory |

Both resize and delete require the exact VM name and `portfolio-managed` tag.
Templates, locked VMs and protected delete targets are rejected. The tool does
not remove protection, force-stop an unresponsive VM, shrink resources, alter
CPU topology or delete unreferenced disks.

CPU updates use `vcpus` within the existing `cores × sockets` capacity. Disk
requests use absolute GiB values with an explicit `G` suffix. Config/disk writes
include the observed config digest; multi-step operations are not atomic.

Repeated requests are no-ops only when the visible state matches: an absent
delete target, equal resources, or an already running/configured create target.
A partially created target is not automatically adopted or destroyed.

## Lab integration

See [lab setup](docs/lab-setup.md) before live API use, and
[recovery](docs/recovery.md) for partial-operation handling.
The example execution path has not been tested against a real Proxmox cluster.
[Verification evidence](docs/verification.md) lists exactly what was exercised.

## Bring your own template

This repository does not build or seal templates. Use any compatible, independently
prepared cloud-init template and set `template_vmid` and `cloud_user` in the create
spec. No guest OS release is hard-coded in the lifecycle API engine.

The separate [proxmox-golden-templates](https://github.com/hungtp-runner/proxmox-golden-templates)
project offers Ubuntu 26.04 preparation/sealing and offline checks. It is optional:
neither repository imports, installs or runs the other's code. Templates produced
outside that project work too, provided they satisfy [lab prerequisites](docs/lab-setup.md).

Automated image construction, guest filesystem growth, live SSH readiness, FreeIPA enrollment,
AD groups/HBAC/sudo, expiration metadata and Google Sheets synchronization are
extension points described in [design notes](docs/design.md). They are not
implemented or counted as verified features here.

## Optional identity workflow

[linux-freeipa-access](https://github.com/hungtp-runner/linux-freeipa-access) is a
separate portfolio for guarded client enrollment, access-policy planning and
HBAC checks. Its handoff contract checks node/VMID, FQDN, address and bootstrap
account without importing this runner. Directory policy writes remain manual.

**Deletion is not identity-aware:** this runner does not revoke directory access
or require identity cleanup evidence. An operator/orchestrator must revoke
host-scoped access, review active sessions/caches and disable the host principal
before separately confirming destroy. See the [handoff/retirement runbook](https://github.com/hungtp-runner/linux-freeipa-access/blob/main/docs/lifecycle-handoff.md).

## Author

Tran Phu Hung · [hungtp-runner](https://github.com/hungtp-runner)
