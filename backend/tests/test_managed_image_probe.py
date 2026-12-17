"""Exercise the OCI probe supervisor with a scripted CLI and a logical clock only."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import smoke_managed_images as smoke


CID = "c" * 64
MARKERS = "".join("probe:" + stage + "\n" for stage in smoke.NATIVE_STAGES)


class NativeProbeTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.calls = []
        self.cidfile_value = CID
        self.responses = {
            "run": (0, CID + "\n", ""),
            "wait": (0, "0\n", ""),
            "logs": (0, MARKERS, ""),
            "inspect": (0, "running 0 false\n", ""),
            "kill": (0, CID, ""),
            "rm": (0, CID, ""),
        }
        self.durations = {}
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.receipt = Path(self.folder.name) / "failure.json"
        for stub in (patch.object(smoke, "docker", self.transport),
                     patch.object(smoke, "time"), patch.object(subprocess, "run", side_effect=AssertionError)):
            stub.start()
            self.addCleanup(stub.stop)
        smoke.time.monotonic.side_effect = lambda: self.now

    def transport(self, *args, timeout, check):
        self.assertFalse(check)
        command = args[0]
        self.calls.append((args, timeout))
        if command == "run":
            self.assertIn("--detach", args)
            self.assertIn("--pull=never", args)
            self.assertEqual(timeout, 30)
            for flag, value in (("--network", "none"), ("--memory", "2g"), ("--cpus", "1")):
                self.assertEqual(args[args.index(flag) + 1], value)
            start = args.index("--cap-drop")
            self.assertEqual(args[start:start + len(smoke.SANDBOX)], smoke.SANDBOX)
            self.assertEqual(args[-3:-1], ("python", "-c"))
            self.assertIn("solver.solve(cp, 3)", args[-1])
            self.assertIn("hub._evaluate(cp, result['plan'])[2] != (2,)", args[-1])
            compile(args[-1], "probe", "exec")
            if self.cidfile_value is not None:
                Path(args[args.index("--cidfile") + 1]).write_text(self.cidfile_value, encoding="ascii")
        else:
            self.assertEqual(args[-1], CID)
        self.now += self.durations.get(command, 1)
        response = self.responses[command]
        if isinstance(response, BaseException):
            raise response
        return subprocess.CompletedProcess(args, *response)

    @property
    def commands(self):
        return [args[0] for args, _ in self.calls]

    def failure(self):
        with self.assertRaises(smoke.NativeProbeError) as raised:
            smoke.check_native("worker", "adapter_highs")
        self.assertEqual(self.commands.count("run"), 1)
        record = raised.exception.record
        self.assertEqual(record["status"], "FAIL")
        self.assertEqual(record["timeout_s"], 30)
        self.assertEqual(record["solver_argument_s"], 3)
        return record

    def test_original_envelope_and_all_four_native_modules(self):
        smoke.check_native_modules("worker", self.receipt)
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.commands, ["run", "wait", "logs", "rm"] * 4)
        for i, module in enumerate(("adapter_cpsat", "adapter_highs", "adapter_cg", "exact_engine")):
            group = self.calls[i*4:i*4+4]
            self.assertIn("import " + module + " as solver", group[0][0][-1])
            self.assertEqual([n for _, n in group], [30, 29, 28, 27])
            self.assertEqual(group[-1][0], ("rm", CID))

    def test_nonzero_container_exit_fails_even_with_valid_markers(self):
        self.responses["wait"] = (0, "137\n", "")
        record = self.failure()
        self.assertEqual((record["reason"], record["exit_code"]), ("process_exit", 137))
        self.assertEqual(self.calls[-1][0], ("rm", "-f", CID))

    def test_transport_exit_is_not_process_exit(self):
        self.responses["wait"] = (1, "0\n", "untrusted")
        self.assertEqual(self.failure()["phase"], "wait")

    def test_late_success_after_wait_timeout_never_receives_credit(self):
        self.responses["wait"] = subprocess.TimeoutExpired("docker", 29)
        self.responses["inspect"] = (0, "exited 0 false", "")
        record = self.failure()
        self.assertEqual(self.commands, ["run", "wait", "inspect", "logs", "rm"])
        self.assertEqual((record["phase"], record["reason"]), ("wait", "timeout"))
        self.assertEqual(record["last_marker"], "no_marker")
        self.assertEqual(record["post_failure_marker"], "verified")
        self.assertEqual(record["after_failure"]["exit_code"], 0)

    def test_stalled_wait_exports_only_allowlisted_state_and_coordinates(self):
        self.responses["wait"] = subprocess.TimeoutExpired("docker", 29)
        self.responses["logs"] = (0, "probe:python\nprobe:imports\nprobe:solve\n",
                                  'File "/app/optimization/adapter_highs.py", line 99 in solve\n'
                                  'File "/private/unrelated.py", line 7 in unrelated\nuntrusted')
        record = self.failure()
        self.assertEqual(self.commands, ["run", "wait", "inspect", "kill", "logs", "rm"])
        self.assertEqual(self.calls[3][0], ("kill", "--signal=USR1", CID))
        self.assertEqual(record["post_failure_frames"], [["optimization/adapter_highs.py", 99]])
        self.assertEqual(record["post_failure_marker"], "solve")
        for omitted in (CID, "untrusted", "unrelated", "/app/"):
            self.assertNotIn(omitted, json.dumps(record))

    def test_diagnostics_failure_does_not_hide_timeout_or_skip_cleanup(self):
        self.responses["wait"] = subprocess.TimeoutExpired("docker", 29)
        self.responses["inspect"] = subprocess.TimeoutExpired("docker", 2)
        record = self.failure()
        self.assertTrue(record["diagnostic_error"])
        self.assertEqual((record["reason"], record["cleanup"]), ("timeout", "removed"))

    def test_bad_or_missing_id_never_authorizes_cleanup(self):
        for fake in ("c" * 12, "not-a-container", None):
            with self.subTest(identity=fake):
                self.calls.clear()
                self.cidfile_value = fake
                self.assertEqual(self.failure()["cleanup"], "no_id")
                self.assertEqual(self.commands, ["run"])

    def test_id_disagreement_cannot_redirect_removal(self):
        self.responses["run"] = (0, "a" * 64, "")
        self.assertEqual(self.failure()["phase"], "start")
        self.assertEqual(self.calls[-1][0], ("rm", "-f", CID))

    def test_launch_timeout_cleans_only_recorded_id(self):
        self.responses["run"] = subprocess.TimeoutExpired("docker", 30)
        self.assertEqual(self.failure()["phase"], "start")
        self.assertEqual(self.commands, ["run", "rm"])

    def test_malformed_logs_and_unverified_exit_fail(self):
        for output in ("", "probe:verified\n", MARKERS * 2, MARKERS.replace("probe:verified", "incomplete")):
            with self.subTest(output=output):
                self.calls.clear()
                self.responses["logs"] = (0, output, "")
                self.assertEqual(self.failure()["reason"], "incomplete_markers")

    def test_no_new_window_for_cleanup(self):
        self.durations["rm"] = 27
        record = self.failure()
        self.assertEqual((record["reason"], record["phase"]), ("timeout", "remove"))
        self.assertEqual(self.commands.count("rm"), 1)

    def test_no_start_of_next_stage_after_deadline(self):
        self.durations["wait"] = 30
        record = self.failure()
        self.assertEqual((record["reason"], record["phase"]), ("timeout", "wait"))
        self.assertEqual(self.commands, ["run", "wait", "rm"])

    def test_expired_log_read_is_not_credited_or_attributed_to_removal(self):
        self.durations["logs"] = 28
        record = self.failure()
        self.assertEqual((record["reason"], record["phase"]), ("timeout", "logs"))
        self.assertEqual(record["last_marker"], "verified")
        self.assertEqual(self.calls[-1][0], ("rm", "-f", CID))

    def test_cleanup_error_is_terminal(self):
        self.responses["rm"] = (1, "", "untrusted")
        record = self.failure()
        self.assertEqual((record["phase"], record["cleanup"]), ("remove", "unconfirmed"))

    def test_first_failure_saved_before_outer_teardown(self):
        failed = smoke.NativeProbeError(dict(status="FAIL", module="adapter_highs", reason="timeout",
                                             phase="wait", last_marker="solve", cleanup="removed"))
        with patch.object(smoke, "check_native", side_effect=[None, failed]) as probe:
            with self.assertRaises(smoke.NativeProbeError):
                smoke.check_native_modules("worker", self.receipt)
        self.assertEqual([c.args[1] for c in probe.call_args_list], ["adapter_cpsat", "adapter_highs"])
        self.assertEqual(json.loads(self.receipt.read_text()), failed.record)

    def test_bad_revision_is_not_exported_and_valid_pin_is_retained(self):
        self.responses["run"] = subprocess.TimeoutExpired("docker", 30)
        with patch.dict(smoke.os.environ, {"EXPECTED_COMMIT": "not-a-pin"}):
            self.assertNotIn("expected_commit", self.failure())
        self.calls.clear()
        with patch.dict(smoke.os.environ, {"EXPECTED_COMMIT": "d" * 40}):
            self.assertEqual(self.failure()["expected_commit"], "d" * 40)

    def test_failed_smoke_cannot_leave_a_success_receipt(self):
        target = self.receipt.with_name("success.json")
        args = ["smoke", "--output", str(target), "--failure-output", str(self.receipt)]
        self.responses["wait"] = (0, "1\n", "")
        with patch("sys.argv", args), patch.object(smoke, "verify", smoke.check_native_modules):
            with self.assertRaises(smoke.NativeProbeError):
                smoke.main()
        self.assertFalse(target.exists())
        self.assertEqual(json.loads(self.receipt.read_text())["status"], "FAIL")
