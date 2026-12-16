# Design and scope

## Reusable core

All environments use the same Python planner and runner. Specs choose the node,
VMID, name, template, network and resources. The Ansible playbook calls this same
entry point using an argument list rather than shell string interpolation.
No site subnet, directory domain, operator account, token or sheet ID is baked
into the engine.

Offline plans are computed from explicit observed-state fixtures. Live commands
read the cluster immediately before planning. Mutating commands validate the
spec and exact confirmation before obtaining credentials. Config and disk
updates use a digest to reject concurrent config edits where the API supports it.

The operational ideas adapted here are consistent VM naming, template cloning,
resource growth, explicit delete confirmation and post-operation readback.
The runner is a new compact implementation; it is not a sanitized copy of the
complete source Ansible/FreeIPA/AD pipeline.

## Boundaries and extensions

| Boundary | Initial portfolio implementation | Possible extension |
| --- | --- | --- |
| VM lifecycle | Clone/configure/start, resize, shutdown/delete | Formal saved-plan review and durable operation tracking |
| Golden template | Offline manifest/image checks, guarded Ubuntu guest prepare/seal, supplied clone-record checks | Automated import/conversion, live clone validation and image provenance pipeline |
| Guest access | Prepared template prerequisite | SSH readiness, host-key enrollment, compliance checks |
| Storage | Grow Proxmox `scsi0` volume only | Explicit guest partition/filesystem growth, with separate tests |
| Identity | Same short name in spec and Proxmox cloud-init metadata | FreeIPA join, AD trust groups, HBAC and sudo verification |
| Governance | Confirmation, marker tag and protection checks | Request approvals, expiry extensions and enforced VMID/pool policies |
| Inventory | Read current Proxmox API | Metadata store, sheet sync, archive and reconciliation |
| Packaging | Python module and Ansible controller | Container image, dependency lock and signed image provenance |

The [template companion](golden-templates.md) shares this repository because it
produces the existing create operation's template prerequisite. It does not fork
the API runner or silently add an image-build action to create/resize/delete.
Node-side image import and conversion remain manual; a reviewed offline template
plan is not authority to mutate a guest. Guest mode has separate confirmations.

Do not infer those extension features from the source project's history. Each
requires a separately tested adapter and integration evidence.

## Known limits

This is a single-operator lab runner, not a distributed controller. It has no
durable locks or queue. A VM can change between reads, particularly around
DELETE, whose API does not expose the config digest used by config writes.
API permissions and external changes still determine visibility and outcomes.

Create can leave a partial VM if a later step fails. Resize can apply one resource
change before another fails. Readback can fail after a successful mutation.
Timeout does not cancel a remote task. These outcomes require inspection, not
automatic rollback or repeated destructive calls.
