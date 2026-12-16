# Verification evidence

## Verified offline

Local verification after the repository split on 2026-12-16 uses Python 3.12.3
and Ansible Core 2.21.7. This repository contains 36 lifecycle tests only.
Template checks and guest playbooks moved to the independent
[proxmox-golden-templates](https://github.com/hungtp-runner/proxmox-golden-templates)
repository; their results are not counted as lifecycle test coverage.

- Validation, identity guards, resource planning, task handling and CLI boundaries
  are exercised with standard-library tests.
- An in-memory API double exercises create, resize, delete and failure paths,
  including partial create, protection changes and unresponsive shutdown.
- All three example specs produce offline plans.
- Ansible syntax check and the default offline playbook run without contacting
  Proxmox, with the offline play reporting `changed=0`.

Reproduce from the repo root:

```bash
python3 -m unittest discover -s tests -v
python3 -m vm_lifecycle plan --spec examples/create.json --state examples/absent-state.json
python3 -m vm_lifecycle plan --spec examples/resize.json --state examples/managed-state.json
python3 -m vm_lifecycle plan --spec examples/delete.json --state examples/managed-state.json
.venv/bin/ansible-playbook playbooks/lifecycle.yml --syntax-check
.venv/bin/ansible-playbook playbooks/lifecycle.yml
```

Install the optional controller environment first as described in README.
No template repository or guest-preparation dependency is needed for these checks.

## Live integration: pending

No Proxmox cluster, guest, directory server or cloud account is contacted during
these checks. API writes and successful task/readback outcomes in unit tests are
simulated, not deployment evidence.

Before recording live evidence, use a dedicated lab to verify template compatibility,
API version/privileges, config/disk digests, task results, cloud-init, power state
and guest resource behavior. Preserve synthetic inputs and sanitized readback
results. No production deployment, performance improvement or full identity
lifecycle claim is made for this portfolio snapshot.
