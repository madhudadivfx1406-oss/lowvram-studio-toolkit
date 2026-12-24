"""Dependency-free, offline-first diagnostics and recipe generation."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from typing import Any
from urllib.error import URLError
from urllib.request import (
    HTTPRedirectHandler, ProxyHandler, Request, build_opener,
)

from . import __version__

MAX_RESPONSE = 8 * 1024 * 1024
PRESET_PATH = Path(__file__).with_name("presets.json")


class ToolkitError(Exception):
    """An expected, actionable problem."""


def read_catalog(path: Path = PRESET_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or not isinstance(data.get("presets"), list):
        raise ToolkitError("Unsupported preset catalog.")
    presets = data["presets"]
    ids: set[str] = set()
    for preset in presets:
        pid = preset["id"]
        if not re.fullmatch(r"[a-z0-9_-]{1,80}", pid) or pid in ids:
            raise ToolkitError("Invalid or duplicate preset ID.")
        ids.add(pid)
        slots: set[str] = set()
        for file in preset["files"]:
            validate_rel(file["path"])
            if file["slot"] in slots:
                raise ToolkitError(f"Duplicate slot in {pid}.")
            slots.add(file["slot"])
            if not isinstance(file["size"], int) or file["size"] <= 0:
                raise ToolkitError(f"Invalid file size in {pid}.")
            if not re.fullmatch(r"[a-f0-9]{64}", file["sha256"]):
                raise ToolkitError(f"Invalid SHA-256 in {pid}.")
        if not {"diffusion_model", "vae"} <= slots:
            raise ToolkitError(f"Missing required model or VAE in {pid}.")
    return presets


def validate_rel(raw: str) -> PurePosixPath:
    # Reject both Windows and POSIX escape syntax, regardless of host OS.
    if not isinstance(raw, str) or not raw or "\\" in raw or ":" in raw:
        raise ToolkitError(f"Unsafe relative path: {raw!r}")
    parts = raw.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ToolkitError(f"Unsafe relative path: {raw!r}")
    p = PurePosixPath(raw)
    if p.is_absolute():
        raise ToolkitError(f"Unsafe relative path: {raw!r}")
    return p


def checked_path(root: Path, relative: str) -> Path:
    """Return a path inside root, rejecting links that lead outside."""
    rel = validate_rel(relative)
    root = root.resolve()
    candidate = root.joinpath(*rel.parts)
    try:
        candidate.resolve().relative_to(root)
    except (ValueError, OSError, RuntimeError) as exc:
        raise ToolkitError(f"Path escapes the model root: {relative}") from exc
    return candidate


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inspect_file(
    root: Path, expected: dict[str, Any], verify_hash: bool = False
) -> dict[str, Any]:
    result = {"path": expected["path"], "slot": expected["slot"],
              "expected_bytes": expected["size"], "actual_bytes": None,
              "status": "missing", "sha256_verified": False}
    try:
        path = checked_path(root, expected["path"])
        if not path.is_file():
            return result
        actual = path.stat().st_size
        result["actual_bytes"] = actual
        if actual != expected["size"]:
            result["status"] = "size_mismatch"
        elif verify_hash:
            if file_sha256(path) == expected["sha256"]:
                result.update(status="verified", sha256_verified=True)
            else:
                result["status"] = "hash_mismatch"
        else:
            result["status"] = "size_match"
    except (OSError, ToolkitError) as exc:
        result.update(status="unreadable", error=str(exc))
    return result


def scan(root: Path, presets: list[dict[str, Any]], verify_hash=False) -> list[dict]:
    checks = []
    for preset in presets:
        files = [inspect_file(root, file, verify_hash) for file in preset["files"]]
        ready = all(file["status"] in ("size_match", "verified") for file in files)
        checks.append({"id": preset["id"], "name": preset["name"],
                       "mode": preset["mode"], "ready": ready,
                       "license_note": preset["license_note"],
                       "files": files})
    return checks


def recipe_for(preset: dict[str, Any]) -> dict[str, Any]:
    description = (
        "Exact components preselected. Text-to-image only; no optional vision/TAE."
        if preset["mode"] == "image" else
        "Text-to-video or start-image-to-video. Begin with short, low-resolution clips."
    )
    recipe = {
        "schema_version": 1,
        "id": preset["id"],
        "name": f"LowVRAM - {preset['name']}",
        "description": description,
        "size_multiple": preset["size_multiple"],
        "model_url": preset["model_url"],
        "slots": [{"id": file["slot"], "required": True}
                  for file in preset["files"]],
        "models": {file["slot"]: file["path"] for file in preset["files"]},
        "defaults": preset["defaults"],
        "features": preset["features"],
        "disabled_features": preset["disabled_features"],
    }
    if "video_constraints" in preset:
        recipe["video_constraints"] = preset["video_constraints"]
    return recipe


def install_recipes(root: Path, presets: list[dict[str, Any]], write: bool,
                    verify_hash: bool = False) -> list[dict[str, Any]]:
    """Plan or write only recipes with complete model files. Never overwrite."""
    results = []
    for preset, check in zip(presets, scan(root, presets, verify_hash)):
        relative = f"recipes/{preset['id']}.json"
        result = {"id": preset["id"], "path": relative}
        if not check["ready"]:
            results.append({**result, "status": "missing_or_invalid_components",
                            "components": check["files"]})
            continue
        recipe = recipe_for(preset)
        raw = json.dumps(recipe, ensure_ascii=False, indent=2) + "\n"
        try:
            target = checked_path(root, relative)
            if target.is_symlink():
                raise ToolkitError("Refusing to write through a recipe symlink.")
            if target.exists():
                try:
                    same = json.loads(target.read_text(encoding="utf-8")) == recipe
                except (ValueError, OSError):
                    same = False
                result["status"] = "already_installed" if same else "conflict"
            elif not write:
                result["status"] = "would_write"
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                # Recheck after mkdir and use exclusive creation (no overwrite).
                target = checked_path(root, relative)
                if target.is_symlink():
                    raise ToolkitError("Refusing to write through a recipe symlink.")
                with target.open("x", encoding="utf-8", newline="\n") as handle:
                    handle.write(raw)
                result["status"] = "installed"
        except (OSError, ToolkitError) as exc:
            result.update(status="error", error=str(exc))
        results.append(result)
    return results


def parse_gpu_csv(raw: str) -> list[dict[str, Any]]:
    gpus = []
    for row in csv.reader(raw.splitlines(), skipinitialspace=True):
        if len(row) != 4:
            continue
        index, name, total, used = (value.strip() for value in row)
        try:
            total_mib, used_mib = int(total), int(used)
            if not (0 <= used_mib <= total_mib):
                continue
            gpus.append({"index": int(index), "name": name, "total_mib": total_mib,
                         "used_mib": used_mib, "available_mib": total_mib-used_mib})
        except ValueError:
            continue
    return gpus


def detect_nvidia() -> dict:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"status": "unavailable", "gpus": []}
    try:
        proc = subprocess.run(
            [exe, "--query-gpu=index,name,memory.total,memory.used",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=True,
        )
        gpus = parse_gpu_csv(proc.stdout)
        return {"status": "ok" if gpus else "unavailable", "gpus": gpus}
    except (OSError, subprocess.SubprocessError):
        return {"status": "unavailable", "gpus": []}


def advice(gpu: dict[str, Any]) -> list[str]:
    """Conservative starting points, not promised memory guarantees."""
    if gpu.get("status") != "ok":
        return ["GPU memory could not be queried. Check your backend before rendering."]
    notes = []
    for dev in gpu["gpus"]:
        avail, total = dev["available_mib"], dev["total_mib"]
        prefix = f"GPU {dev['index']} ({dev['name']}):"
        if total < 6000:
            notes.append(f"{prefix} below the tested target class; start smaller or use CPU offload.")
        elif avail < 4500:
            notes.append(f"{prefix} currently low on free VRAM; close heavy apps before generation.")
        elif total <= 9000:
            notes.append(f"{prefix} 8GB-class: start with 5.5–6 GiB managed budget, CPU offload and short clips.")
        else:
            notes.append(f"{prefix} start with conservative settings; increase resolution after a successful test.")
    return notes


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ToolkitError("Local server attempted a redirect; refusing.")


def get_local_json(port: int, endpoint: str) -> dict[str, Any]:
    # Strictly loopback and direct: never use environment proxy or follow redirects.
    if not 1 <= port <= 65535:
        raise ToolkitError("Port must be between 1 and 65535.")
    if endpoint not in ("model-files", "recipes", "models/status"):
        raise ToolkitError("Unsupported read-only endpoint.")
    url = f"http://127.0.0.1:{port}/sdcpp/v1/{endpoint}"
    request = Request(url, headers={"Accept": "application/json"}, method="GET")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=5) as response:
            data = response.read(MAX_RESPONSE+1)
        if len(data) > MAX_RESPONSE:
            raise ToolkitError("Local server response too large.")
        parsed = json.loads(data)
        if not isinstance(parsed, dict):
            raise ToolkitError("Unexpected server response format.")
        return parsed
    except (OSError, URLError, ValueError) as exc:
        raise ToolkitError(f"Cannot read local server endpoint {endpoint}: {exc}") from exc


def current_selection(status: dict[str, Any], presets: list[dict]) -> dict:
    configured = status.get("models")
    if not isinstance(configured, dict) or not configured:
        return {"state": "no_model_selected"}
    active = [p for p in presets if any(
        f["slot"] == "diffusion_model" and configured.get("diffusion_model") == f["path"]
        for f in p["files"]
    )]
    if not active:
        return {"state": "unknown_model", "note": "Not a model covered by this toolkit."}
    preset = active[0]
    expected = {f["slot"]: f["path"] for f in preset["files"]}
    mismatches = [slot for slot, model in expected.items() if configured.get(slot) != model]
    extras = sorted(slot for slot, model in configured.items() if model and slot not in expected)
    return {
        "state": "component_mismatch" if mismatches or extras else "components_match",
        "expected_preset": preset["id"], "incorrect_or_missing_slots": mismatches,
        "extra_slots": extras,
        "note": "Use the LowVRAM preset to avoid wrong encoder, VAE, or optional projector/TAE selections.",
    }


def server_check(port: int, presets: list[dict[str, Any]]) -> dict:
    files = get_local_json(port, "model-files")
    recipes = get_local_json(port, "recipes")
    current = get_local_json(port, "models/status")
    file_ids = {file.get("id") for file in files.get("files", []) if isinstance(file, dict)}
    recipe_ids = {recipe.get("id") for recipe in recipes.get("recipes", []) if isinstance(recipe, dict)}
    results = []
    for preset in presets:
        missing = [file["path"] for file in preset["files"] if file["path"] not in file_ids]
        results.append({"id": preset["id"], "recipe_visible": preset["id"] in recipe_ids,
                        "missing_in_catalog": missing})
    return {"port": port, "presets": results,
            "current_selection": current_selection(current, presets),
            "catalog_error_count": len(files.get("errors", [])) + len(recipes.get("errors", []))}


def print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False))


def print_scan(results: list[dict], verify_hash: bool) -> None:
    for preset in results:
        print(f"{'[READY]' if preset['ready'] else '[MISSING/INVALID]'} {preset['name']}")
        for file in preset["files"]:
            print(f"  {file['status']:14} {file['path']}")
        print(f"  License: {preset['license_note']}")
    if not verify_hash:
        print("Size checks only; run verify to check SHA-256.")


def selected(presets: list[dict], name: str) -> list[dict]:
    if name == "all":
        return presets
    result = [p for p in presets if p["id"] == name]
    if not result:
        raise ToolkitError(f"Unknown preset {name!r}. Use list.")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="List known presets and exact component sources.")
    sub.add_parser("gpu", help="Read NVIDIA GPU memory; no settings changes.")
    for command in ("scan", "verify", "recipes"):
        child = sub.add_parser(command)
        child.add_argument("--model-root", required=True, type=Path,
                           help="Existing sd.cpp models directory.")
        child.add_argument("--preset", default="all")
        child.add_argument("--json", action="store_true", help="Machine-readable output.")
        if command == "recipes":
            child.add_argument("--write", action="store_true",
                               help="Create only missing ready recipes; default is dry run.")
            child.add_argument("--verify-hash", action="store_true",
                               help="Check complete file SHA-256 before writing.")
    child = sub.add_parser("server-check", help="Read local sd.cpp catalog only.")
    child.add_argument("--port", type=int, default=8368)
    child.add_argument("--preset", default="all")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        presets = read_catalog()
        if args.command == "list":
            for p in presets:
                print(f"{p['id']} — {p['name']} ({p['mode']})")
                print(f"  {p['license_note']}")
                for file in p["files"]:
                    print(f"  {file['path']} ({file['size']/1e9:.2f} GB)")
                    print(f"    {file['url']}")
            return 0
        if args.command == "gpu":
            gpu = detect_nvidia()
            print_json({**gpu, "advice": advice(gpu)})
            return 0
        presets = selected(presets, args.preset)
        if args.command == "server-check":
            result = server_check(args.port, presets)
            print_json(result)
            return 0 if not result["catalog_error_count"] and result["current_selection"]["state"] != "component_mismatch" and all(
                p["recipe_visible"] and not p["missing_in_catalog"]
                for p in result["presets"]
            ) else 1
        root = args.model_root.expanduser()
        if not root.is_dir():
            raise ToolkitError("Model root does not exist or is not a directory.")
        if args.command == "recipes":
            results = install_recipes(root, presets, args.write, args.verify_hash)
            if args.json:
                print_json(results)
            else:
                for p in results:
                    print(f"{p['status']}: {p['path']}")
                if not args.write:
                    print("Dry run; no files written. Add --write to create ready recipes.")
                else:
                    print("Refresh the server's model catalog and select the LowVRAM preset.")
            return 0 if all(p["status"] in (
                "installed", "already_installed", "would_write") for p in results) else 1
        verify_hash = args.command == "verify"
        results = scan(root, presets, verify_hash)
        if args.json:
            print_json(results)
        else:
            print_scan(results, verify_hash)
        return 0 if all(p["ready"] for p in results) else 1
    except (ToolkitError, OSError, ValueError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
