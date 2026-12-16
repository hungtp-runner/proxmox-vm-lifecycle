import copy
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from vm_lifecycle.__main__ import main
from vm_lifecycle.client import Client, LifecycleError, NoRedirect
from vm_lifecycle.engine import cloud_config, disk_gib, execute, observe, plan, validate_spec

ROOT = Path(__file__).resolve().parents[1]


def example(name):
    return json.loads((ROOT / "examples" / (name + ".json")).read_text())


class FakeClient:
    """An in-memory API double; never inherits or opens an HTTP client."""

    def __init__(self, spec, absent=False):
        self.spec = spec
        self.vm = None if absent else example("managed-state")["vm"]
        self.runtime = {"status": "running"}
        self.calls = []
        self.waits = []
        self.keep_running = False
        self.protect_after_shutdown = False
        self.task_fails = False
        self.node = spec["node"]
        self.kind = "qemu"

    def request(self, method, path, params=None):
        params = params or {}
        self.calls.append((method, path, copy.deepcopy(params)))
        base = "/nodes/" + self.spec["node"] + "/qemu/" + str(self.spec["vmid"])
        if path == "/cluster/resources":
            return [] if self.vm is None else [{"vmid": self.spec["vmid"], "node": self.node, "type": self.kind}]
        if path.endswith("/9000/config"):
            return {"template": 1}
        if method == "GET" and path == base + "/config":
            return copy.deepcopy(self.vm)
        if method == "GET" and path == base + "/status/current":
            return copy.deepcopy(self.runtime)
        if method == "POST" and path.endswith("/clone"):
            self.vm = example("managed-state")["vm"]
            self.vm.pop("tags")
            self.runtime = {"status": "stopped"}
            return "UPID:clone"
        if method == "PUT" and path == base + "/config":
            if params.get("digest") != self.vm["digest"]:
                raise LifecycleError("Digest mismatch")
            self.vm.update({k: v for k, v in params.items() if k != "digest"})
            self.vm["digest"] = "b" * 40
            return None
        if method == "PUT" and path == base + "/resize":
            if params.get("digest") != self.vm["digest"]:
                raise LifecycleError("Digest mismatch")
            self.vm["scsi0"] = "local-lvm:demo,size=" + params["size"]
            return "UPID:resize"
        if method == "POST" and path.endswith("/status/start"):
            self.runtime = {"status": "running"}
            return "UPID:start"
        if method == "POST" and path.endswith("/status/shutdown"):
            if not self.keep_running:
                self.runtime = {"status": "stopped"}
            if self.protect_after_shutdown:
                self.vm["protection"] = 1
            return "UPID:shutdown"
        if method == "DELETE" and path == base:
            self.vm = None
            return "UPID:delete"
        raise AssertionError("Unexpected simulated API call: " + method + " " + path)

    def wait_task(self, node, task):
        self.waits.append(task)
        if self.task_fails:
            raise LifecycleError("Simulated task failure")


