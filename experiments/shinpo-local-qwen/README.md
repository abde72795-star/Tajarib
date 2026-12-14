# Shinpo local Qwen experiment

This branch is an isolated build harness; it does not write to or commit to
`abde72795-star/flight-ticket-helper`.

- Shinpo source: commit `4c2ae1ff161b9ebce3fdb47b9739c776b48aeeb4`.
- llama.cpp: commit `0980447e53de96698b19db261baba9a21d6a3707`.
- GitHub Actions checks out both sources into a temporary workspace, applies the integration
  patch there, tests and builds the Shinpo preview APK. Only the harness lives in Tajarib.
- Qwen 3.5 2B Q4_K_M (~1.28 GB) and 4B Q4_K_M (~2.74 GB) download after installation
  into app-private storage. Cloud AI profiles and web translation providers remain available.

CI validates compilation, tests, arm64 JNI packaging and exclusion of GGUF weights from the APK.
Inference speed, translation quality and thermal stability still require tests on the S21+.
