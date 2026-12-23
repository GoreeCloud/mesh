"""Offline safety tests for the optional GoreeCloud VPS service CLI."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPT = Path(os.environ.get("GC_CLI_BIN", str(Path(__file__).with_name("gc-services.py"))))
loader = importlib.machinery.SourceFileLoader("gc_services_under_test", str(SCRIPT))
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
loader.exec_module(mod)

class CLIContractTests(unittest.TestCase):
    def test_api_prefix_enforcement(self):
        self.assertEqual(mod.checked_path("adguard", "/control/querylog?limit=10"), "/control/querylog?limit=10")
        self.assertEqual(mod.checked_path("opencloud", "/graph/v1.0/me/drives"), "/graph/v1.0/me/drives")
        self.assertEqual(mod.checked_path("adguard", "/control/status"), "/control/status")
        for service, path in [
            ("adguard", "https://attacker.invalid/control/status"),
            ("adguard", "//attacker.invalid/control/status"),
            ("adguard", "/control/../../admin"),
            ("adguard", "/control/%2e%2e/admin"),
            ("adguard", "/control/%252e%252e/admin"),
            ("adguard", "/control/%2f%2fevil"),
            ("adguard", "/control/status#fragment"),
            ("opencloud", "/graph/v2.0/me"),
            ("opencloud", "/control/status"),
            ("adguard", "/api/v1/projects"),
        ]:
            with self.subTest(service=service, path=path), self.assertRaises(SystemExit):
                mod.checked_path(service, path)

    def test_removed_services_are_refused(self):
        for service in ("paperless", "paperless-ngx", "vikunja", "docmost", "mitra", "plane"):
            for table in (mod.SERVICES, mod.STATUS, mod.CATALOG, mod.ALIASES, mod.PROBES, mod.NATIVE):
                self.assertNotIn(service, table)
            for command in (["api", service, "GET", "/api/"], ["login", service],
                            ["service", "health", service], ["transfer", service, "upload"]):
                with self.subTest(command=command):
                    cp = subprocess.run([sys.executable, str(SCRIPT), *command],
                                        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
                    self.assertNotEqual(cp.returncode, 0)

    def test_mutation_requires_confirm_before_loading_credential(self):
        cp = subprocess.run([sys.executable, str(SCRIPT), "api", "adguard", "POST",
                             "/control/filtering/refresh"],
                            capture_output=True, text=True, timeout=5)
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("Writes require --confirm-write", cp.stderr)

    def test_caddy_reload_requires_confirm(self):
        cp = subprocess.run([sys.executable, str(SCRIPT), "caddy", "reload"],
                            capture_output=True, text=True, timeout=5)
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("requires --confirm-write", cp.stderr)

    def test_login_requires_private_terminal(self):
        cp = subprocess.run([sys.executable, str(SCRIPT), "login", "opencloud"],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("private interactive VPS terminal", cp.stderr)

    def test_api_dry_run_without_credentials(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, XDG_CONFIG_HOME=tmp)
            cp = subprocess.run([sys.executable, str(SCRIPT), "api", "adguard", "POST",
                                 "/control/filtering/refresh", "--dry-run"],
                                env=env, capture_output=True, text=True, timeout=5)
            self.assertEqual(cp.returncode, 0)
            self.assertIn("no request sent", cp.stdout)
            cp = subprocess.run([sys.executable, str(SCRIPT), "api", "adguard", "POST",
                                 "/control/%252e%252e/admin", "--dry-run"],
                                env=env, capture_output=True, text=True, timeout=5)
            self.assertNotEqual(cp.returncode, 0)

    def test_private_api_output_is_opt_in(self):
        cp = subprocess.run([sys.executable, str(SCRIPT), "api", "--help"],
                            capture_output=True, text=True, timeout=5)
        self.assertEqual(cp.returncode, 0)
        self.assertIn("--show-data", cp.stdout)
        self.assertIn("--output", cp.stdout)

    def test_no_automatic_redirects(self):
        obj = mod.NoRedirect()
        with self.assertRaises(Exception):
            obj.redirect_request(None, None, 302, "Moved", {}, "https://attacker.invalid")

    def test_auth_check_without_credential_fails_closed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, XDG_CONFIG_HOME=tmp)
            cp = subprocess.run([sys.executable, str(SCRIPT), "auth-check", "adguard"],
                                env=env, capture_output=True, text=True, timeout=5)
            self.assertNotEqual(cp.returncode, 0)
            self.assertIn("No private credential", cp.stderr)

if __name__ == "__main__":
    unittest.main()
