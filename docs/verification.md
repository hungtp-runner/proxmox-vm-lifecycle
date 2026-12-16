# Verification evidence

## Verified offline

Local verification on 2026-12-16 for the Ubuntu 26.04 profile: 57 tests passed
(36 existing lifecycle checks, 15 template checks, 6 real Ansible controller-only
negative guard checks), using Python 3.12.3 and Ansible Core 2.21.7.
Guest prepare/seal tasks themselves were **not executed**.

- Python 3.12 standard-library unit tests for validation, identity guards,
  resource planning, task handling and CLI boundaries.
- An in-memory API double exercises create, resize, delete and failure paths,
  including partial create, protection changes and unresponsive shutdown.
- All three example specs produce the documented offline plan.
- Ansible Core 2.21.7 syntax check passes, and the default offline playbook
  completes successfully with `changed=0`.
- Template manifest planning does not start a process or connect to an API;
  actual local temporary image bytes are hashed, including mismatch/empty/link cases.
- Synthetic clone records exercise duplicate machine IDs/host keys and readiness
  rejection. These are supplied-record checks, not guest observations.
- Template Ansible plan runs normally and in check mode with `changed=0`;
  guest playbook syntax passes. Disabled mode, missing opt-in, multiple targets,
  wrong confirmation, missing expected identity and attempted seal under check
  mode fail before guest fact gathering.

Reproduce from the repo root:

```bash
python3 -m unittest discover -s tests -v
python3 -m vm_lifecycle plan --spec examples/create.json --state examples/absent-state.json
python3 -m vm_lifecycle plan --spec examples/resize.json --state examples/managed-state.json
python3 -m vm_lifecycle plan --spec examples/delete.json --state examples/managed-state.json
.venv/bin/ansible-playbook playbooks/lifecycle.yml --syntax-check
.venv/bin/ansible-playbook playbooks/lifecycle.yml
python3 -m vm_lifecycle.template plan --spec examples/template.json
.venv/bin/ansible-playbook playbooks/template-plan.yml
.venv/bin/ansible-playbook playbooks/template-plan.yml --check
.venv/bin/ansible-playbook playbooks/template-guest.yml --syntax-check
# Include the optional Ansible binary on PATH to run all six guard tests:
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover -s tests -v
```

The optional Ansible environment must be installed first as described in README.
Core 2.21 replaces the former 2.17 portfolio pin to support Ubuntu 26.04's
target Python 3.14. The target interpreter and guest OS were not run in these
local tests: controller compatibility is not live guest integration evidence.
Without an Ansible binary on PATH, six guard tests explicitly skip rather than
pretending to test guest safety. CI installs the controller before the test suite.

## Live integration: pending

No Proxmox cluster, guest, directory server or cloud account was contacted during
this verification. API writes and successful task/readback outcomes in unit tests
are simulated, not deployment evidence.
Template image import, guest package/service behavior, seal results, first-boot
identity regeneration, SSH authentication policy and two-clone readiness remain
pending live lab verification. No production template was modified.

Before recording live evidence, use a dedicated lab to verify template compatibility,
API version/privileges, config/disk digests, task results, cloud-init, power state
and guest resource behavior. Preserve synthetic inputs and sanitized readback
results. No production deployment, performance improvement or full identity
lifecycle claim is made for this portfolio snapshot.