class PlanningTests(unittest.TestCase):
    def test_create_plan(self):
        result = plan(example("create"), example("absent-state"))
        self.assertEqual(result["steps"], ["clone", "configure-cloud-init", "start", "verify"])

    def test_resize_plan(self):
        self.assertEqual(plan(example("resize"), example("managed-state"))["steps"],
                         ["resize-cpu", "resize-memory", "grow-disk", "verify"])

    def test_delete_plan(self):
        self.assertEqual(plan(example("delete"), example("managed-state"))["steps"],
                         ["shutdown", "destroy", "verify-absent"])

    def test_absent_delete_is_noop(self):
        self.assertEqual(plan(example("delete"), example("absent-state"))["steps"], [])

    def test_absent_resize_fails(self):
        with self.assertRaises(LifecycleError):
            plan(example("resize"), example("absent-state"))

    def test_invalid_identifiers(self):
        for field, value in [("vmid", True), ("vmid", "9101"), ("vmid", 0), ("node", "pve/../other"),
                             ("name", "x; rm"), ("name", "a" * 64), ("action", []), ("action", "reboot")]:
            with self.subTest(field=field, value=value), self.assertRaises(LifecycleError):
                validate_spec(dict(example("delete"), **{field: value}))

    def test_unknown_fields_rejected(self):
        with self.assertRaises(LifecycleError):
            validate_spec(dict(example("create"), token="should-never-enter-a-spec"))

    def test_invalid_networks(self):
        for changes in ({"address": "999.1.1.1/24"}, {"gateway": "198.51.100.1"},
                        {"gateway": "192.0.2.10"}, {"address": "192.0.2.0/24"},
                        {"address": "192.0.2.255/24"}, {"gateway": "192.0.2.255"},
                        {"dns": "127.0.0.1"}, {"dns": 123}, {"address": "::1/64"}):
            with self.subTest(changes=changes), self.assertRaises(LifecycleError):
                validate_spec(dict(example("create"), **changes))

    def test_template_cannot_be_target(self):
        with self.assertRaises(LifecycleError):
            validate_spec(dict(example("create"), vmid=9000))

    def test_source_template_required(self):
        with self.assertRaises(LifecycleError):
            plan(example("create"), {"vm": None, "template": {"template": 0}})

    def test_wrong_name_tag_template_and_lock_are_rejected(self):
        for changes in ({"name": "another-vm"}, {"tags": "unmanaged"}, {"tags": "not-portfolio-managed"},
                        {"template": 1}, {"lock": "backup"}):
            state = example("managed-state")
            state["vm"].update(changes)
            with self.subTest(changes=changes), self.assertRaises(LifecycleError):
                plan(example("delete"), state)

    def test_protected_delete_rejected(self):
        state = example("managed-state"); state["vm"]["protection"] = 1
        with self.assertRaises(LifecycleError):
            plan(example("delete"), state)

    def test_unknown_runtime_rejected(self):
        state = example("managed-state"); state["runtime"] = {"status": "paused"}
        with self.assertRaises(LifecycleError):
            plan(example("delete"), state)

    def test_shrink_and_cpu_topology_change_rejected(self):
        for changes in ({"vcpus": 1}, {"vcpus": 17}, {"memory_mib": 1024}, {"disk_gib": 10}):
            with self.subTest(changes=changes), self.assertRaises(LifecycleError):
                plan(dict(example("resize"), **changes), example("managed-state"))

    def test_disk_units(self):
        for raw, expected in [("20G", 20), ("20480M", 20), ("0.5T", 512), ("21474836480", 20)]:
            with self.subTest(raw=raw):
                self.assertEqual(disk_gib({"scsi0": "disk,size=" + raw}), expected)

    def test_unknown_disk_size_is_not_assumed(self):
        with self.assertRaises(LifecycleError):
            disk_gib({"scsi0": "disk,size=invalid"})

    def test_resize_noop(self):
        spec = dict(example("resize"), vcpus=2, memory_mib=2048, disk_gib=20)
        self.assertEqual(plan(spec, example("managed-state"))["steps"], [])

    def test_create_existing_exact_state_is_noop(self):
        spec = example("create"); state = example("managed-state")
        state["template"] = {"template": 1}; state["vm"].update(cloud_config(spec))
        self.assertEqual(plan(spec, state)["steps"], [])

    def test_partial_create_is_not_adopted(self):
        state = example("managed-state"); state["template"] = {"template": 1}
        with self.assertRaises(LifecycleError):
            plan(example("create"), state)


