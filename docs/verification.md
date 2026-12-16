# Verification evidence

## Verified offline

- Python 3.12 standard-library unit tests for validation, identity guards,
  resource planning, task handling and CLI boundaries.
- An in-memory API double exercises create, resize, delete and failure paths,
  including partial create, protection changes and unresponsive shutdown.
- All three example specs produce the documented offline plan.
- Ansible Core 2.17.14 syntax check passes, and the default offline playbook
  completes successfully with `changed=0`.

Reproduce from the repo root:

```bash
python3 -m unittest discover -s tests -v
python3 -m vm_lifecycle plan --spec examples/create.json --state examples/absent-state.json
python3 -m vm_lifecycle plan --spec examples/resize.json --state examples/managed-state.json
python3 -m vm_lifecycle plan --spec examples/delete.json --state examples/managed-state.json
.venv/bin/ansible-playbook playbooks/lifecycle.yml --syntax-check
.venv/bin/ansible-playbook playbooks/lifecycle.yml
```

The optional Ansible environment must be installed first as described in README.

## Live integration: pending

No Proxmox cluster, guest, directory server or cloud account was contacted during
this verification. API writes and successful task/readback outcomes in unit tests
are simulated, not deployment evidence.

Before recording live evidence, use a dedicated lab to verify template compatibility,
API version/privileges, config/disk digests, task results, cloud-init, power state
and guest resource behavior. Preserve synthetic inputs and sanitized readback
results. No production deployment, performance improvement or full identity
lifecycle claim is made for this portfolio snapshot.
