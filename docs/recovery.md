# Partial-operation recovery

1. Stop retrying the request automatically. Capture the operation, target VMID,
   node, expected name and sanitized CLI outcome.
2. Inspect the task history and actual config in your lab Proxmox console.
   A timeout or lost HTTP response does not prove the remote operation failed.
3. Compare the VM name, management tag, template flag, protection, power state,
   pending config and disk capacity with the intended spec.

For a partial clone, verify the exact new VM and its disks before manually
completing configuration or removing it. The runner refuses to adopt a partial
target and does not delete one automatically after a failed create.

For a partial resize, inspect which config values were updated. Request only
remaining growth after updating your spec. Never shrink a volume to roll back;
check guest partitions/filesystems separately.

For failed shutdown/delete, inspect application shutdown blockers, task status,
HA/replication dependencies and protection. The runner does not force-stop,
remove protection, purge jobs or delete unreferenced disks. Resolve the specific
dependency manually under your lab's change procedure.

After resolving the issue, run `live-plan` again. Preserve relevant backups
before delete: once Proxmox destroys owned disks, this project provides no
undelete or backup restoration mechanism.
