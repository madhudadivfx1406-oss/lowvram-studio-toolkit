# LowVRAM Studio Toolkit

**Make local image and video model setup less error-prone on modest GPUs.**

A small, dependency-free Python toolkit for [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp). It checks model component files, verifies their published SHA-256 checksums, generates consistent local web UI recipes, and detects incompatible encoder/VAE selections. It is designed for people using CPU/RAM offload with 8GB-class NVIDIA GPUs, but does not require a GPU to inspect files or produce recipes.

Why this exists: a large model can be present on disk yet fail in the Web UI when the wrong recipe, text encoder, vision projector, or tiny autoencoder (TAE) is selected. This toolkit makes those relationships explicit and creates safe, repeatable presets.

## What it does

- Lists the exact known model component files, source URLs and sizes.
- Checks installed files by size, or verifies SHA-256 hashes against the published file metadata.
- Creates preconfigured recipes for Krea 2 Turbo, Qwen Image 2.1 and Wan 2.2 TI2V 5B, only when their required components are present.
- Queries NVIDIA GPU memory without changing settings.
- Checks a **loopback-only** sd.cpp server's model/recipe catalog and detects mismatched component assignments.
- Never downloads weights, exposes a server, changes system or security settings, or overwrites existing recipes.

This is a configuration and diagnostic tool, **not an image or video generator itself**. It uses the existing sd.cpp runtime and models that you acquire separately.

## Quick start

Requirements: Python 3.10+ ([download](https://www.python.org/downloads/)), a compatible [stable-diffusion.cpp release](https://github.com/leejet/stable-diffusion.cpp/releases), sufficient disk space and compatible model weights. No Python dependencies are needed.

For step-by-step installation on Windows, see [Windows setup guide](docs/windows-setup.md). For the actual integration test, see [RTX 4060 Ti validation report](docs/validation.md).

From the extracted repository directory:

```powershell
python -m lowvram_studio list
python -m lowvram_studio gpu
python -m lowvram_studio scan --model-root "C:\AI-Studio\models"
python -m lowvram_studio verify --model-root "C:\AI-Studio\models"
python -m lowvram_studio recipes --model-root "C:\AI-Studio\models"
python -m lowvram_studio recipes --model-root "C:\AI-Studio\models" --write --verify-hash
```

On Linux/macOS, use `python3` and your actual model directory. The model root is the directory passed to sd.cpp's `--model-dir` option, not the runtime directory. The final command creates new JSON recipes under `models/recipes`; the preceding command is a dry run. Existing conflicting recipes are reported and left untouched. Full hash checks can take time with large weights.

If you only have one model, use `--preset lowvram-krea2-turbo`, `--preset lowvram-qwen-image-21` or `--preset lowvram-wan22-ti2v` to avoid an error about models you did not install.

Next, start your existing local sd.cpp server. Keep it bound to `127.0.0.1`, not your local network. For a recent CUDA build supporting the listed models, this is an example (adjust paths to the release you installed):

```powershell
sd-server.exe --listen-ip 127.0.0.1 --listen-port 8368 --model-dir "C:\AI-Studio\models" --output-dir "C:\AI-Studio\outputs" --backend cuda0 --offload-to-cpu --max-vram 6 --attn-type off,diffusion=flash --vae-tiling --vae-tile-size 256x256 --weight-residency-ttl 30
```

Refresh the server's model list in the browser, then choose a recipe beginning with **LowVRAM -**. The recipe already selects its three correct files. Do not select an unsupported optional vision projector or TAE.

```powershell
python -m lowvram_studio server-check --port 8368
```

The server check makes only bounded GET requests to `127.0.0.1`. It does not submit generation jobs or read prompts or image outputs. Refresh the server catalog manually after adding recipes. If the server is not running, this command reports an actionable error.

## Preset starting points

| Preset | Inputs | Size / frames | Settings |
|---|---|---|---|
| Krea 2 Turbo Q6 | Text → image | 1152 × 768 | Euler, 8 steps, CFG 1 |
| Qwen Image 2.1 Q6 | Text → image | 1152 × 768 | Euler, 40 steps, CFG 6 |
| Wan 2.2 TI2V 5B Q6 | Text → video or image → video | 512 × 288, 33 frames, 16 FPS | Euler, 30 steps, CFG 5, flow shift 5 |

Image-to-video works best with a good source image and matching aspect ratio. A short clip is the safest first test; high-resolution video can require substantially more memory and time. At short low resolutions, try disabling VAE tiling if you see visual seams or color artifacts. Re-enable it if a larger job runs out of memory. The toolkit does not change this setting for you.

These are starting points derived from a prior RTX 4060 Ti 8GB / 64GB RAM local setup with sd.cpp, not promises of speed or compatibility. Read-only GPU diagnostics, model checksum verification, recipe installation/idempotence and live catalog compatibility have been verified on the original Windows RTX 4060 Ti machine. The toolkit does not benchmark rendering. A successful render does not guarantee culturally accurate or artifact-free output.

## Model files and licenses

`python -m lowvram_studio list` prints the exact source links. Arrange files by the relative path shown. The pinned size and SHA-256 values correspond to specific downloadable files; if a repository replaces a file, the toolkit flags a mismatch rather than trusting it automatically.

No model weights, runtime binaries, images, or videos are included in this repository. This project's MIT license covers the toolkit's original code, not third-party models or binaries. Some models, including Qwen Image 2.1, have research/noncommercial restrictions. Review applicable licenses before use or redistribution:

- [Krea model and license guidance](https://www.krea.ai/krea-2-licensing)
- [Qwen Image 2.1 model license](https://huggingface.co/Qwen/Qwen-Image-2.1/blob/main/LICENSE)
- [Wan 2.2 project](https://github.com/Wan-Video/Wan2.2)
- [sd.cpp Web UI API and model recipe specification](https://github.com/leejet/stable-diffusion.cpp/blob/master/examples/server/api.md)

## Exit codes

- `0`: operation completed successfully (GPU command may report unavailable).
- `1`: one or more selected models are missing, mismatched, conflicting, or not visible.
- `2`: bad configuration, missing model directory, inaccessible server, or other actionable error.

`scan`, `verify` and `recipes` accept `--json`. Reports contain model filenames and status, not prompt history. `verify` computes real hashes; `scan` is only a size check.

## Development

```bash
python3 -m unittest discover -s tests -v
python3 -m lowvram_studio --help
```

Tests use small synthetic files, never download models, and do not require GPU access. Linux and Windows CI run unit and CLI tests on pushes and pull requests. Please see [CONTRIBUTING.md](CONTRIBUTING.md) for proposed changes and [SECURITY.md](SECURITY.md) for security reports.

## Roadmap

- Expand hardware integration validation beyond the tested Windows RTX 4060 Ti setup.
- Improve diagnostics for partial downloads and duplicate recipes across multiple model roots.
- Collect opt-in, reproducible hardware-specific generation timings and artifact reports.
- Support additional model families only when required components and recipe settings can be verified.

Open-source contributions are welcome. Please do not submit model weights, private paths, personal information, generated content, API keys or large binary files.
