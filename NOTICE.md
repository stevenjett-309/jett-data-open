# JETT DATA

Copyright © 2026 JETT篮球

JETT DATA is free software. You may redistribute and modify it under the
GNU General Public License, version 3 only (SPDX GPL-3.0-only). It is
provided without warranty, including the implied warranties of
merchantability and fitness for a particular purpose. The full terms are
in [LICENSE](LICENSE).

Corresponding source for the macOS release, including build scripts and
installation instructions, is available at
https://github.com/stevenjett-309/jett-data-open/tree/v1.1.0 .

The Windows installer records the exact source revision in SOURCE.txt
and build-manifest.json. The build and installer scripts are in native/windows/.

## Third-party components

- The Python QR Code generator in [src/qr_vendor/qrcodegen.py](src/qr_vendor/qrcodegen.py)
  is Copyright © Project Nayuki. Its MIT copyright and permission notice
  are included in that file.
- The macOS disk image contains the application and setup scripts. External
  runtime packages, Playwright browsers, FFmpeg and optional vision models
  are installed separately and retain their respective licenses. See
  [requirements.txt](requirements.txt), [package.json](package.json) and
  [tools/setup_analytics.py](tools/setup_analytics.py).
- The Windows installer bundles the .NET desktop runtime, WebView2 Runtime
  installer, embedded Python, Node.js, Playwright Chromium headless shell and
  FFmpeg. See DEPENDENCIES.txt and the included third-party license files.
- Windows 1.1.1 includes the unmodified NanoDet model from OpenCV Zoo
  (revision 48b10fa505aeb51fbd127fc60a5c660040e823b7). See
  runtime/analytics-runtime/LICENSE and NanoDet.md for the Apache 2.0 license
  and model documentation. OpenCV, ONNX Runtime DirectML, the Microsoft
  Visual C++ runtime and dependent libraries retain their own licenses.
  Model inference runs locally. No API keys are supplied.
