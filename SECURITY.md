# Security

Do not publish secrets, personal data, or private system paths in a bug report. Use your repository host's private vulnerability reporting feature if it is enabled; otherwise ask the maintainer for a private reporting channel without sharing exploit details publicly.

This tool only inspects user-supplied local directories and an unauthenticated loopback service. It neither downloads nor executes model binaries and does not submit jobs.

Known boundaries:
- Local filesystem inspection assumes that the directory is under your control. Do not run it with elevated privileges or against directories an untrusted process can modify concurrently.
- The tool performs a size check by default and a full SHA-256 check only when requested; use the latter for first-time model validation.
- The local server check does not inspect server authentication, startup configuration or exposure on other interfaces. Always configure sd.cpp to bind only to loopback unless you explicitly understand the network implications.
- Do not reuse API keys, or expose sd.cpp without appropriate access control.
