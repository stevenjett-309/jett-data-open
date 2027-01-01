# Windows 11 x64 desktop preview

The Windows host uses the existing local Python service and interface inside WebView2.
It includes native folder/video/logo selection over a current-user authenticated named pipe.
A Windows job object supervises the Python service and its media-generation children.

## Build

Use a Windows 11 x64 machine with .NET 10 SDK, CPython 3.13.17 x64, Node.js,
Inno Setup 6 and Visual Studio with the x64 C++ toolchain and redistributable CRT.

```powershell
python -m pip install -r requirements.txt Pillow
python -m unittest discover -s tests
python native/windows/build.py
```

The build downloads the pinned official embedded Python and portable Node runtimes,
Windows FFmpeg, Chromium, and the Microsoft WebView2 offline runtime installer.
These downloads occur at build time. The resulting installer is intended to work offline.
Runtime dependencies are inside the install directory; no system Python or Node is needed.

Outputs:

- `build/windows/JETT-DATA-Windows-x64-Setup.exe`: per-user installer.
- `build/windows/JETT DATA/`: complete unpackaged desktop folder.
- `build/windows/JETT DATA/build-manifest.json`: dependency/runtime versions.

The installer and application are unsigned preview builds. Signing is a separate release step.

## Offline video analysis

Windows 1.1.1 ships NanoDet, OpenCV and ONNX Runtime DirectML for basketball,
football and volleyball. The build host downloads and verifies the model and
its license from the same revision used by the Mac installer. It installs
the pinned Windows wheels under runtime/analytics-runtime. The embedded
Python path is relative to the installed directory. No first-run pip step
is needed. Keep matches, tracked clips, edits and the writable cache
outside the application directory.

Use Auto to try DirectML or select CPU. Tracking and tactical replay use the
shared analysis code. Hardware acceleration is device-dependent. The optional
cloud service still needs a separate key and explicit confirmation.

## Storage and compatibility

Matches default to the Windows Documents `JETT比赛数据` folder. Settings, logs and the
WebView2 profile are stored under LocalAppData `JETT DATA`. Uninstalling does not delete matches.
CSV/JSON formats and recording-mode identifiers remain shared with the Mac version.
Moving a match to another computer may require reconnecting its original video folder.
Windows references do not need symlink permissions or duplicate original recordings.

HDR/Dolby Vision/ProRes restrictions of the shared export pipeline still apply. A build
or automated smoke test does not certify all GPU/drivers or camera-media combinations.

## Verification

The Windows verification workflow runs the Python suite, builds and installs the offline package,
then opens the real WebView2 window and cancels a real native logo picker through the
Python-to-desktop bridge. `--smoke-test` uses isolated temporary match/settings folders.
The packaged Python/Node/FFmpeg tools also generate real PNG reports for all six sports,
create synthetic sports highlights, and check 10-bit HLG and ProRes exports retain their
dimensions, frame rates, pixel formats and color metadata. These checks use generated
test media only; camera-file and GPU validation remains separate.
Windows-specific regression tests also cover referenced videos, time mapping, Unicode
paths, cancellation and authenticated picker dispatch. Physical-device playback and
export acceptance should use real recordings before a general release.
