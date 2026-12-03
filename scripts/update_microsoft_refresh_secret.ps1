$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($env:RUNNER_TEMP)) {
    throw 'RUNNER_TEMP is not set. The Microsoft refresh-token file cannot be located.'
}
if ([string]::IsNullOrWhiteSpace($env:GH_TOKEN)) {
    throw 'GH_TOKEN is not set. The GitHub App token cannot update the repository secret.'
}

$tokenPath = Join-Path $env:RUNNER_TEMP 'bedrockdata-microsoft-refresh-token'
if (-not (Test-Path -LiteralPath $tokenPath -PathType Leaf)) {
    throw 'The Microsoft refresh-token file is missing.'
}

$token = [IO.File]::ReadAllText($tokenPath).Trim()
if ([string]::IsNullOrWhiteSpace($token)) {
    throw 'The Microsoft refresh-token file is empty.'
}

Write-Output "::add-mask::$token"
$startInfo = [Diagnostics.ProcessStartInfo]::new('gh')
$startInfo.UseShellExecute = $false
$startInfo.RedirectStandardInput = $true
$startInfo.RedirectStandardOutput = $true
$startInfo.RedirectStandardError = $true
[void]$startInfo.ArgumentList.Add('secret')
[void]$startInfo.ArgumentList.Add('set')
[void]$startInfo.ArgumentList.Add('BEDROCKDATA_MICROSOFT_REFRESH_TOKEN')
[void]$startInfo.ArgumentList.Add('--repo')
[void]$startInfo.ArgumentList.Add('AxolotlBucketLabs/BedrockData')

$process = [Diagnostics.Process]::Start($startInfo)
try {
    $stdout = $process.StandardOutput.ReadToEndAsync()
    $stderr = $process.StandardError.ReadToEndAsync()
    $process.StandardInput.Write($token)
    $process.StandardInput.Close()
    $process.WaitForExit()
    $null = $stdout.GetAwaiter().GetResult()
    $null = $stderr.GetAwaiter().GetResult()
    if ($process.ExitCode -ne 0) {
        throw 'GitHub could not update the Microsoft refresh-token secret. Check the GitHub App Secrets permission.'
    }
} finally {
    $process.Dispose()
    $token = $null
}

Write-Host 'Updated the Microsoft refresh-token secret.'
