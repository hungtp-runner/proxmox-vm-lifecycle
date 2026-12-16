# Golden-template preparation and lifecycle handoff

This is a companion workflow in the lifecycle repository, not another copy of
the provisioning engine. Scope: Ubuntu 26.04 cloud-image preparation, explicit
sealing, offline manifest/image checks and clone-evidence validation. Image
download/import, VM construction, shutdown and conversion are **manual lab steps**.
There is no automated end-to-end image builder or verified live deployment here.

```mermaid
flowchart LR
  Manifest[Manifest + independently trusted image SHA256] --> Hash[Verify local image bytes]
  Hash --> Import[Manual import + isolated builder boot]
  Import --> Prepare[Ansible prepare baseline]
  Prepare --> Review[Review access, secrets and image state]
  Review --> Seal[Explicit seal with guest identity guard]
  Seal --> Convert[Manual graceful shutdown + stopped-state check + conversion]
  Convert --> Clones[Boot two independent disposable clones]
  Clones --> Check[Check readiness and unique guest identities]
  Check --> Lifecycle[Use template_vmid in lifecycle create spec]
```

## Offline review

```bash
python3 -m vm_lifecycle.template plan --spec examples/template.json
.venv/bin/ansible-playbook playbooks/template-plan.yml
```

The example manifest uses VMID 9000, matching `examples/create.json`. Its checksum
is for the synthetic bytes `synthetic-cloud-image\n`, **not an Ubuntu image**.
Copy it into ignored `local/`, replace all lab-specific values, and pin the real
image checksum obtained from an independently verified publisher manifest.
For this profile use the official Ubuntu 26.04 (Resolute) **release** cloud-image
directory, choosing the architecture supported by your lab CPUs. Record the
dated build URL, image filename and verified SHA256 with your lab evidence.
Do not treat a checksum downloaded alongside an untrusted image as provenance.
Never put private keys, passwords or API tokens in the manifest.

```bash
python3 -m vm_lifecycle.template verify-image \
  --spec local/template.json --image /path/to/downloaded-cloud-image.img
```

This hashes actual bytes using bounded memory, rejects empty/nonregular/symlink
inputs and compares SHA256. A plain `plan` explicitly reports
`image_bytes_verified=false`; it never implies that an image was examined.
Verification does not make a later modified file safe: recheck the exact bytes
staged on the Proxmox node before import.

## Manual lab construction boundary

Use a disposable VMID on a dedicated node and isolated network. Review the
installed Proxmox version's cloud-init instructions and verify VMID absence,
storage, disk import/attachment and boot settings before changing anything.
Do not interpret an arbitrary API error or missing permissions as VMID absence.
This repo intentionally does not guess storage volume names after import.

The builder needs a bootable Ubuntu 26.04 cloud image, a Proxmox cloud-init drive,
a working cloud-init datasource, a non-root bootstrap user/key, trusted SSH host
keys, Python, sudo and the guest-agent channel enabled in Proxmox. Use `scsi0`
for the OS disk if subsequent lifecycle disk growth is needed. Provision key
access through Proxmox cloud-init, not by storing a password in this repository.
Set CPU topology/hotplug separately for lifecycle resource-growth experiments.

Use the portfolio's pinned Ansible Core 2.21.7 controller with Python 3.12+;
Ubuntu 26.04's default target Python is 3.14. Do not reuse the former Core 2.17
pin for this target. Test privilege escalation with the guest's installed sudo
provider; this playbook does not replace sudo-rs or modify sudo/PAM policy.

## Prepare, then review

Copy `inventory/template-builders.example.ini` into ignored `local/`. Trust and
verify SSH host keys out of band; do not disable host-key checking. Obtain the
builder's current `/etc/machine-id` through a trusted console. Confirm it matches
the intended Proxmox VM; these checks are operator guardrails, not VM attestation.

```bash
.venv/bin/ansible-playbook -i local/builders.ini playbooks/template-guest.yml \
  --limit lab-template-builder \
  -e template_mode=prepare -e template_allow_guest_changes=true \
  -e template_confirmation=PREPARE-lab-template-builder \
  -e template_expected_machine_id=REPLACE_WITH_REAL_32_HEX_MACHINE_ID
```

The playbook defaults to disabled, requires one selected target, rejects check
mode before SSH, verifies KVM/QEMU guest identity and Ubuntu version before
writes, and bounds cloud-init and apt-lock waiting. It installs cloud-init,
OpenSSH and QEMU Guest Agent; configures host-key regeneration/key-only
cloud-init policy for the next boot; starts the agent; and writes an
identity-scoped preparation marker. It does not create accounts, enroll a
directory, install Docker, rewrite sudo policy or claim CIS compliance.

