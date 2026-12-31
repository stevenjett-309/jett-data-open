param(
  [Parameter(Mandatory = $true)]
  [ValidateSet("node", "ffmpeg")]
  [string]$Install
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

if (-not [Environment]::Is64BitOperatingSystem) {
  throw "This package requires 64-bit Windows. 32-bit Windows is not supported."
}

$Root = Split-Path -Parent $PSScriptRoot
$ToolsDir = Join-Path $Root ".tools"
New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null

function Download-File {
  param(
    [Parameter(Mandatory = $true)][string]$Url,
    [Parameter(Mandatory = $true)][string]$OutFile
  )
  Write-Host "[JETT] Downloading $Url"
  Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $OutFile
}

function Install-PortableNode {
  $NodeDir = Join-Path $ToolsDir "node"
  if (Test-Path (Join-Path $NodeDir "node.exe")) {
    Write-Host "[JETT] Portable Node.js already exists."
    return
  }

  $Index = Invoke-RestMethod -Uri "https://nodejs.org/dist/index.json"
  $Release = $Index | Where-Object {
    $_.lts -ne $false -and $_.files -contains "win-x64-zip"
  } | Select-Object -First 1

  if (-not $Release) {
    throw "Could not find a Windows x64 LTS Node.js release."
  }

  $Version = $Release.version
  $Zip = Join-Path $ToolsDir "node-$Version-win-x64.zip"
  $ExtractDir = Join-Path $ToolsDir "_node_extract"
  Remove-Item -Recurse -Force $ExtractDir -ErrorAction SilentlyContinue
  Remove-Item -Force $Zip -ErrorAction SilentlyContinue

  Download-File "https://nodejs.org/dist/$Version/node-$Version-win-x64.zip" $Zip
  Expand-Archive -Path $Zip -DestinationPath $ExtractDir -Force
  $Expanded = Get-ChildItem -Path $ExtractDir -Directory | Select-Object -First 1
  if (-not $Expanded) {
    throw "Node.js archive did not contain an extracted folder."
  }

  Remove-Item -Recurse -Force $NodeDir -ErrorAction SilentlyContinue
  Move-Item -Path $Expanded.FullName -Destination $NodeDir
  Remove-Item -Recurse -Force $ExtractDir -ErrorAction SilentlyContinue
  Remove-Item -Force $Zip -ErrorAction SilentlyContinue
  Write-Host "[JETT] Portable Node.js installed to $NodeDir"
}

function Install-PortableFfmpeg {
  $FfmpegDir = Join-Path $ToolsDir "ffmpeg"
  if (Test-Path (Join-Path $FfmpegDir "bin\ffmpeg.exe")) {
    Write-Host "[JETT] Portable FFmpeg already exists."
    return
  }

  $Zip = Join-Path $ToolsDir "ffmpeg-release-essentials.zip"
  $ExtractDir = Join-Path $ToolsDir "_ffmpeg_extract"
  Remove-Item -Recurse -Force $ExtractDir -ErrorAction SilentlyContinue
  Remove-Item -Force $Zip -ErrorAction SilentlyContinue

  Download-File "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" $Zip
  Expand-Archive -Path $Zip -DestinationPath $ExtractDir -Force
  $FfmpegExe = Get-ChildItem -Path $ExtractDir -Filter "ffmpeg.exe" -Recurse | Select-Object -First 1
  if (-not $FfmpegExe) {
    throw "FFmpeg archive did not contain ffmpeg.exe."
  }

  $BinDir = Split-Path -Parent $FfmpegExe.FullName
  $ExpandedRoot = Split-Path -Parent $BinDir
  Remove-Item -Recurse -Force $FfmpegDir -ErrorAction SilentlyContinue
  Move-Item -Path $ExpandedRoot -Destination $FfmpegDir
  Remove-Item -Recurse -Force $ExtractDir -ErrorAction SilentlyContinue
  Remove-Item -Force $Zip -ErrorAction SilentlyContinue
  Write-Host "[JETT] Portable FFmpeg installed to $FfmpegDir"
}

if ($Install -eq "node") {
  Install-PortableNode
} elseif ($Install -eq "ffmpeg") {
  Install-PortableFfmpeg
}
