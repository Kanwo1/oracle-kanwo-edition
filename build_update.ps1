param(
    [Parameter(Mandatory)][long]$ReleaseVersion,
    [Parameter(Mandatory)][string]$Compiler,
    [Parameter(Mandatory)][string]$PackagePath
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
$payload = Join-Path $PSScriptRoot 'payload'
$student = Join-Path $payload 'OracleStudent.exe'
$keyDirectory = Join-Path $env:LOCALAPPDATA 'Oracle Kanwo Build'
$keyFile = Join-Path $keyDirectory 'update-signing-key.bin'
$publicKey = Join-Path $payload 'update-public-key.xml'
$protection = [Security.Cryptography.DataProtectionScope]::CurrentUser
$parameters = [Security.Cryptography.CspParameters]::new(24)
$rsa = [Security.Cryptography.RSACryptoServiceProvider]::new(3072, $parameters)
$rsa.PersistKeyInCsp = $false
try {
    if ([IO.File]::Exists($keyFile)) {
        $secret = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($keyFile), $null, $protection)
        try { $rsa.FromXmlString([Text.Encoding]::UTF8.GetString($secret)) }
        finally { [Array]::Clear($secret, 0, $secret.Length) }
    } else {
        [void][IO.Directory]::CreateDirectory($keyDirectory)
        $secret = [Text.Encoding]::UTF8.GetBytes($rsa.ToXmlString($true))
        try {
            $protected = [Security.Cryptography.ProtectedData]::Protect($secret, $null, $protection)
            $newKey = [IO.File]::Open($keyFile, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
            try { $newKey.Write($protected, 0, $protected.Length) }
            finally { $newKey.Dispose() }
        } finally { [Array]::Clear($secret, 0, $secret.Length) }
    }
    [IO.File]::WriteAllText($publicKey, $rsa.ToXmlString($false), [Text.Encoding]::ASCII)
    $updater = Join-Path $payload 'OracleUpdate.exe'
    $source = Join-Path $PSScriptRoot 'src/windows/OracleUpdate.cs'
    & $Compiler /nologo /codepage:65001 /target:winexe /platform:x64 /optimize+ "/out:$updater" "/resource:$publicKey,update-public-key" $source
    if ($LASTEXITCODE -ne 0) { throw 'Update helper build failed.' }

    $header = [byte[]]::new(56)
    [Text.Encoding]::ASCII.GetBytes('ORCLUPD1').CopyTo($header, 0)
    [BitConverter]::GetBytes($ReleaseVersion).CopyTo($header, 8)
    $inputFile = [IO.File]::Open($student, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $temporary = $PackagePath + '.' + [Guid]::NewGuid().ToString('N') + '.tmp'
    try {
        [BitConverter]::GetBytes($inputFile.Length).CopyTo($header, 16)
        $sha = [Security.Cryptography.SHA256]::Create()
        try { $sha.ComputeHash($inputFile).CopyTo($header, 24) }
        finally { $sha.Dispose() }
        $signature = $rsa.SignData($header, [Security.Cryptography.CryptoConfig]::MapNameToOID('SHA256'))
        $inputFile.Position = 0
        $update = [IO.File]::Open($temporary, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
        try {
            $update.Write($header, 0, $header.Length)
            $update.Write($signature, 0, $signature.Length)
            $inputFile.CopyTo($update)
        } finally { $update.Dispose() }
        $confirmation = Start-Process -FilePath $updater -ArgumentList @('verify', ('"' + $temporary + '"')) -WindowStyle Hidden -Wait -PassThru
        if ($confirmation.ExitCode -ne 0) { throw 'Signed update failed verification.' }
        if ([IO.File]::Exists($PackagePath)) { [IO.File]::Replace($temporary, $PackagePath, [NullString]::Value) }
        else { [IO.File]::Move($temporary, $PackagePath) }
    } finally {
        $inputFile.Dispose()
        if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
    }
} finally { $rsa.Dispose() }