`template_bootstrap_user` defaults to `automation` and must match `ansible_user`;
use the manifest's `cloud_user` consistently. Its home must be `/home/<user>`.
The manifest and guest playbook are separate entry points: the operator must
verify inventory-to-VMID mapping; the playbook does not consult Proxmox.

Before sealing, inspect installed packages and cloud-init configuration, verify
agent/SSH access, and remove **all** image-specific secrets, shell histories,
personal accounts/keys and network customization not appropriate for clones.
Use a fresh official image rather than repurposing a running application server.
The role is not a general-purpose secret scrubber or account-cleanup tool.
The cloud-init policy is not proof that current effective `sshd -T` forbids
passwords; confirm effective settings on each clone before promoting a template.

## Explicit seal and manual conversion

Repeat the command above with `template_mode=seal` and confirmation
`SEAL-lab-template-builder`. This is destructive and deliberately separate from
prepare. It checks the matching preparation marker, discovers host keys on the
guest (not via controller `fileglob`), rejects unexpected host-key paths, clears
the bootstrap user's `authorized_keys`, resets cloud-init state/seed/generated
network configuration and machine ID, removes SSH host keys and consumes the
marker. D-Bus uses the system machine ID via a symlink.

Sealing is **not atomic**. Failure after access cleanup may require the Proxmox
console. Inspect the failed stage; do not automatically retry or reboot. Keep
controller logs and guest logs you need before cloud-init logs are cleaned.
The role does not promise to remove every builder log, key or credential.

Immediately shut down the builder gracefully through Proxmox. Verify it is
stopped, verify the exact VMID/name, then convert it to a template using your
installed Proxmox tooling. Do not force-stop it, boot the sealed builder again,
or convert a running VM. No automatic shutdown/conversion/delete occurs here.

## Verify two independent clones

Before sealing, record the builder machine ID and fingerprints of **all** its
SSH host keys. Then boot two disposable full clones with different VMIDs,
network identities and fresh SSH-key metadata. Verify each through trusted
console/SSH, not merely that Proxmox accepted an API request:

- `cloud-init status --wait` completes without errors.
- QEMU Guest Agent responds; intended hostname/network/user/key work.
- `sshd -T` shows the intended authentication policy; builder access is gone.
- `/etc/machine-id` differs from both builder and sibling clone.
- SHA256 fingerprints (`ssh-keygen -lf <public-host-key> -E sha256`) differ
  from builder and sibling across **all** host-key types.

Record sanitized results using this evidence schema (values below are synthetic):

```json
{
  "template_machine_id": "11111111111111111111111111111111",
  "template_ssh_fingerprints": ["SHA256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"],
  "clones": [
    {
      "name": "lab-a", "machine_id": "22222222222222222222222222222222",
      "ssh_fingerprints": ["SHA256:BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"],
      "cloud_init_done": true, "agent_active": true, "ssh_key_login": true
    },
    {
      "name": "lab-b", "machine_id": "33333333333333333333333333333333",
      "ssh_fingerprints": ["SHA256:CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC"],
      "cloud_init_done": true, "agent_active": true, "ssh_key_login": true
    }
  ]
}
```

```bash
python3 -m vm_lifecycle.template verify-clones --evidence local/clone-evidence.json
```

The checker rejects incomplete/not-ready records and duplicate identities. It
checks the supplied JSON only; passing synthetic records is **not live evidence**.
It cannot establish that an omitted key, user or network setting is safe.
Once real lab checks pass, select this template's VMID and cloud user in lifecycle
create specs. The lifecycle API runner still performs its own template guards;
it does not enforce the guest-evidence check or make a complete readiness claim.

## Upstream references

- [Proxmox cloud-init guide source](https://github.com/proxmox/pve-docs/blob/master/qm-cloud-init.adoc): guest image, cloud-init drive, per-clone SSH/network metadata.
- [cloud-init CLI](https://docs.cloud-init.io/en/latest/reference/cli.html): clean state and machine ID before cloning; check installed CLI flags in the lab.
- [Ubuntu 26.04 release cloud images](https://cloud-images.ubuntu.com/releases/resolute/release/): official image and signed checksum manifests; resolve a dated build rather than treating this moving alias as a pin.
- [Ansible support matrix](https://docs.ansible.com/projects/ansible/latest/reference_appendices/release_and_maintenance.html): Core 2.21 supports target Python 3.14.

These references inform the workflow; they do not establish compatibility or
successful deployment in your lab.
