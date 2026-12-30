# PowerShell 7, CPython 3.14 x64. Install requirements-build.txt in a fresh venv first.
[CmdletBinding()]
param(
    [switch]$SkipFfmpeg,
    [switch]$SkipHeif,
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
$previousCache = $env:PYINSTALLER_CONFIG_DIR
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not $IsWindows) { throw 'This build targets 64-bit Windows.' }
    $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    if (-not (Test-Path -LiteralPath $csc -PathType Leaf)) { throw 'Install .NET Framework 4.8 x64 first.' }

    $resource = Get-Content -Raw -Encoding UTF8 -LiteralPath 'app/version.txt'
    if ($resource -notmatch "StringStruct\('ProductVersion',\s*'([0-9]+\.[0-9]+\.[0-9]+)'\)") {
        throw 'Missing three-part ProductVersion in app/version.txt.'
    }
    $version = $Matches[1]
    if ($resource -notmatch "StringStruct\('ProductName',\s*'([^']+)'\)") {
        throw 'Missing ProductName in app/version.txt.'
    }
    $name = "$($Matches[1])-$version"
    if ($name.IndexOfAny([IO.Path]::GetInvalidFileNameChars()) -ge 0 -or
        -not $resource.Contains("'$name.exe'")) {
        throw 'OriginalFilename in app/version.txt must be ProductName-ProductVersion.exe.'
    }

    $check = @'
import importlib.metadata as md
import pathlib, platform, re, sys, sysconfig
if not (sys.version_info[:2] == (3,14) and platform.python_implementation() == 'CPython'
        and sysconfig.get_platform() == 'win-amd64' and not sysconfig.get_config_var('Py_GIL_DISABLED')):
    sys.exit('Use a standard 64-bit CPython 3.14 installation on Windows.')
for file in ['requirements.txt','requirements-build.txt']:
    for package, expected in re.findall(r'(?m)^([\w-]+)==(\S+)', pathlib.Path(file).read_text('utf8')):
        if md.version(package) != expected:
            sys.exit(f'Expected {package}=={expected}.')
