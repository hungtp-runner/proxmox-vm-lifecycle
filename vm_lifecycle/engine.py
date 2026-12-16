"""Pure planning plus bounded create/resize/delete orchestration for a lab."""

import ipaddress
import re
from decimal import Decimal

from .client import LifecycleError

MANAGED_TAG = "portfolio-managed"


def integer(value, label, minimum=1, maximum=999999999):
    if type(value) is not int or not minimum <= value <= maximum:
        raise LifecycleError(label + " must be an integer within allowed bounds")
    return value


def validate_spec(spec):
    if not isinstance(spec, dict):
        raise LifecycleError("Spec must be an object")
    common = {"action", "vmid", "node", "name"}
    action = spec.get("action")
    allowed = {
        "create": common | {"template_vmid", "storage", "pool", "address", "gateway", "dns", "domain", "cloud_user"},
        "resize": common | {"vcpus", "memory_mib", "disk_gib"},
        "delete": common,
    }
    if not isinstance(action, str) or action not in allowed or set(spec) - allowed[action]:
        raise LifecycleError("Unsupported action or unknown spec fields")
    integer(spec.get("vmid"), "vmid", 100)
    for field in ("node", "name"):
        value = spec.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,61}[a-z0-9]|[a-z]", value):
            raise LifecycleError(field + " must be a lowercase DNS label")
    if action == "create":
        integer(spec.get("template_vmid"), "template_vmid", 100)
        if spec["vmid"] == spec["template_vmid"]:
            raise LifecycleError("Target cannot be the template")
        for field in ("storage", "pool", "cloud_user", "domain"):
            value = spec.get(field)
            if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", value):
                raise LifecycleError("Invalid " + field)
        if any(not isinstance(spec.get(field), str) for field in ("address", "gateway", "dns")):
            raise LifecycleError("IPv4 network settings must be strings")
        try:
            address = ipaddress.IPv4Interface(spec["address"])
            gateway = ipaddress.IPv4Address(spec["gateway"])
            dns = ipaddress.IPv4Address(spec["dns"])
        except (ValueError, KeyError, TypeError, ipaddress.AddressValueError):
            raise LifecycleError("Invalid IPv4 network configuration") from None
        if (address.ip in (address.network.network_address, address.network.broadcast_address)
                or gateway not in address.network or gateway == address.ip
                or gateway in (address.network.network_address, address.network.broadcast_address)
                or address.ip.is_loopback or address.ip.is_multicast or address.ip.is_unspecified
                or dns.is_loopback or dns.is_multicast or dns.is_unspecified):
            raise LifecycleError("Unusable VM address, gateway or DNS")
    if action == "resize":
        if not set(spec).intersection({"vcpus", "memory_mib", "disk_gib"}):
            raise LifecycleError("At least one resize field is required")
        for field, lower, upper in (("vcpus", 1, 512), ("memory_mib", 256, 4194304), ("disk_gib", 1, 1048576)):
            if field in spec:
                integer(spec[field], field, lower, upper)
    return spec


def disk_gib(config):
    disk = config.get("scsi0", "")
    match = re.search(r"(?:^|,)size=(\d+(?:\.\d+)?)([KMGT]?)B?(?:,|$)", disk) if isinstance(disk, str) else None
    if not match:
        raise LifecycleError("Cannot determine scsi0 size")
    factor = {"": Decimal(1) / (1024 ** 3), "K": Decimal(1) / (1024 ** 2),
              "M": Decimal(1) / 1024, "G": Decimal(1), "T": Decimal(1024)}[match[2]]
    return Decimal(match[1]) * factor


def managed(spec, config):
    if not isinstance(config, dict):
        raise LifecycleError("Invalid VM config")
    if config.get("template", 0) not in (0, False):
        raise LifecycleError("Templates are never lifecycle targets")
    if config.get("name") != spec["name"] or MANAGED_TAG not in str(config.get("tags", "")).split(";"):
        raise LifecycleError("VM name or management tag does not match")
    if config.get("lock"):
        raise LifecycleError("VM is locked")


def cloud_config(spec):
    return {"ciuser": spec["cloud_user"], "ipconfig0": "ip=" + spec["address"] + ",gw=" + spec["gateway"],
            "nameserver": spec["dns"], "searchdomain": spec["domain"], "tags": MANAGED_TAG}


