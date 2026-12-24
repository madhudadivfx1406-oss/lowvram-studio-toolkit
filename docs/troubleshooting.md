# Common issues

## "Cannot load component" / wrong encoder or VAE

Check your model folder and verify the precise expected files. The Krea and Qwen models have different encoders; Wan 2.2 has its own UMT5 encoder and VAE. Do not use the text encoder as a vision projector. Do not use the full VAE as a TAE. Run `server-check` to identify mismatches in the configured model if the model is one of the supported preset families.

If a correct file is selected but still fails:
- Verify the full hash and the sd.cpp release documentation.
- Confirm that the model family and quantization are supported by your runtime.
- Check available RAM, VRAM and disk space.
- If the SHA differs, do not trust the file simply because its basename matches.

## Video options are missing

Ensure the Wan TI2V files and video-capable sd.cpp runtime are installed. Generate the Wan recipe, refresh the catalog and select the Wan video preset. Submit a small text-to-video job first. For image-to-video, upload a start image and use a matching aspect ratio. If your runtime lacks the recipe/model support, upgrade from a legitimate source.

## Slow, out-of-memory, or visually distorted output

Start with short lower-resolution clips or smaller still images. Offload weights to RAM; do not confuse available shared RAM with physical VRAM. Watch utilization with the `gpu` command. A managed VRAM budget is not a guarantee of total memory consumption. Try untiled decoding for short clips when you see color artifacts, but avoid raising resolution and frame count together without testing.

## Existing recipes are not overwritten

This is intentional. Back up and manually review your custom preset before renaming it, or choose a different model preset. The toolkit never deletes an existing file.
