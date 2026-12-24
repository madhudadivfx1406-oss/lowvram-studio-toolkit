# Hardware integration validation

Date: 24 December 2026. This report describes one actual local test of source commit [bbacece036b57ecedf037e5df4500a8c5e5ac175](https://github.com/madhudadivfx1406-oss/lowvram-studio-toolkit/commit/bbacece036b57ecedf037e5df4500a8c5e5ac175), which contains the unchanged diagnostic and recipe logic in v1.0.0.

## Environment

- Windows 11, GeForce RTX 4060 Ti 8 GB, 64 GB DDR4 system RAM.
- NVIDIA driver 621.47; Python 3.14.11 portable.
- Existing CUDA-capable stable-diffusion.cpp server, Krea 2 Turbo Q6, Qwen Image 2.1 Q6, Wan 2.2 TI2V 5B Q6 and their required components.

## Results

| Test | Observed result |
| --- | --- |
| Local unit/CLI suite | 24 passed, 1 skipped because Windows symlink creation was unavailable |
| GPU query | Detected RTX 4060 Ti; 8,188 MiB total, 815 MiB used, 7,373 MiB available at sampling |
| File-size scan | All nine required components matched pinned sizes |
| SHA-256 verification | All nine required files matched pinned hashes |
| Recipe dry run | Three expected recipes, no files written |
| Recipe creation and repeat in isolated test catalog | Three created; second run reported all already installed |
| Actual loopback sd.cpp catalog | All three recipes visible; all required files present; zero catalog errors; no model selected |

The original models and settings were not changed. An isolated test catalog used temporary hardlinks to read the existing weights without copying or downloading them. Temporary hardlinks and the test server were removed/stopped after testing.

The original four-job [GitHub Actions run](https://github.com/madhudadivfx1406-oss/lowvram-studio-toolkit/actions/runs/51623065452) passed on Windows/Linux with Python 3.10 and 3.12. Its Node 20 deprecation warnings were addressed in the release workflow by updating to Node 24 actions.

## Scope and limitations

This verifies the toolkit's diagnostic, recipe and catalog behavior, not generation speed, output quality, stable operation at every resolution, or additional GPU models. No real generation was submitted in this integration run, and no GPU tuning was performed. The live catalog test had no selected model; mismatch detection is covered by synthetic unit tests.

## Reproduce

Use your actual model root and a compatible local server, follow the [Windows guide](windows-setup.md), and run:

```powershell
python -m unittest discover -s tests -v
python -m lowvram_studio gpu
python -m lowvram_studio scan --model-root "C:\AI-Studio\models"
python -m lowvram_studio verify --model-root "C:\AI-Studio\models"
python -m lowvram_studio recipes --model-root "C:\AI-Studio\models"
python -m lowvram_studio server-check --port 8368
```

If you report results, include OS, GPU, Python version, runtime version, CLI exit codes and sanitized errors only. Do not share personal paths, model weights, private prompts or generated content.