def plan(spec, observed):
    validate_spec(spec)
    if not isinstance(observed, dict) or "vm" not in observed:
        raise LifecycleError("Observed state must include vm (object or null)")
    config = observed["vm"]
    if config is not None and (not isinstance(config, dict) or not isinstance(observed.get("runtime"), dict)):
        raise LifecycleError("Existing VM state requires config and runtime objects")
    action = spec["action"]
    base = {"action": action, "vmid": spec["vmid"], "name": spec["name"], "steps": []}
    if action == "create":
        template = observed.get("template")
        if not isinstance(template, dict) or template.get("template") != 1 or template.get("lock"):
            raise LifecycleError("Source must be an unlocked template")
        if config is None:
            base["steps"] = ["clone", "configure-cloud-init", "start", "verify"]
        else:
            managed(spec, config)
            if any(config.get(k) != v for k, v in cloud_config(spec).items()) or observed.get("runtime", {}).get("status") != "running":
                raise LifecycleError("Existing target differs; inspect partial creation manually")
        return base
    if config is None:
        if action == "delete":
            return base
        raise LifecycleError("Resize target is absent")
    managed(spec, config)
    if action == "delete":
        if config.get("protection", 0) not in (0, False):
            raise LifecycleError("Protected VM must be reviewed manually")
        status = observed.get("runtime", {}).get("status")
        if status not in ("running", "stopped"):
            raise LifecycleError("Unknown VM power state")
        if status == "running":
            base["steps"].append("shutdown")
        base["steps"] += ["destroy", "verify-absent"]
    else:
        try:
            ceiling = int(config["cores"]) * int(config.get("sockets", 1))
            current_cpu = int(config.get("vcpus") or ceiling)
            current_memory = int(config["memory"])
        except (KeyError, TypeError, ValueError):
            raise LifecycleError("Cannot determine current resources") from None
        if not (0 < current_cpu <= ceiling and current_memory > 0):
            raise LifecycleError("Invalid current resource values")
        if "vcpus" in spec:
            if not current_cpu <= spec["vcpus"] <= ceiling:
                raise LifecycleError("CPU shrink or template topology change is not supported")
            if spec["vcpus"] > current_cpu:
                base["steps"].append("resize-cpu")
        if "memory_mib" in spec:
            if spec["memory_mib"] < current_memory:
                raise LifecycleError("Memory shrink is not supported")
            if spec["memory_mib"] > current_memory:
                base["steps"].append("resize-memory")
        if "disk_gib" in spec:
            current_disk = disk_gib(config)
            if spec["disk_gib"] < current_disk:
                raise LifecycleError("Disk shrink is not supported")
            if spec["disk_gib"] > current_disk:
                base["steps"].append("grow-disk")
        if base["steps"]:
            base["steps"].append("verify")
    return base


def vm_path(spec):
    return "/nodes/" + spec["node"] + "/qemu/" + str(spec["vmid"])


def observe(client, spec):
    validate_spec(spec)
    resources = client.request("GET", "/cluster/resources", {"type": "vm"})
    if not isinstance(resources, list):
        raise LifecycleError("Invalid cluster inventory")
    matches = [r for r in resources if isinstance(r, dict) and r.get("vmid") == spec["vmid"]]
    if len(matches) > 1:
        raise LifecycleError("Ambiguous VMID")
    observed = {"vm": None, "runtime": {}}
    if matches:
        if matches[0].get("node") != spec["node"] or matches[0].get("type") != "qemu":
            raise LifecycleError("VMID belongs to another node or resource type")
        observed["vm"] = client.request("GET", vm_path(spec) + "/config")
        observed["runtime"] = client.request("GET", vm_path(spec) + "/status/current")
    if spec["action"] == "create":
        template = dict(spec, vmid=spec["template_vmid"])
        observed["template"] = client.request("GET", vm_path(template) + "/config")
    return observed


def digest(config):
    value = config.get("digest")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise LifecycleError("Missing config digest; update aborted")
    return value


def execute(client, spec, confirmation):
    validate_spec(spec)
    if confirmation != spec["action"].upper() + "-" + str(spec["vmid"]):
        raise LifecycleError("Confirmation does not match action and VMID")
    observed = observe(client, spec)
    result = plan(spec, observed)
    if not result["steps"]:
        return dict(result, changed=False)
    path = vm_path(spec)
    if spec["action"] == "create":
        template = dict(spec, vmid=spec["template_vmid"])
        task = client.request("POST", vm_path(template) + "/clone", {
            "newid": spec["vmid"], "name": spec["name"], "full": 1, "storage": spec["storage"], "pool": spec["pool"],
        })
        client.wait_task(spec["node"], task)
        config = client.request("GET", path + "/config")
        if config.get("name") != spec["name"] or config.get("template", 0):
            raise LifecycleError("Unexpected clone identity; stopped before configuration")
        client.request("PUT", path + "/config", dict(cloud_config(spec), digest=digest(config)))
        task = client.request("POST", path + "/status/start")
        client.wait_task(spec["node"], task)
    elif spec["action"] == "resize":
        changes = {}
        if "resize-cpu" in result["steps"]:
            changes["vcpus"] = spec["vcpus"]
        if "resize-memory" in result["steps"]:
            changes["memory"] = spec["memory_mib"]
        if changes:
            client.request("PUT", path + "/config", dict(changes, digest=digest(observed["vm"])))
        if "grow-disk" in result["steps"]:
            # Re-read after CPU/RAM updates and reject concurrent identity/resource changes.
            current = observe(client, spec)
            remaining = plan(spec, current)
            if "grow-disk" in remaining["steps"]:
                task = client.request("PUT", path + "/resize", {
                    "disk": "scsi0", "size": str(spec["disk_gib"]) + "G", "digest": digest(current["vm"]),
                })
                client.wait_task(spec["node"], task)
    else:
        if "shutdown" in result["steps"]:
            task = client.request("POST", path + "/status/shutdown", {"timeout": 60, "forceStop": 0})
            client.wait_task(spec["node"], task)
        current = observe(client, spec)
        if current["vm"] is None:
            return dict(result, changed=True)
        plan(spec, current)
        if current["runtime"].get("status") != "stopped":
            raise LifecycleError("VM is still running; no forced stop or destroy performed")
        task = client.request("DELETE", path)
        client.wait_task(spec["node"], task)
    final = observe(client, spec)
    if spec["action"] == "delete":
        if final["vm"] is not None:
            raise LifecycleError("VM still exists after delete")
    elif plan(spec, final)["steps"]:
        raise LifecycleError("Final config differs from desired state; inspect partial operation")
    return dict(result, changed=True)
