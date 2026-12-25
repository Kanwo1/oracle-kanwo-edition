param([string]$PythonExe)

$ErrorActionPreference = 'Stop'
$build = $PSScriptRoot
& (Join-Path $build 'build_gartic.ps1')
$output = Split-Path -Parent $build
$py = if ($PythonExe) { $PythonExe } else { 'python.exe' }
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$icon = Join-Path $build 'Oracle Kanwo Edition.ico'
$release = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
$updatePackage = Join-Path $output 'OracleStudent.oraupdate'
$updateBuild = Join-Path $build 'build_update.ps1'
$updater = Join-Path $build 'payload\OracleUpdate.exe'
$iconPng = Join-Path $build 'Oracle Kanwo.png'
$guide = Join-Path $output 'Инструкция Oracle Kanwo Edition.html'
$body = [IO.File]::ReadAllText((Join-Path $build 'guide_body.html'))
$iconData = [Convert]::ToBase64String([IO.File]::ReadAllBytes($iconPng))
[IO.File]::WriteAllText($guide, $body.Replace('__ICON_DATA__', 'data:image/png;base64,' + $iconData), [Text.UTF8Encoding]::new($false))
& $py (Join-Path $build 'build_payload.py') --release-version $release
if ($LASTEXITCODE -ne 0) { throw 'Role build failed.' }
& $updateBuild -ReleaseVersion $release -Compiler $csc -PackagePath $updatePackage

$helper = Join-Path $build 'payload\OracleNetwork.exe'
$helperSource = Join-Path $build 'src/windows/OracleNetwork.cs'
& $csc /nologo /codepage:65001 /target:winexe /platform:x64 /r:Microsoft.CSharp.dll /optimize+ "/out:$helper" "/win32icon:$icon" $helperSource
if ($LASTEXITCODE -ne 0) { throw 'Network helper build failed.' }

$setup = Join-Path $output 'OracleSetup.exe'
$temporarySetup = Join-Path $build 'OracleSetup.exe'
$teacher = Join-Path $build 'payload\OracleTeacher.exe'
$student = Join-Path $build 'payload\OracleStudent.exe'
$installerSource = Join-Path $build 'src/windows/OracleSetup.cs'
& $csc /nologo /codepage:65001 /target:winexe /platform:x64 /r:Microsoft.CSharp.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /optimize+ /main:OracleSetup "/out:$temporarySetup" "/win32icon:$icon" "/resource:$teacher,teacher" "/resource:$student,student" "/resource:$helper,network" "/resource:$updater,update" "/resource:$guide,guide" "/resource:$icon,icon" "/resource:$iconPng,graphic" $installerSource $helperSource
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed.' }

$metadata = Start-Process -FilePath $temporarySetup -ArgumentList '--check-package' -WindowStyle Hidden -Wait -PassThru
if ($metadata.ExitCode -ne 0) { throw 'Installer package check failed.' }
$network = Start-Process -FilePath $helper -ArgumentList 'check' -WindowStyle Hidden -Wait -PassThru
if ($network.ExitCode -ne 0) { throw 'Firewall rule validation failed.' }
Copy-Item -LiteralPath $temporarySetup -Destination $setup -Force
Get-Item -LiteralPath $setup,$updatePackage,$guide | Select-Object FullName,Length
