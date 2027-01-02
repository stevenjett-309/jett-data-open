# JETT DATA

Copyright © 2026 JETT篮球

JETT DATA is free software. You may redistribute and modify it under the
GNU General Public License, version 3 only (SPDX GPL-3.0-only). It is
provided without warranty, including the implied warranties of
merchantability and fitness for a particular purpose. The full terms are
in [LICENSE](LICENSE).

Corresponding source for the macOS release, including build scripts and
installation instructions, is available at
https://github.com/stevenjett-309/jett-data-open/tree/v1.1.2 .

The Windows installer records the exact source revision in SOURCE.txt
and build-manifest.json. The build and installer scripts are in native/windows/.

## Third-party components

- The Python QR Code generator in [src/qr_vendor/qrcodegen.py](src/qr_vendor/qrcodegen.py)
  is Copyright © Project Nayuki. Its MIT copyright and permission notice
  are included in that file.
- macOS 1.1.2 includes CPython 3.12.16 from python-build-standalone
  (https://github.com/astral-sh/python-build-standalone/releases/tag/20261215),
  Node.js 22.24.0 (https://nodejs.org/dist/v22.24.0/), Playwright 1.61.1
  and its Chromium headless shell (https://github.com/microsoft/playwright/tree/v1.61.1).
  See the extracted runtime's packages.json, Python and npm distributions,
  node/LICENSE, playwright-browsers and analytics-runtime for notices.
  FFmpeg 7.1 is supplied by imageio-ffmpeg 0.6.0 and FFprobe by
  https://github.com/eugeneware/ffmpeg-static/releases/tag/b6.1.1 .
  See https://github.com/imageio/imageio-ffmpeg/tree/v0.6.0 and
  https://ffmpeg.org/releases/ for build details and FFmpeg sources.
  The versioned runtime is extracted from Contents/Resources/runtime.tar.gz
  to ~/Library/Application Support/JETT篮球桌面软件/runtime-offline-1.1.2/.
- The Windows installer bundles the .NET desktop runtime, WebView2 Runtime
  installer, embedded Python, Node.js, Playwright Chromium headless shell and
  FFmpeg. See DEPENDENCIES.txt and the included third-party license files.
- macOS 1.1.2 and Windows 1.1.1 include the unmodified NanoDet model from OpenCV Zoo
  (revision 48b10fa505aeb51fbd127fc60a5c660040e823b7). See
  analytics-runtime/LICENSE and NanoDet.md under the runtime for the Apache 2.0 license
  and model documentation. OpenCV, ONNX Runtime (DirectML on Windows), the Microsoft
  Visual C++ runtime and dependent libraries retain their own licenses.
  Model inference runs locally. No API keys are supplied.
