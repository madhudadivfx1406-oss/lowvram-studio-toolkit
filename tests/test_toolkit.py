import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from unittest.mock import patch

from lowvram_studio.cli import (
    ToolkitError, advice, checked_path, current_selection, detect_nvidia,
    file_sha256, get_local_json, inspect_file, install_recipes, main,
    parse_gpu_csv, read_catalog, recipe_for, scan, server_check, validate_rel,
)


def mini_preset():
    files = []
    for slot, path, content in (
        ("diffusion_model", "diffusion_models/test.gguf", b"GGUFmodel"),
        ("llm", "text_encoders/test.gguf", b"GGUFencoder"),
        ("vae", "vae/test.safetensors", b"vae-test"),
    ):
        files.append({"slot": slot, "path": path, "size": len(content),
                      "sha256": hashlib.sha256(content).hexdigest(), "content": content})
    return {"id": "test-preset", "name": "Test Model", "mode": "image",
            "size_multiple": 8, "model_url": "https://example.invalid/model",
            "license_note": "Test fixture", "files": files,
            "defaults": {"width": 512, "height": 512, "steps": 8},
            "features": [], "disabled_features": ["ref_images"]}


class ToolkitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.p = mini_preset()

    def tearDown(self):
        self.tmp.cleanup()

    def fixture(self):
        for f in self.p["files"]:
            dest = self.root / f["path"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(f["content"])

    def test_catalog_three_unique_presets(self):
        presets = read_catalog()
        self.assertEqual(len(presets), 3)
        self.assertEqual({p["mode"] for p in presets}, {"image", "video"})
        self.assertEqual(len({p["id"] for p in presets}), 3)

    def test_no_optional_components(self):
        for p in read_catalog():
            recipe = recipe_for(p)
            self.assertNotIn("llm_vision", recipe["models"])
            self.assertNotIn("tae", recipe["models"])
            self.assertEqual(len(recipe["slots"]), 3)
            self.assertTrue(all(s["required"] for s in recipe["slots"]))

    def test_video_legal_dimensions_and_frames(self):
        p = next(p for p in read_catalog() if p["mode"] == "video")
        d = p["defaults"]
        self.assertEqual(d["width"] % p["size_multiple"], 0)
        self.assertEqual(d["height"] % p["size_multiple"], 0)
        v = p["video_constraints"]
        self.assertEqual(d["video_frames"] % v["frame_step"], v["frame_offset"])
        self.assertIn("init_image", p["features"])

    def test_path_traversal(self):
        for path in ("/tmp/evil", "../secret", "a/../b", "C:/x", "a\\b",
                     "a//b", "./x", ""):
            with self.subTest(path=path), self.assertRaises(ToolkitError):
                validate_rel(path)

    def test_symlink_escape(self):
        with tempfile.TemporaryDirectory() as outside:
            try:
                (self.root / "link").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            with self.assertRaises(ToolkitError):
                checked_path(self.root, "link/escaped.gguf")

    def test_missing_files(self):
        result = scan(self.root, [self.p])
        self.assertFalse(result[0]["ready"])
        self.assertEqual(result[0]["files"][0]["status"], "missing")

    def test_correct_size_not_hash(self):
        self.fixture()
        result = scan(self.root, [self.p])
        self.assertTrue(result[0]["ready"])
        self.assertEqual(result[0]["files"][0]["status"], "size_match")
        self.assertFalse(result[0]["files"][0]["sha256_verified"])

    def test_hash_verification(self):
        self.fixture()
        result = scan(self.root, [self.p], verify_hash=True)
        self.assertTrue(result[0]["ready"])
        self.assertTrue(all(f["sha256_verified"] for f in result[0]["files"]))

    def test_size_mismatch(self):
        self.fixture()
        f = self.p["files"][0]
        (self.root / f["path"]).write_bytes(b"short")
        self.assertEqual(inspect_file(self.root, f)["status"], "size_mismatch")

    def test_same_size_corruption(self):
        self.fixture()
        f = self.p["files"][0]
        (self.root / f["path"]).write_bytes(b"X"*f["size"])
        self.assertEqual(inspect_file(self.root, f, True)["status"], "hash_mismatch")

    def test_recipe_dry_run_no_write(self):
        self.fixture()
        result = install_recipes(self.root, [self.p], write=False)
        self.assertEqual(result[0]["status"], "would_write")
        self.assertFalse((self.root / "recipes").exists())

    def test_recipe_write_and_repeat(self):
        self.fixture()
        self.assertEqual(install_recipes(self.root, [self.p], True, True)[0]["status"], "installed")
        target = self.root / "recipes/test-preset.json"
        self.assertEqual(json.loads(target.read_text()), recipe_for(self.p))
        previous = target.read_bytes()
        self.assertEqual(install_recipes(self.root, [self.p], True)[0]["status"], "already_installed")
        self.assertEqual(target.read_bytes(), previous)

    def test_recipe_conflict_preserved(self):
        self.fixture()
        target = self.root / "recipes/test-preset.json"
        target.parent.mkdir()
        target.write_text('{"user_edit":true}')
        self.assertEqual(install_recipes(self.root, [self.p], True)[0]["status"], "conflict")
        self.assertEqual(target.read_text(), '{"user_edit":true}')

    def test_no_recipe_for_missing_model(self):
        self.assertEqual(install_recipes(self.root, [self.p], True)[0]["status"],
                         "missing_or_invalid_components")
        self.assertFalse((self.root / "recipes").exists())

    def test_gpu_parser(self):
        gpu = parse_gpu_csv("0, NVIDIA Test, 8192, 1300\n1, broken, N/A, N/A\n")
        self.assertEqual(gpu[0]["available_mib"], 6892)
        self.assertEqual(len(gpu), 1)

    def test_gpu_busy_advice(self):
        gpu = {"status": "ok", "gpus": [{"index": 0, "name": "Test", "total_mib": 8192,
                                        "available_mib": 1000}]}
        self.assertIn("low on free VRAM", advice(gpu)[0])

    @patch("lowvram_studio.cli.shutil.which", return_value=None)
    def test_gpu_unavailable(self, _mock):
        self.assertEqual(detect_nvidia()["status"], "unavailable")

    def test_current_selection_detects_wrong_components(self):
        state = {"models": {"diffusion_model": self.p["files"][0]["path"],
                            "llm": "wrong.gguf", "llm_vision": "wrong.gguf",
                            "vae": self.p["files"][2]["path"]}}
        report = current_selection(state, [self.p])
        self.assertEqual(report["state"], "component_mismatch")
        self.assertEqual(report["incorrect_or_missing_slots"], ["llm"])
        self.assertEqual(report["extra_slots"], ["llm_vision"])

    def test_current_selection_match(self):
        state = {"models": recipe_for(self.p)["models"]}
        self.assertEqual(current_selection(state, [self.p])["state"], "components_match")

    @patch("lowvram_studio.cli.get_local_json")
    def test_server_catalog_and_selection(self, mock):
        mock.side_effect = [
            {"files": [{"id": f["path"]} for f in self.p["files"]], "errors": []},
            {"recipes": [{"id": self.p["id"]}], "errors": []},
            {"models": recipe_for(self.p)["models"]},
        ]
        result = server_check(8368, [self.p])
        self.assertTrue(result["presets"][0]["recipe_visible"])
        self.assertEqual(result["presets"][0]["missing_in_catalog"], [])
        self.assertEqual(result["current_selection"]["state"], "components_match")

    def test_loopback_http_and_redirect_rejection(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.endswith("recipes"):
                    response = b'{"recipes":[],"errors":[]}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(response)
                else:
                    self.send_response(302)
                    self.send_header("Location", "https://example.invalid/never-follow")
                    self.end_headers()
            def log_message(self, *args):
                pass
        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        except OSError:
            self.skipTest("Local loopback server unavailable in this environment.")
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            port = server.server_address[1]
            self.assertEqual(get_local_json(port, "recipes")["recipes"], [])
            with self.assertRaisesRegex(ToolkitError, "redirect"):
                get_local_json(port, "model-files")
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=2)

    def test_invalid_server_port_and_endpoint(self):
        for port, endpoint in ((0, "recipes"), (99999, "recipes"), (8368, "../evil")):
            with self.subTest(port=port), self.assertRaises(ToolkitError):
                get_local_json(port, endpoint)

    def test_real_cli_empty_scan_exit_code(self):
        result = subprocess.run(
            [sys.executable, "-m", "lowvram_studio", "scan", "--model-root",
             str(self.root), "--json"], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(json.loads(result.stdout)), 3)
        self.assertFalse(any(p["ready"] for p in json.loads(result.stdout)))

    def test_real_cli_help(self):
        result = subprocess.run([sys.executable, "-m", "lowvram_studio", "--help"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("server-check", result.stdout)

    def test_cli_invalid_preset(self):
        with contextlib.redirect_stderr(io.StringIO()):
            code = main(["scan", "--model-root", str(self.root), "--preset", "bad"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
