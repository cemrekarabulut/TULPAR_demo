# Çevrimdışı oynatım. -Build ilk derlemede, -Capture DIR -At 840 önizlemede.
param(
    [string]$Replay = 'out\a\replay.jsonl',
    [ValidatePattern('^[A-Za-z0-9_-]+$')][string]$Observer = 'UAV-1',
    [string]$SdkRoot = (Join-Path $env:USERPROFILE 'Desktop\SimdisSDK'),
    [string]$VisualStudio = "$env:ProgramFiles\Microsoft Visual Studio\18\Community",
    [string]$Python, [string]$Capture, [int]$At = 0,
    [switch]$Build, [switch]$AsiOnly
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$buildDir = Join-Path $repo 'build\simdis'
$exe = Join-Path $buildDir 'tulpar_simdis.exe'
$bin = Join-Path $SdkRoot 'install\bin'
if (!$Python) {
    $Python = Join-Path $repo '.venv\Scripts\python.exe'
    if (!(Test-Path -LiteralPath $Python)) { $Python = 'python' }
}
Push-Location $repo
try {
    $replayPath = (Resolve-Path -LiteralPath $Replay).Path
    $asi = Join-Path (Split-Path -Parent $replayPath) "simdis_$Observer.asi"
    & $Python -m viewer.simdis $replayPath $asi --observer $Observer
    if ($LASTEXITCODE -ne 0) { throw "ASI dosyası yazılamadı." }
    if ($AsiOnly) { return }
    if ($Build) {
        $tools = Join-Path $VisualStudio 'Common7\IDE\CommonExtensions\Microsoft\CMake'
        $third = Join-Path $SdkRoot 'sdk\3rd\win64_vc-14.5'
        $earth = Join-Path $third 'osgEarth\OSG-3.6.5'
        $prefix = "$SdkRoot\install;$third\OpenSceneGraph\3.6.5;$earth;$third\EnTT\3.16.0"
        $vc = Join-Path $VisualStudio 'VC\Auxiliary\Build\vcvars64.bat'
        $cmake = Join-Path $tools 'CMake\bin\cmake.exe'
        if (!(Test-Path -LiteralPath $vc)) { throw "Visual Studio bulunamadı. -VisualStudio yolunu kontrol edin." }
        # Import vcvars64 in this process, so CMake receives Unicode paths as arguments.
        $vars = & cmd.exe /d /c ('call "{0}" >nul && set' -f $vc)
        if ($LASTEXITCODE) { throw 'vcvars64 başarısız.' }
        foreach ($row in $vars) {
            if ($row -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process') }
        }
        $options = @('-G','Ninja',"-DCMAKE_MAKE_PROGRAM=$tools\Ninja\ninja.exe",'-DCMAKE_BUILD_TYPE=Release',
            '-DCMAKE_CXX_SCAN_FOR_MODULES=OFF','-DCMAKE_TRY_COMPILE_CONFIGURATION=Release',
            "-DCMAKE_PREFIX_PATH=$prefix","-DosgEarth_DIR=$earth\lib\cmake\osgearth")
        & $cmake -S simdis -B $buildDir @options
        if ($LASTEXITCODE) { throw 'CMake yapılandırması başarısız.' }
        & $cmake --build $buildDir
        if ($LASTEXITCODE) { throw 'SIMDIS derlenemedi.' }
    }
    if (!(Test-Path -LiteralPath $exe)) { throw 'Önce -Build ile derleyin. Yedek olarak HTML paneli açın.' }
    $env:SIMDIS_SDK_FILE_PATH = Join-Path $SdkRoot 'data\SIMDIS_SDK-Data'
    # The GL3 viewer replaces the legacy fixed-pipeline IVE materials.
    $env:OSG_NOTIFY_LEVEL = 'FATAL'
    $env:PATH = "$bin;$env:PATH"
    $env:GDAL_DATA = Join-Path $SdkRoot 'install\data\GDAL'
    $env:GDAL_DRIVER_PATH = Join-Path $bin 'gdalplugins'
    $env:PROJ_DATA = Join-Path $env:SIMDIS_SDK_FILE_PATH 'proj'
    $env:PROJ_LIB = $env:PROJ_DATA
    $options = @($asi, '--at', $At)
    if ($Capture) {
        $folder = New-Item -ItemType Directory -Force -Path $Capture
        $options += @('--capture', $folder.FullName)
    }
    Write-Host 'SIMDIS açılıyor. 1–6 yer imleri, boşluk oynat/durdur, +/- hız, oklar ±5 saniye.'
    & $exe @options
    if ($LASTEXITCODE) { throw "SIMDIS çıkış kodu $LASTEXITCODE. Yedek olarak HTML paneli açın." }
}
finally { Pop-Location }
