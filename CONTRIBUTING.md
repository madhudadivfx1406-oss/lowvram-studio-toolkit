# Contributing

The project is a lightweight diagnostic layer for existing local sd.cpp model installations. Prefer small, focused improvements that protect user data and make failure states clear.

1. Discuss substantial new model families or network features first.
2. Reproduce the problem with a small synthetic fixture when possible.
3. Run `python -m unittest discover -s tests -v`.
4. Add tests covering the expected behavior, failure paths and any platform-specific behavior.
5. Describe what was tested, especially runtime revision, GPU, model quantization and settings. Do not claim real hardware verification based only on mocks.
6. Ensure every new model reference links to a legitimate original source or identified quantized conversion; pin file lengths and hashes from source metadata. A matching file hash is an integrity check, not proof that the source is trustworthy or licensed for a particular use.
7. Do not include private system paths, user files, API keys, model weights, proprietary binaries, or generated media in commits. Keep HTTP access loopback-only and preserve explicit write confirmation.
8. Contributions to the toolkit code are made under the MIT license.

The maintainer should review pull requests for correctness, licensing, safety and reproducibility. Avoid meaningless or automated contribution activity.
