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

## External template trust

The lifecycle runner consumes an existing template; it does not prepare or seal
guests, verify an image publisher, scrub secrets or inspect clone SSH identities.
Use trusted templates and independently verify guest readiness. An API template
flag is not proof of image provenance or safe guest content. The separate optional
template project has its own guest-operation confirmations and security boundary.
