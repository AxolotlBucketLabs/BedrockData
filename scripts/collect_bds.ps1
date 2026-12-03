param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('stable', 'preview')]
    [string] $Channel,

    [Parameter(Mandatory = $true)]
    [string] $Version,

    [switch] $Force
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$versionIndexPath = Join-Path $repoRoot 'catalog\versions.json'
$versionIndex = Get-Content -LiteralPath $versionIndexPath -Raw | ConvertFrom-Json
$build = $versionIndex.channels.$Channel
if ($build.version -ne $Version) {
    throw "Requested $Channel version $Version does not match the refreshed version index."
}

$target = [IO.Path]::GetFullPath((Join-Path $repoRoot "data\versions\$Channel\$Version"))
$repoPrefix = [IO.Path]::GetFullPath($repoRoot).TrimEnd('\') + '\'
if (-not $target.StartsWith($repoPrefix, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Snapshot path is outside the repository: $target"
}
if ((Test-Path -LiteralPath (Join-Path $target 'manifest.json')) -and -not $Force) {
    $existing = Get-Content -LiteralPath (Join-Path $target 'manifest.json') -Raw | ConvertFrom-Json
    if ($existing.source.sha1 -eq $build.sha1) {
        Write-Host "Snapshot $Channel/$Version is already current."
        exit 0
    }
}

$temporaryRoot = $env:RUNNER_TEMP
if ([string]::IsNullOrWhiteSpace($temporaryRoot)) {
    $temporaryRoot = [IO.Path]::GetTempPath()
}
$temporaryRoot = [IO.Path]::GetFullPath($temporaryRoot).TrimEnd('\')
$work = Join-Path $temporaryRoot "bedrockdata-$Channel-$Version-$([guid]::NewGuid().ToString('N'))"
$stage = Join-Path $work 'snapshot'
$bdsRoot = Join-Path $work 'bds'
$completed = $false
$addonBdsProcess = $null
New-Item -ItemType Directory -Path $stage, $bdsRoot -Force | Out-Null

function Set-ServerProperty([string] $Path, [string] $Name, [string] $Value) {
    $lines = [Collections.Generic.List[string]]::new()
    if (Test-Path -LiteralPath $Path) {
        $lines.AddRange([string[]](Get-Content -LiteralPath $Path))
    }
    $matched = $false
    for ($index = 0; $index -lt $lines.Count; $index++) {
        if ($lines[$index] -match "^\s*$([regex]::Escape($Name))=") {
            $lines[$index] = "$Name=$Value"
            $matched = $true
        }
    }
    if (-not $matched) {
        $lines.Add("$Name=$Value")
    }
    [IO.File]::WriteAllLines($Path, $lines, [Text.UTF8Encoding]::new($false))
}

function Stop-Server([Diagnostics.Process] $Process) {
    if ($null -ne $Process -and -not $Process.HasExited) {
        Stop-Process -Id $Process.Id -Force
        $Process.WaitForExit(10000) | Out-Null
    }
}

function Get-GeneratedDirectories([string] $Root) {
    $wanted = @('docs', 'documentation', 'json_schemas', 'api_metadata')
    $docsRoot = [IO.Path]::GetFullPath((Join-Path $Root 'docs')).TrimEnd('\')
    $docsPrefix = $docsRoot + '\'
    $directories = @(Get-ChildItem -LiteralPath $Root -Directory -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $wanted -contains $_.Name -and (Get-ChildItem -LiteralPath $_.FullName -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1) })
    return @($directories | Where-Object {
        $path = [IO.Path]::GetFullPath($_.FullName)
        $path -eq $docsRoot -or -not $path.StartsWith($docsPrefix, [StringComparison]::OrdinalIgnoreCase)
    })
}

try {
    $archive = Join-Path $work "bedrock-server-$Version.zip"
    Write-Host "Downloading official BDS $Version archive."
    Invoke-WebRequest -Uri $build.downloadUrl -OutFile $archive -Headers @{ 'Accept-Encoding' = 'identity' } -MaximumRedirection 10
    $actualSha1 = (Get-FileHash -LiteralPath $archive -Algorithm SHA1).Hash.ToLowerInvariant()
    if ($actualSha1 -ne $build.sha1) {
        throw "BDS archive checksum mismatch. Expected $($build.sha1), received $actualSha1."
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $bdsRoot -Force

    $serverExe = Join-Path $bdsRoot 'bedrock_server.exe'
    if (-not (Test-Path -LiteralPath $serverExe)) {
        throw 'The downloaded BDS archive did not contain bedrock_server.exe at its root.'
    }
    $propertiesPath = Join-Path $bdsRoot 'server.properties'
    Set-ServerProperty $propertiesPath 'server-name' 'BedrockData collector'
    Set-ServerProperty $propertiesPath 'online-mode' 'true'
    Set-ServerProperty $propertiesPath 'allow-list' 'false'
    Set-ServerProperty $propertiesPath 'server-port' '19132'
    Set-ServerProperty $propertiesPath 'server-portv6' '19133'
    Set-ServerProperty $propertiesPath 'transport' 'nethernet'
    Set-ServerProperty $propertiesPath 'content-log-console-output-enabled' 'true'
    Set-ServerProperty $propertiesPath 'content-log-file-enabled' 'false'

    $testConfigPath = Join-Path $bdsRoot 'test_config.json'
    @{
        generate_documentation = $true
        generate_api_metadata = $true
    } | ConvertTo-Json | Set-Content -LiteralPath $testConfigPath -Encoding utf8

    $docsLog = Join-Path $work 'documentation-server.log'
    $docsError = Join-Path $work 'documentation-server.err.log'
    $docsProcess = Start-Process -FilePath $serverExe -WorkingDirectory $bdsRoot -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $docsLog -RedirectStandardError $docsError
    $deadline = [DateTime]::UtcNow.AddMinutes(5)
    $previousFingerprint = ''
    $unchangedSince = [DateTime]::UtcNow
    $generated = @()
    while ([DateTime]::UtcNow -lt $deadline) {
        $generated = Get-GeneratedDirectories $bdsRoot
        $fingerprint = ($generated | ForEach-Object {
            $files = @(Get-ChildItem -LiteralPath $_.FullName -File -Recurse -ErrorAction SilentlyContinue)
            '{0}:{1}:{2}' -f $_.FullName, $files.Count, (($files | Measure-Object -Property Length -Sum).Sum)
        }) -join '|'
        if ($fingerprint -and $fingerprint -ne $previousFingerprint) {
            $previousFingerprint = $fingerprint
            $unchangedSince = [DateTime]::UtcNow
        }
        if ($fingerprint -and ([DateTime]::UtcNow - $unchangedSince).TotalSeconds -ge 10) {
            break
        }
        if ($docsProcess.HasExited) {
            break
        }
        Start-Sleep -Seconds 3
    }
    Stop-Server $docsProcess
    if ($generated.Count -eq 0) {
        $logTail = if (Test-Path -LiteralPath $docsLog) { (Get-Content -LiteralPath $docsLog -Tail 50) -join "`n" } else { '(no BDS log)' }
        throw "BDS did not generate documentation or schemas. Server output:`n$logTail"
    }

    foreach ($directory in $generated) {
        $destination = Join-Path $stage $directory.Name
        if (Test-Path -LiteralPath $destination) {
            $destination = Join-Path $stage "generated-$($directory.Name)"
        }
        Copy-Item -LiteralPath $directory.FullName -Destination $destination -Recurse
    }
    Get-ChildItem -LiteralPath $bdsRoot -File -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -in @('api_metadata.json', 'api_metadata.jsonc') } |
        ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $stage $_.Name) -Force }
    Remove-Item -LiteralPath $testConfigPath -Force

    & python (Join-Path $repoRoot 'scripts\build_vanilla_export.py') $stage
    if ($LASTEXITCODE -ne 0) {
        throw "Could not build the BDS vanilla data export. Python exited with $LASTEXITCODE."
    }
    $vanillaCatalog = Get-Content -LiteralPath (Join-Path $stage 'vanilla\catalog.json') -Raw | ConvertFrom-Json

    $addonStatus = 'unavailable'
    $addonFailure = ''
    $addonPayload = $null
    $addonAttemptedAt = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    try {
        $addonSource = Join-Path $repoRoot 'addon'
        $addonPackRoot = Join-Path $bdsRoot 'development_behavior_packs\BedrockDataCollector'
        New-Item -ItemType Directory -Path $addonPackRoot -Force | Out-Null
        Copy-Item -Path (Join-Path $addonSource '*') -Destination $addonPackRoot -Recurse -Force

        $addonWorldName = 'BedrockData Addon'
        $addonWorldRoot = Join-Path $bdsRoot "worlds\$addonWorldName"
        New-Item -ItemType Directory -Path $addonWorldRoot -Force | Out-Null
        $addonPackManifest = Get-Content -LiteralPath (Join-Path $addonPackRoot 'manifest.json') -Raw | ConvertFrom-Json
        $worldBehaviorPacks = @([ordered]@{
            pack_id = $addonPackManifest.header.uuid
            version = $addonPackManifest.header.version
        })
        ConvertTo-Json -InputObject $worldBehaviorPacks -Depth 10 | Set-Content -LiteralPath (Join-Path $addonWorldRoot 'world_behavior_packs.json') -Encoding utf8
        Set-ServerProperty $propertiesPath 'level-name' $addonWorldName

        $addonPayloadPath = Join-Path $work 'addon-game-data.json'
        $addonServerLog = Join-Path $work 'addon-server.log'
        $addonServerError = Join-Path $work 'addon-server.err.log'
        $addonBdsProcess = Start-Process -FilePath $serverExe -WorkingDirectory $bdsRoot -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput $addonServerLog -RedirectStandardError $addonServerError

        $addonDeadline = [DateTime]::UtcNow.AddMinutes(3)
        $completeMarker = 'BEDROCKDATA_COMPLETE [0-9]+'
        while ([DateTime]::UtcNow -lt $addonDeadline -and
            (-not (Test-Path -LiteralPath $addonServerLog) -or -not (Select-String -LiteralPath $addonServerLog -Pattern $completeMarker -Quiet))) {
            if ($addonBdsProcess.HasExited) {
                $logTail = if (Test-Path -LiteralPath $addonServerLog) { (Get-Content -LiteralPath $addonServerLog -Tail 50) -join "`n" } else { '(no BDS log)' }
                throw "BDS exited before the addon sent its data. Server output:`n$logTail"
            }
            Start-Sleep -Seconds 2
        }
        if (-not (Test-Path -LiteralPath $addonServerLog) -or -not (Select-String -LiteralPath $addonServerLog -Pattern $completeMarker -Quiet)) {
            $serverTail = if (Test-Path -LiteralPath $addonServerLog) { (Get-Content -LiteralPath $addonServerLog -Tail 50) -join "`n" } else { '(no BDS log)' }
            throw "The BDS addon did not finish data collection within three minutes. Server output:`n$serverTail"
        }
        Start-Sleep -Seconds 2
        Stop-Server $addonBdsProcess
        & python (Join-Path $repoRoot 'scripts\parse_addon_dump.py') $addonServerLog $addonPayloadPath
        if ($LASTEXITCODE -ne 0) {
            throw "Could not parse the BDS Script API data from its content log. Python exited with $LASTEXITCODE."
        }
        $addonPayload = Get-Content -LiteralPath $addonPayloadPath -Raw | ConvertFrom-Json
        foreach ($key in @('blockStates', 'blockTypes', 'itemTypes', 'entityTypes')) {
            if (@($addonPayload.$key).Count -eq 0) {
                throw "The BDS addon returned no $key records."
            }
        }
        $addonStatus = 'complete'
    } catch {
        $addonFailure = $_.Exception.Message
        Write-Warning "BDS Script API collection is unavailable for $Channel/$Version. $addonFailure"
    } finally {
        Stop-Server $addonBdsProcess
    }

    if ($addonStatus -eq 'complete') {
        $addonCollectedAt = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
        $addonExport = [ordered]@{
            schemaVersion = 1
            sourceVersion = $Version
            collectedAt = $addonCollectedAt
            blockStates = $addonPayload.blockStates
            blockTypes = $addonPayload.blockTypes
            itemTypes = $addonPayload.itemTypes
            entityTypes = $addonPayload.entityTypes
        }
        $addonOutput = Join-Path $stage 'addon\game_data.json'
        New-Item -ItemType Directory -Path (Split-Path -Parent $addonOutput) -Force | Out-Null
        $addonExport | ConvertTo-Json -Depth 100 | Set-Content -LiteralPath $addonOutput -Encoding utf8
    }

    Set-ServerProperty $propertiesPath 'level-name' 'BedrockData Registry'
    $registryRoot = Join-Path $stage 'registry'
    $registryLog = Join-Path $work 'registry-server.log'
    $registryError = Join-Path $work 'registry-server.err.log'
    $registryDumper = Join-Path $repoRoot 'cmd\registry-dump\registry-dump.exe'
    if (-not (Test-Path -LiteralPath $registryDumper)) {
        throw "Registry dumper executable is missing: $registryDumper"
    }
    $registryStatus = 'unavailable'
    $registryFailure = ''
    $exportMetadata = $null
    $refreshTokenFile = $env:BEDROCKDATA_MICROSOFT_REFRESH_TOKEN_FILE
    if ([string]::IsNullOrWhiteSpace($refreshTokenFile) -or -not (Test-Path -LiteralPath $refreshTokenFile -PathType Leaf)) {
        throw 'The Microsoft refresh-token file is missing. The authenticated registry collector cannot run.'
    }
    try {
        $serverProcess = Start-Process -FilePath $serverExe -WorkingDirectory $bdsRoot -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput $registryLog -RedirectStandardError $registryError
        $readyDeadline = [DateTime]::UtcNow.AddMinutes(2)
        while ([DateTime]::UtcNow -lt $readyDeadline) {
            if ($serverProcess.HasExited) {
                $logTail = if (Test-Path -LiteralPath $registryLog) { (Get-Content -LiteralPath $registryLog -Tail 50) -join "`n" } else { '(no BDS log)' }
                throw "BDS exited before registry capture. Server output:`n$logTail"
            }
            if ((Test-Path -LiteralPath $registryLog) -and (Select-String -LiteralPath $registryLog -Pattern 'Server started' -Quiet)) {
                break
            }
            Start-Sleep -Seconds 2
        }
        if (-not (Test-Path -LiteralPath $registryLog) -or -not (Select-String -LiteralPath $registryLog -Pattern 'Server started' -Quiet)) {
            throw 'BDS did not report that the registry server started within two minutes.'
        }

        $refreshToken = [IO.File]::ReadAllText($refreshTokenFile).Trim()
        if ([string]::IsNullOrWhiteSpace($refreshToken)) {
            throw 'The Microsoft refresh-token file is empty.'
        }
        $env:BEDROCKDATA_MICROSOFT_REFRESH_TOKEN = $refreshToken
        try {
            $registryOutput = @(& $registryDumper --auth --refresh-token-out $refreshTokenFile --address 'http://127.0.0.1:19132' --transport nethernet --timeout 4m --out $registryRoot 2>&1)
        } finally {
            Remove-Item Env:BEDROCKDATA_MICROSOFT_REFRESH_TOKEN -ErrorAction SilentlyContinue
            $refreshToken = $null
        }
        $registryExitCode = $LASTEXITCODE
        if ($registryExitCode -ne 0) {
            $registryDetails = ($registryOutput | ForEach-Object { $_.ToString() }) -join ' '
            throw "Gophertunnel registry collection failed with exit code $registryExitCode. $registryDetails"
        }
        $registryOutput | ForEach-Object { Write-Host $_ }
        $registryStatus = 'complete'
    } catch {
        $registryFailure = $_.Exception.Message
        $unsupportedPreviewProtocol = $Channel -eq 'preview' -and $registryFailure -match 'server reports Bedrock .* protocol \d+, but Gophertunnel .* supports Bedrock .* protocol \d+'
        if (-not $unsupportedPreviewProtocol) {
            throw "Authenticated network registry capture failed for $Channel/$Version. $registryFailure"
        }
        Write-Warning "Gophertunnel does not support the preview protocol for $Version yet. Keeping the extracted BDS data and marking network registry data unavailable."
    } finally {
        Stop-Server $serverProcess
    }

    if ($registryStatus -eq 'complete') {
        $customiesRoot = Join-Path $stage 'customies'
        & python (Join-Path $repoRoot 'scripts\build_customies_export.py') $registryRoot $customiesRoot
        if ($LASTEXITCODE -ne 0) {
            throw "Could not build the Customies data export. Python exited with $LASTEXITCODE."
        }
        $exportMetadata = Get-Content -LiteralPath (Join-Path $registryRoot 'Extracted_Data\export_metadata.json') -Raw | ConvertFrom-Json
    }
    $documentationFileCount = 0
    foreach ($directoryName in @('docs', 'documentation')) {
        $documentationPath = Join-Path $stage $directoryName
        if (Test-Path -LiteralPath $documentationPath) {
            $documentationFileCount += @(Get-ChildItem -LiteralPath $documentationPath -File -Recurse -ErrorAction SilentlyContinue).Count
        }
    }
    $schemaFileCount = 0
    foreach ($schemaPath in @('docs\json_schemas', 'json_schemas')) {
        $fullSchemaPath = Join-Path $stage $schemaPath
        if (Test-Path -LiteralPath $fullSchemaPath) {
            $schemaFileCount += @(Get-ChildItem -LiteralPath $fullSchemaPath -File -Recurse -ErrorAction SilentlyContinue).Count
        }
    }
    $collectedAt = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    $registryMetadata = [ordered]@{
        status = $registryStatus
        attemptedAt = $collectedAt
    }
    if ($registryStatus -eq 'complete') {
        $registryMetadata.gophertunnel = $exportMetadata.Gophertunnel
        $registryMetadata.clientVersion = $exportMetadata.ClientVersion
        $registryMetadata.clientProtocol = $exportMetadata.ClientProtocol
        $registryMetadata.serverBaseGameVersion = $exportMetadata.ServerBaseGameVersion
        $registryMetadata.itemCount = $exportMetadata.ItemCount
        $registryMetadata.itemDataCount = $exportMetadata.ComponentItemCount
        $registryMetadata.customBlockCount = $exportMetadata.CustomBlockCount
        $registryMetadata.entityIdentifierCount = $exportMetadata.EntityIdentifierCount
    } else {
        $registryMetadata.reason = $registryFailure
    }
    $addonMetadata = [ordered]@{
        status = $addonStatus
        attemptedAt = $addonAttemptedAt
    }
    if ($addonStatus -eq 'complete') {
        $addonMetadata.blockStateCount = @($addonPayload.blockStates).Count
        $addonMetadata.blockTypeCount = @($addonPayload.blockTypes).Count
        $addonMetadata.itemTypeCount = @($addonPayload.itemTypes).Count
        $addonMetadata.entityTypeCount = @($addonPayload.entityTypes).Count
    } else {
        $addonMetadata.reason = $addonFailure
    }
    $snapshot = [ordered]@{
        schemaVersion = 1
        channel = $Channel
        version = $Version
        platform = 'windows'
        collectedAt = $collectedAt
        source = [ordered]@{
            name = 'Minecraft Bedrock Dedicated Server'
            versionIndex = $versionIndex.source.url
            metadataUrl = $build.metadataUrl
            downloadUrl = $build.downloadUrl
            sha1 = $actualSha1
            sizeInBytes = (Get-Item -LiteralPath $archive).Length
        }
        registry = $registryMetadata
        addon = $addonMetadata
        vanillaDataTypeCount = $vanillaCatalog.datasetCount
        vanillaRecordCount = $vanillaCatalog.recordCount
        documentationFileCount = $documentationFileCount
        schemaFileCount = $schemaFileCount
    }
    $snapshot | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $stage 'manifest.json') -Encoding utf8

    & python (Join-Path $repoRoot 'scripts\validate_snapshot.py') $stage $Channel $Version
    if ($LASTEXITCODE -ne 0) {
        throw "Snapshot validation failed with exit code $LASTEXITCODE."
    }

    $parent = Split-Path -Parent $target
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    $backup = Join-Path $temporaryRoot "bedrockdata-backup-$Channel-$Version-$([guid]::NewGuid().ToString('N'))"
    $hadPrevious = Test-Path -LiteralPath $target
    if ($hadPrevious) {
        Move-Item -LiteralPath $target -Destination $backup
    }
    try {
        Move-Item -LiteralPath $stage -Destination $target
    } catch {
        if ($hadPrevious -and (Test-Path -LiteralPath $backup)) {
            Move-Item -LiteralPath $backup -Destination $target
        }
        throw
    }
    if ($hadPrevious -and (Test-Path -LiteralPath $backup)) {
        $backupPath = [IO.Path]::GetFullPath($backup)
        if (-not $backupPath.StartsWith($temporaryRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove path outside the temporary directory: $backupPath"
        }
        Remove-Item -LiteralPath $backup -Recurse -Force
    }

    $completed = $true
    Write-Host "Collected $Channel/$Version into $target"
} finally {
    if ($null -ne $docsProcess) { Stop-Server $docsProcess }
    if ($null -ne $addonBdsProcess) { Stop-Server $addonBdsProcess }
    if ($null -ne $serverProcess) { Stop-Server $serverProcess }
    $workPath = [IO.Path]::GetFullPath($work)
    if ($completed -and $workPath.StartsWith($temporaryRoot + '\', [StringComparison]::OrdinalIgnoreCase) -and $workPath -match '\bedrockdata-(stable|preview)-') {
        Remove-Item -LiteralPath $workPath -Recurse -Force -ErrorAction SilentlyContinue
    } elseif (-not $completed) {
        Write-Host "Preserving failed collection workspace for diagnosis: $workPath"
    }
}
