# Security boundaries

Use a dedicated lab and a privilege-separated token restricted to the intended
templates, VMs and storage. API credentials are read only from the process environment;
config specs and examples never contain secrets. Protect the controller account,
CA files and environment from other users. Do not commit `.env`, inventory exports,
SSH keys, company playbooks, internal endpoints or service-account JSON.

TLS verification stays enabled. Redirects are rejected to prevent forwarding
the token to a redirected destination. HTTP errors expose a status code, not a
server response body; CLI failures avoid printing credentials or tracebacks.

Mutations require exact ACTION-VMID confirmation. Existing targets must match
the expected name and management tag. Protected delete targets and templates
are refused. Tags and confirmations are operator guardrails, not authorization:
API permissions are the authority, and anyone holding the token may have powers
beyond this CLI.

Digest checks protect specific config writes, not an entire multi-step workflow.
External administrators, hidden inventory, VMID reuse and time-of-check races can
still affect outcomes. There is no distributed lock, automatic backup, rollback,
guest-agent identity attestation or recovery service.

This example has offline regression tests, not a production security assessment.
Use sanitized reports with synthetic VM identities when reporting issues.

## Guest template operations

The template companion has a separate trust boundary from the API runner.
`template-plan.yml` and the Python template CLI are offline. The optional guest
playbook connects only after explicit controller guards; the selected guest must
match the expected machine ID and supported OS/virtualization profile before
writes. Root-capable guest SSH/sudo access is required. Confirmation and a
preparation marker are operator safeguards, not authorization or Proxmox identity
attestation. Do not bypass guards using task-start/tag tricks or untrusted variables.

Sealing clears selected access/identity/network state; it is destructive and not
atomic. Use only a disposable builder with console access. Neither a checksum nor
supplied JSON clone evidence proves image provenance, absence of secrets, guest
security or live readiness. Never clone a prepared image containing company
accounts, bootstrap credentials, private SSH keys or directory enrollment state.
