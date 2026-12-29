# Video Assets: Third-Party Licenses & Attribution

This directory contains the local assets referenced by `video/index.html` and `video/scenes/*/index.html` to build `BASICS_FINAL.mp4` via HyperFrames (`hyperframes@0.10.46`).

| Asset Path | Origin / Author | License | Notes |
|---|---|---|---|
| `lib/gsap.min.js` | GreenSock Animation Platform (`GSAP 3.15.0`, Jack Doyle / GreenSock, `https://gsap.com`) | **GreenSock Standard License** (`https://gsap.com/standard-license`) | Proprietary/source-available "no-charge" license for standard non-paywalled / permitted use; **not** covered by the repository's root `MIT` software license. See `https://gsap.com/standard-license` before commercial redistribution. |
| `fonts/ibm-plex-sans-latin-*.woff2` | IBM (`IBM Plex Sans`, weights 400, 500, 600, 700) | **SIL Open Font License 1.1** (`OFL-1.1`) | Subsetted Latin WOFF2 files bundled for deterministic offline rendering. |
| `fonts/jetbrains-mono-latin-*.woff2` | JetBrains (`JetBrains Mono`, weights 400, 500, 600) | **SIL Open Font License 1.1** (`OFL-1.1`) | Subsetted Latin WOFF2 files bundled for deterministic offline rendering. |
| `voice/voiceover.wav` | Synthesized locally using `kokoro-onnx` (`kokoro-v1.0.int8.onnx` + `voices-v1.0.bin`, voice `am_michael`) from `video/scripts/narration.txt` | **Project audio output (CC-BY-4.0)**; Kokoro weights are **Apache-2.0** | Deterministic local TTS narration; no third-party voice talent recordings. |
| `music/documentary_underscore.wav` | Procedurally synthesized harmonic underscore WAV (`48 kHz` stereo) | **CC-BY-4.0** (Project-authored audio) | Original synthesized ambient underscore; no external copyrighted music samples. |
| `illustrations/slide3_3d_scenario.png` | Project-authored isometric before/after evacuation diagram | **CC-BY-4.0** (`Copyright (c) 2026 Suryansh Kabisatpathy and Swayangjeet Nayak`) | Referenced in `scenes/opening/index.html`. |
| `logo/BASICs_Brand_Wordmark.png` | Project brand wordmark (matches `docs-site/images/BASICs_Brand_Wordmark.png`) | **CC-BY-4.0** | Referenced in `scenes/introduction/index.html` and `scenes/closing/index.html`. |
| `screenshots/basics-cv-scanner.png` | Screen capture of the BASICs CV scanner UI (matches `docs-site/images/basics-cv-scanner.png`) | **CC-BY-4.0** | Referenced in `scenes/architecture/index.html`. |
| `recordings/clip_vercel_live_docs.mp4` | Automated Playwright screen capture of the companion docs site | **CC-BY-4.0** | Referenced in `scenes/introduction/index.html` and `scenes/architecture/index.html`. |
| `recordings/clip_crowd_vectors.mp4` | Automated Playwright screen capture of BASICs crowd vector simulation | **CC-BY-4.0** | Referenced in `scenes/architecture/index.html`. |
| `recordings/clip_kv_split_live.mp4` | Automated Playwright screen capture of KV School Split-Screen simulation | **CC-BY-4.0** | Referenced in `scenes/demonstration/index.html`. |
| `recordings/clip_odisha_flood_live.mp4` | Automated Playwright screen capture of Odisha Flood Ward Split-Screen simulation | **CC-BY-4.0** | Referenced in `scenes/demonstration/index.html`. |