import PIL, segno, PyInstaller
'@
    & $Python -X utf8 -B -c $check
    if ($LASTEXITCODE) { throw 'Install the pinned build dependencies with python -m pip install -r requirements-build.txt' }

    $public = $SkipFfmpeg -and $SkipHeif
    $dist = if ($public) { '发布/public' } else { '发布' }
    $work = ".build/work-$version-$([int]$SkipFfmpeg.IsPresent)$([int]$SkipHeif.IsPresent)"
    $native = '.build/native'
    [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot $native)) | Out-Null
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot '.build/cache'

    # Verify the SDK archive on every run. Never trust previously extracted DLLs.
    $sdkVersion = '1.0.4402.50'
    $sdkSha256 = 'CE932A5FC2E49A050839434EEC3D31F8FF0B7CB8E2FFCC79CB541B256F4B1F2B'
    $sdk = Join-Path $PSScriptRoot '.build/WebView2.zip'
    if (-not (Test-Path -LiteralPath $sdk -PathType Leaf)) {
        $url = "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$sdkVersion/microsoft.web.webview2.$sdkVersion.nupkg"
        Invoke-WebRequest -Uri $url -OutFile "$sdk.part" -TimeoutSec 120
        if ((Get-FileHash -LiteralPath "$sdk.part" -Algorithm SHA256).Hash -ne $sdkSha256) {
            throw 'Incorrect WebView2 SDK SHA-256. Check the download source.'
        }
        [IO.File]::Move("$sdk.part", $sdk)
    }
    if ((Get-FileHash -LiteralPath $sdk -Algorithm SHA256).Hash -ne $sdkSha256) {
        throw "Invalid cached .build/WebView2.zip. Obtain the original $sdkVersion package and retry."
    }
    $archive = [IO.Compression.ZipFile]::OpenRead($sdk)
    try {
        $entries = @(
            'lib/net462/Microsoft.Web.WebView2.Core.dll', 'lib/net462/Microsoft.Web.WebView2.WinForms.dll',
            'build/native/x64/WebView2Loader.dll', 'LICENSE.txt', 'NOTICE.txt'
        )
        foreach ($file in $entries) {
            $dest = Join-Path $PSScriptRoot $native ([IO.Path]::GetFileName($file))
            [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry($file), $dest, $true)
        }
    } finally { $archive.Dispose() }

    $icon=Join-Path $PSScriptRoot '.build\journal.ico'
    Add-Type -AssemblyName System.Drawing
    $bmp=[Drawing.Bitmap]::new(64,64)
    $g=[Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode=[Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $bg=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(31,33,37))
    $paper=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(245,199,126))
    $ink=[Drawing.Pen]::new($bg,3)
    $gold=[Drawing.Pen]::new($paper,3)
    $g.FillRectangle($bg,1,1,62,62)
    $g.FillRectangle($paper,14,9,39,46)
    $g.DrawLine($ink,22,9,22,55)
    foreach($y in 18,31,44){$g.DrawLine($ink,10,$y,19,$y);$g.DrawLine($gold,8,$y,15,$y)}
    $g.FillPolygon($bg,[Drawing.Point[]]@([Drawing.Point]::new(32,22),[Drawing.Point]::new(46,32),[Drawing.Point]::new(32,42)))
    $ic=[Drawing.Icon]::FromHandle($bmp.GetHicon())
    $stream=[IO.File]::Create($icon)
    $ic.Save($stream)
    $stream.Dispose()
    $ic.Dispose()
    $g.Dispose()
    $bmp.Dispose()

    $compilerArgs = @('/nologo','/platform:x64','/optimize+','/codepage:65001','/r:System.Drawing.dll')
    $windowArgs = @(
        '/target:winexe', "/win32icon:$icon", '/r:System.Windows.Forms.dll', '/r:System.Web.Extensions.dll',
        "/r:$native/Microsoft.Web.WebView2.Core.dll", "/r:$native/Microsoft.Web.WebView2.WinForms.dll",
        "/out:$native/Window.exe"
    )
    $windowArgs += @(Get-ChildItem -LiteralPath app -Filter *.cs -File | Where-Object Name -ne Render.cs | Sort-Object Name | ForEach-Object { $_.FullName })
    & $csc @compilerArgs @windowArgs
    if ($LASTEXITCODE) { throw 'Window build failed.' }
    & $csc @compilerArgs /target:exe /unsafe "/out:$native/Render.exe" 'app\Render.cs'
    if ($LASTEXITCODE) { throw 'Renderer build failed.' }

    # List static assets explicitly. Extra files in the source or work trees must not ship.
    $web = @(
        'board.js','editor.css','gallery.css','gallery.js','index.html','music.css','music.js',
        'phone.css','phone.html','phone.js','player.js','receive.js','studio.js','themes.js'
    )
    $tracks = @(
        '58fa5472de802fe66b4d966777f3a364.mp3','818d4335844f8f12eaba0e7c98f314e1.mp3',
        '898d7ee5d5789f72b15f05b425905389.mp3','a3fccd41927e1d05bf4db9a439d0bf9d.mp3',
        'afaef24b041810a91abda54c1b657f0b.mp3'
    )
    $catalog = Get-Content -LiteralPath 'app/songs/catalog.json' -Raw -Encoding UTF8 | ConvertFrom-Json
    if (Compare-Object $tracks $catalog.key -CaseSensitive) { throw 'Bundled music list does not match the catalog.' }
    $files = @('--add-data','app/rhythm.json;.')
    foreach ($file in $web) {
        $files += @('--add-data',"app/web/$file;web")
    }
    foreach ($file in ($tracks + @('CREDITS.txt','catalog.json','online.json'))) {
        $files += @('--add-data',"app/songs/$file;songs")
    }
    $tools = @(
        'Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll','WebView2Loader.dll',
        'Window.exe','Render.exe','LICENSE.txt','NOTICE.txt'
    )
    foreach ($file in $tools) {
        $files += @('--add-data',"$native/$file;tools")
    }
    $segno = & $Python -X utf8 -B -c "from importlib.metadata import distribution; d=distribution('segno'); print(next(d.locate_file(f) for f in d.files if f.name=='LICENSE'))"
    if ($LASTEXITCODE -or -not (Test-Path -LiteralPath $segno -PathType Leaf)) { throw 'Missing Segno license.' }
    Copy-Item -LiteralPath $segno -Destination "$native/segno-LICENSE.txt" -Force
    $files += @('--add-data',"$native/segno-LICENSE.txt;tools")
    if (-not $SkipFfmpeg) {
        $ffmpeg = 'app/tools/ffmpeg.exe'
        if (-not (Test-Path -LiteralPath $ffmpeg -PathType Leaf)) {
            $ffmpeg = & $Python -X utf8 -B -c "from pathlib import Path; import imageio_ffmpeg as m; print(next((Path(m.__file__).parent/'binaries').glob('ffmpeg-win-x86_64-*.exe')))"
            if ($LASTEXITCODE) { throw 'Missing Windows FFmpeg. Install requirements-build.txt.' }
        }
        Copy-Item -LiteralPath $ffmpeg -Destination "$native/ffmpeg.exe" -Force
        $files += @('--add-data',"$native/ffmpeg.exe;tools")
    }

    $skip = @('tkinter','numpy','matplotlib','IPython','pytest','imageio_ffmpeg')
    if ($SkipHeif) { $skip += @('pillow_heif','_pillow_heif') }
    foreach ($module in $skip) { $files += @('--exclude-module',$module) }
    $options = @(
        '--noconfirm','--onefile','--windowed','--noupx','--icon',$icon,'--version-file','app/version.txt',
        '--name',$name,'--distpath',$dist,'--workpath',$work,'--specpath','.','--log-level','WARN'
    )
    & $Python -X utf8 -B -m PyInstaller @options @files 'app/main.py'
    if ($LASTEXITCODE) { throw 'Packaging failed.' }
    Get-Item -LiteralPath (Join-Path $dist "$name.exe") | Select-Object FullName, Length
} finally {
    $env:PYINSTALLER_CONFIG_DIR = $previousCache
    Pop-Location
}
