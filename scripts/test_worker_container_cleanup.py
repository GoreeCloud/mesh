# SPDX-License-Identifier: Apache-2.0
"""Offline fixture cleanup contract; every daemon call is mocked."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch, call

spec = importlib.util.spec_from_file_location(
    "worker_fixture", Path(__file__).with_name("qualify-worker-container.py"))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

CID = "a" * 64
NONCE = "b" * 32
NAME = "gc-mesh-worker-fixture-" + NONCE
LIST = call("ps", "-aq", "--no-trunc", "--filter", "name=^/" + NAME + "$")
REMOVE = call("rm", "-f", CID)
VERIFY = call("ps", "-aq", "--no-trunc", "--filter", "id=" + CID)


def metadata(**overrides):
    return {"Id": CID, "Name": "/" + NAME, "Image": fixture.IMAGE,
            "Config": {"Labels": {"org.goreecloud.mesh.fixture": NONCE}},
            **overrides}


class CleanupTests(unittest.TestCase):
    def test_absent_is_noop(self):
        with patch.object(fixture, "docker", return_value="") as daemon:
            fixture.cleanup(NAME, NONCE)
            self.assertEqual(daemon.call_args_list, [LIST])

    def test_verified_removal(self):
        with patch.object(fixture, "docker", side_effect=[CID, "", ""]) as daemon, \
             patch.object(fixture, "inspect", return_value=metadata()) as inspect:
            fixture.cleanup(NAME, NONCE)
            inspect.assert_called_once_with(CID)
            self.assertEqual(daemon.call_args_list, [LIST, REMOVE, VERIFY])

    def test_ambiguous_listing_refused(self):
        for result in ("a" * 12, CID + "\n" + "c" * 64):
            with self.subTest(result=result), \
                 patch.object(fixture, "docker", return_value=result) as daemon, \
                 patch.object(fixture, "inspect") as inspect:
                with self.assertRaises(RuntimeError):
                    fixture.cleanup(NAME, NONCE)
                inspect.assert_not_called()
                self.assertEqual(daemon.call_args_list, [LIST])

    def test_mismatched_metadata_refused(self):
        for entry in (metadata(Id="c" * 64), metadata(Name="/other"),
                      metadata(Image="sha256:" + "c" * 64),
                      metadata(Config={"Labels": {}}),
                      metadata(Config={"Labels": None})):
            with self.subTest(entry=entry), \
                 patch.object(fixture, "docker", return_value=CID) as daemon, \
                 patch.object(fixture, "inspect", return_value=entry):
                with self.assertRaises(RuntimeError):
                    fixture.cleanup(NAME, NONCE)
                self.assertEqual(daemon.call_args_list, [LIST])

    def test_remaining_container_is_failure(self):
        with patch.object(fixture, "docker", side_effect=[CID, "", CID]) as daemon, \
             patch.object(fixture, "inspect", return_value=metadata()):
            with self.assertRaises(RuntimeError):
                fixture.cleanup(NAME, NONCE)
            self.assertEqual(daemon.call_args_list, [LIST, REMOVE, VERIFY])

    def test_inspection_error_does_not_remove(self):
        with patch.object(fixture, "docker", return_value=CID) as daemon, \
             patch.object(fixture, "inspect", side_effect=RuntimeError("unavailable")):
            with self.assertRaises(RuntimeError):
                fixture.cleanup(NAME, NONCE)
            self.assertEqual(daemon.call_args_list, [LIST])


if __name__ == "__main__":
    unittest.main()
