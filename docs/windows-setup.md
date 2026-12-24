# Windows setup guide

This toolkit checks your existing stable-diffusion.cpp setup. It does not install a model runtime, download weights, or generate an image by itself.

## Prerequisites

- Windows 11 (tested), Python 3.10 or newer, and sufficient disk space and system RAM.
- A CUDA-capable stable-diffusion.cpp server build if you plan to generate on NVIDIA hardware.
- Models you acquired separately and have permission to use.

Install Python from [python.org](https://www.python.org/downloads/windows/), if needed. In PowerShell, check `python --version`; if Python is available via the launcher, use `py -3` instead of `python` throughout. If a Microsoft Store alias opens instead, install Python and make sure the correct executable is on your PATH. No pip packages or administrator rights are needed for toolkit commands.

Download the toolkit ZIP from the repository's Releases page, extract it into a folder you own, and open PowerShell there. Confirm that the folder contains `lowvram_studio` and `README.md`.

## Check existing files

Replace the example path below with the exact directory passed to your server's `--model-dir`. A model root normally contains diffusion_models, text_encoders and vae subfolders.

```powershell
$models = "C:\AI-Studio\models"
python -m lowvram_studio list
python -m lowvram_studio gpu
python -m lowvram_studio scan --model-root $models
python -m lowvram_studio verify --model-root $models
```

- `scan` checks file sizes, not integrity. `verify` computes SHA-256 and may take several minutes.
- If you only installed one model, append `--preset lowvram-krea2-turbo`, `--preset lowvram-qwen-image-21`, or `--preset lowvram-wan22-ti2v` to the scan, verify and recipes commands.
- If a file is missing or its hash differs, review the source links and license printed by `list`. Do not substitute a different encoder, VAE or projector because its filename looks similar.

## Create recipes safely

```powershell
python -m lowvram_studio recipes --model-root $models
python -m lowvram_studio recipes --model-root $models --write --verify-hash
```

The first command is a dry run. The second creates only missing ready recipes. It never overwrites existing ones. Repeat the second command to check that the recipes are already installed.

Start your existing sd.cpp server, bound to 127.0.0.1. Refresh its model catalog, choose a LowVRAM recipe and check compatibility:

```powershell
python -m lowvram_studio server-check --port 8368
```

Use your server's actual port. The check reads the catalog only and does not run generation. If a recipe is not visible, check the model-root path and refresh the catalog.

## First render

Use the starting points in the [README](../README.md). On an 8 GB GPU, short clips and CPU/RAM offload are more practical than high resolution video. If you hit an out-of-memory error, lower resolution or frame count. The managed VRAM budget is not a guarantee that total GPU use stays below it.

Never disable security features, increase VRAM allocations beyond physical capacity, or download unofficial drivers to use this toolkit. Read [troubleshooting](troubleshooting.md) for specific errors and [validation results](validation.md) for what has been verified.
