"""Synthetic tests: fake oci module + fake env, no real account data."""
import importlib.util
import os
import sys
import types

# Fake oci SDK before importing the script (it reads config at import time).
oci = types.ModuleType("oci")
oci.retry = types.SimpleNamespace(NoneRetryStrategy=lambda: None)
oci.pagination = types.SimpleNamespace(
    list_call_get_all_results=lambda fn, **kw: types.SimpleNamespace(data=fn(**kw))
)
class ServiceError(Exception):
    def __init__(self, status=500, code="X", message="m"):
        self.status, self.code, self.message = status, code, message
oci.exceptions = types.SimpleNamespace(ServiceError=ServiceError, InvalidConfig=Exception)
sys.modules["oci"] = oci

os.environ.update({
    "OCI_USER_OCID": "ocid1.user.oc1..fake",
    "OCI_TENANCY_OCID": "ocid1.tenancy.oc1..fake",
    "OCI_FINGERPRINT": "aa:bb",
    "OCI_PRIVATE_KEY": "fake-key",
    "SSH_PUBLIC_KEY": "ssh-ed25519 AAAAfake",
})

spec = importlib.util.spec_from_file_location(
    "sniper", os.path.join(os.path.dirname(__file__), "..", "oracle_sniper.py"))
sniper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sniper)


def test_redact_hides_identifiers():
    out = sniper.redact("ocid1.instance.oc1..abc 1.2.3.4 me@example.com https://x.y/z")
    assert "abc" not in out and "1.2.3.4" not in out and "me@example.com" not in out


def test_parse_shapes_and_defaults():
    assert sniper.parse_shapes("2:12,1:6") == [(2.0, 12.0), (1.0, 6.0)]
    assert sniper.RETRY_INTERVAL == 90  # 60 caused repeated Oracle 429s


def test_env_int_rejects_garbage():
    os.environ["BOOT_VOLUME_GB"] = "not-a-number"
    try:
        sniper.env_int("BOOT_VOLUME_GB", 100)
        raise AssertionError("should have exited")
    except SystemExit:
        pass
    finally:
        del os.environ["BOOT_VOLUME_GB"]


def test_size_rotation():
    sizes = [(2, 12), (1, 6)]
    assert [sniper.size_for_attempt(sizes, i) for i in range(1, 5)] == sizes * 2
    assert sniper.size_for_attempt([(0, 0)], 3) == (0, 0)


def test_fault_domain_rotation():
    fds = ["FAULT-DOMAIN-1", "FAULT-DOMAIN-2", "FAULT-DOMAIN-3"]
    assert [sniper.fault_domain_for(fds, a) for a in (1, 2, 3, 4)] == fds + [fds[0]]
    assert sniper.fault_domain_for([], 1) is None


def test_a1_instance_exists():
    inst = lambda shape, state: types.SimpleNamespace(shape=shape, lifecycle_state=state)
    compute = types.SimpleNamespace(list_instances=lambda compartment_id: [
        inst("VM.Standard.E2.1.Micro", "RUNNING"),
        inst("VM.Standard.A1.Flex", "TERMINATED"),
    ])
    assert sniper.a1_instance_exists(compute) is False
    compute.list_instances = lambda compartment_id: [inst("VM.Standard.A1.Flex", "RUNNING")]
    assert sniper.a1_instance_exists(compute) is True


def test_send_email_unconfigured_returns_false():
    assert sniper.send_email("s", "b") is False


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
    print("ALL SYNTHETIC TESTS PASS")
