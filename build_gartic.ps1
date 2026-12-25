$ErrorActionPreference = 'Stop'
$dst=Join-Path $PSScriptRoot 'payload\Gartic'
New-Item -Path $dst -ItemType Directory -Force | Out-Null
$version='1.0.4402.50'
$file=Join-Path (Split-Path -Parent $PSScriptRoot) 'webview.zip'
if(!(Test-Path -LiteralPath $file)){
    Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$version/microsoft.web.webview2.$version.nupkg" -OutFile $file
}
if((Get-FileHash -LiteralPath $file).Hash -ne 'CE932A5FC2E49A050839434EEC3D31F8FF0B7CB8E2FFCC79CB541B256F4B1F2B'){throw 'Unexpected WebView2 SDK'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive=[IO.Compression.ZipFile]::OpenRead($file)
try{
    foreach($entry in 'lib/net462/Microsoft.Web.WebView2.Core.dll','lib/net462/Microsoft.Web.WebView2.WinForms.dll','build/native/x64/WebView2Loader.dll','LICENSE.txt','NOTICE.txt'){
        $e=$archive.GetEntry($entry)
        [IO.Compression.ZipFileExtensions]::ExtractToFile($e,(Join-Path $dst $e.Name),$true)
    }
}finally{$archive.Dispose()}
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:exe /platform:x64 /optimize+ /codepage:65001 /r:System.Windows.Forms.dll /r:System.Drawing.dll "/r:$dst\Microsoft.Web.WebView2.WinForms.dll" "/r:$dst\Microsoft.Web.WebView2.Core.dll" "/out:$dst\OracleGartic.exe" "/win32icon:$PSScriptRoot\Oracle Kanwo Edition.ico" "$PSScriptRoot\src\windows\OracleGartic.cs"
if ($LASTEXITCODE) {throw 'Gartic host build failed'}
