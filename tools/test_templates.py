"""Unit tests validating the SRE engineering starter kit under templates/."""

import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"

EXPECTED_DOCS = (
    "01-prr-production-readiness.md",
    "02-slo-error-budget-policy.md",
    "03-blameless-postmortem.md",
    "04-incident-warroom-handover.md",
    "05-gameday-chaos-plan.md",
)

EXPECTED_YAML = (
    "prometheus-slo-burn-rate.yaml",
    "otel-collector-backpressure.yaml",
    "k8s-graceful-deployment.yaml",
)

HOME_PATH_RE = re.compile(r"/Users/[^/\s]+/|/home/[a-z][^/\s]*/")
BANNED_TERMS = ("公司内部", "我们公司", "我司", "内网")


def _find_go_binary():
    go_bin = shutil.which("go")
    if go_bin:
        return go_bin
    brew_go = Path("/opt/homebrew/bin/go")
    if brew_go.is_file() and os.access(brew_go, os.X_OK):
        return str(brew_go)
    return None


class TestTemplates(unittest.TestCase):
    def test_required_files_exist(self):
        self.assertTrue((TEMPLATES / "README.md").is_file())
        for name in EXPECTED_DOCS:
            p = TEMPLATES / "docs" / name
            self.assertTrue(p.is_file(), f"missing doc template: {name}")
            self.assertGreater(len(p.read_text(encoding="utf-8")), 800)
        for name in EXPECTED_YAML:
            p = TEMPLATES / "configs" / name
            self.assertTrue(p.is_file(), f"missing config template: {name}")
        go_dir = TEMPLATES / "configs" / "go-resilient-client"
        for name in ("go.mod", "main.go", "main_test.go"):
            self.assertTrue((go_dir / name).is_file(), f"missing Go file: {name}")

    def test_prometheus_burn_rate_invariants(self):
        text = (TEMPLATES / "configs" / "prometheus-slo-burn-rate.yaml").read_text(
            encoding="utf-8"
        )
        for rate in ("14.4 * 0.001", "6 * 0.001", "3 * 0.001", "1 * 0.001"):
            self.assertIn(rate, text, f"missing burn rate expression: {rate}")
        for win in ("5m", "30m", "1h", "2h", "6h", "1d", "3d"):
            self.assertIn(f"ratio_rate{win}", text, f"missing recording window: {win}")
        self.assertIn("severity: page", text)
        self.assertIn("severity: ticket", text)

    def test_otel_memory_limiter_first_in_every_pipeline(self):
        text = (TEMPLATES / "configs" / "otel-collector-backpressure.yaml").read_text(
            encoding="utf-8"
        )
        matches = re.findall(r"processors:\s*\[([^\]]+)\]", text)
        self.assertEqual(len(matches), 3, "expected traces, metrics, logs pipelines")
        for proc_list in matches:
            first = proc_list.split(",")[0].strip()
            self.assertEqual(
                first,
                "memory_limiter",
                f"memory_limiter must be first processor, got: {proc_list}",
            )
        self.assertIn("file_storage/spool", text)

    def test_k8s_graceful_shutdown_timing_invariant(self):
        text = (TEMPLATES / "configs" / "k8s-graceful-deployment.yaml").read_text(
            encoding="utf-8"
        )
        grace_m = re.search(r"terminationGracePeriodSeconds:\s*(\d+)", text)
        sleep_m = re.search(r"sleep\s+(\d+)", text)
        self.assertIsNotNone(grace_m, "missing terminationGracePeriodSeconds")
        self.assertIsNotNone(sleep_m, "missing preStop sleep duration")
        self.assertGreater(int(grace_m.group(1)), int(sleep_m.group(1)))
        self.assertIn("PodDisruptionBudget", text)
        self.assertIn("startupProbe:", text)
        self.assertIn("readinessProbe:", text)
        self.assertIn("livenessProbe:", text)

    def test_go_resilient_client_tests_pass(self):
        go_bin = _find_go_binary()
        if not go_bin:
            self.skipTest("go toolchain not installed on PATH")
        go_dir = TEMPLATES / "configs" / "go-resilient-client"
        proc = subprocess.run(
            [go_bin, "test", "-race", "-v", "./..."],
            cwd=str(go_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"go test failed:\n{proc.stdout}\n{proc.stderr}",
        )

    def test_no_home_paths_or_banned_terms(self):
        for path in sorted(TEMPLATES.rglob("*")):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(ROOT)
            self.assertIsNone(
                HOME_PATH_RE.search(text),
                f"hardcoded home path found in {rel}",
            )
            for term in BANNED_TERMS:
                self.assertNotIn(term, text, f"banned term {term!r} found in {rel}")


if __name__ == "__main__":
    unittest.main()