class ExecutionTests(unittest.TestCase):
    def test_confirmation_required_before_api_access(self):
        client = FakeClient(example("delete"))
        with self.assertRaises(LifecycleError):
            execute(client, example("delete"), "DELETE-9999")
        self.assertEqual(client.calls, [])

    def test_create_sequence_and_readback(self):
        client = FakeClient(example("create"), absent=True)
        result = execute(client, example("create"), "CREATE-9101")
        self.assertTrue(result["changed"])
        writes = [(method, path) for method, path, _ in client.calls if method != "GET"]
        self.assertEqual([m for m, _ in writes], ["POST", "PUT", "POST"])
        self.assertEqual(client.waits, ["UPID:clone", "UPID:start"])
        self.assertEqual(client.vm["name"], "lab-web-01")
        clone_params = next(p for m, path, p in client.calls if path.endswith('/clone'))
        self.assertEqual(clone_params['pool'], 'lab-pool')

    def test_create_failure_never_automatically_deletes_partial_vm(self):
        client = FakeClient(example("create"), absent=True); client.task_fails = True
        with self.assertRaises(LifecycleError):
            execute(client, example("create"), "CREATE-9101")
        self.assertFalse(any(method == "DELETE" for method, _, _ in client.calls))

    def test_resize_uses_absolute_gib_and_vcpus(self):
        client = FakeClient(example("resize"))
        self.assertTrue(execute(client, example("resize"), "RESIZE-9101")["changed"])
        updates = [params for method, path, params in client.calls if method == "PUT" and path.endswith("/config")]
        self.assertEqual(updates[0]["vcpus"], 4)
        self.assertNotIn("cores", updates[0])
        disk_update = next(p for m, path, p in client.calls if path.endswith("/resize") and m == "PUT")
        self.assertEqual(disk_update["size"], "40G")
        self.assertEqual(disk_update["digest"], "b" * 40)

    def test_missing_digest_blocks_config_write(self):
        client = FakeClient(example("resize")); client.vm.pop("digest")
        with self.assertRaises(LifecycleError):
            execute(client, example("resize"), "RESIZE-9101")
        self.assertFalse(any(method != "GET" for method, _, _ in client.calls))

    def test_readback_mismatch_is_not_reported_as_success(self):
        spec = {k: v for k, v in example('resize').items() if k != 'disk_gib'}
        client = FakeClient(spec)
        request = client.request

        def ignore_config_write(method, path, params=None):
            if method == 'PUT' and path.endswith('/config'):
                return None
            return request(method, path, params)

        client.request = ignore_config_write
        with self.assertRaises(LifecycleError):
            execute(client, spec, 'RESIZE-9101')

    def test_delete_uses_shutdown_and_verifies_absence(self):
        client = FakeClient(example("delete"))
        self.assertTrue(execute(client, example("delete"), "DELETE-9101")["changed"])
        self.assertEqual(client.waits, ["UPID:shutdown", "UPID:delete"])
        self.assertIsNone(client.vm)

    def test_unresponsive_vm_is_not_force_stopped(self):
        client = FakeClient(example("delete")); client.keep_running = True
        with self.assertRaises(LifecycleError):
            execute(client, example("delete"), "DELETE-9101")
        self.assertFalse(any(method == "DELETE" or path.endswith("/stop") for method, path, _ in client.calls))

    def test_new_protection_flag_blocks_destroy(self):
        client = FakeClient(example("delete")); client.protect_after_shutdown = True
        with self.assertRaises(LifecycleError):
            execute(client, example("delete"), "DELETE-9101")
        self.assertFalse(any(method == "DELETE" for method, _, _ in client.calls))

    def test_absent_delete_performs_no_mutation(self):
        client = FakeClient(example("delete"), absent=True)
        self.assertFalse(execute(client, example("delete"), "DELETE-9101")["changed"])
        self.assertTrue(all(method == "GET" for method, _, _ in client.calls))

    def test_node_mismatch_and_lxc_are_rejected(self):
        for attribute, value in [("node", "another-node"), ("kind", "lxc")]:
            client = FakeClient(example("delete")); setattr(client, attribute, value)
            with self.subTest(attribute=attribute), self.assertRaises(LifecycleError):
                observe(client, example("delete"))


class BoundaryTests(unittest.TestCase):
    def test_https_and_valid_token_identity_required(self):
        for url, token in [("http://lab.example.com", "demo@pve!runner"),
                           ("https://user:pass@lab.example.com", "demo@pve!runner"),
                           ("https://lab.example.com/path", "demo@pve!runner"),
                           ("https://lab.example.com", "bad\nheader")]:
            with self.subTest(url=url), self.assertRaises(LifecycleError):
                Client(url, token, "mock-secret")

    def test_redirect_cannot_forward_token(self):
        with self.assertRaises(LifecycleError):
            NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.example.com")

    def test_task_failure_and_malformed_id(self):
        client = object.__new__(Client)
        client.request = lambda *args: {"status": "stopped", "exitstatus": "ERROR"}
        with self.assertRaises(LifecycleError):
            client.wait_task("pve-lab", "UPID:demo")
        with self.assertRaises(LifecycleError):
            client.wait_task("pve-lab", None)

    def test_task_timeout_does_not_cancel_remote_work(self):
        client = object.__new__(Client)
        client.request = lambda *args: {"status": "running"}
        with self.assertRaises(LifecycleError):
            client.wait_task("pve-lab", "UPID:demo", timeout=0)

    def test_offline_cli_never_constructs_client(self):
        with patch("vm_lifecycle.__main__.Client.from_environment", side_effect=AssertionError("network")), patch("sys.stdout", new_callable=io.StringIO) as out:
            code = main(["plan", "--spec", str(ROOT / "examples/create.json"), "--state", str(ROOT / "examples/absent-state.json")])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["vmid"], 9101)

    def test_execute_cli_refuses_missing_confirmation_before_credentials(self):
        with patch("vm_lifecycle.__main__.Client.from_environment", side_effect=AssertionError("credentials")), patch("sys.stderr", new_callable=io.StringIO):
            code = main(["execute", "--spec", str(ROOT / "examples/delete.json")])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
