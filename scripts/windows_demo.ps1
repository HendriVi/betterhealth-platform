# Local-only synthetic demo launcher. Does not install software, alter the app or buy services.
[CmdletBinding()]
param(
    [ValidateSet('Start', 'Stop', 'Configure', 'Diagnose', 'Repair', 'Update')]
    [string]$Action = 'Start',
    [switch]$NoBrowser
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$stateDirectory = Join-Path $projectRoot '.local/windows-demo'
$composeEnvironment = Join-Path $stateDirectory 'compose.env'
$composeFile = Join-Path $projectRoot 'infrastructure/compose.local-demo.yml'
$utf8 = New-Object System.Text.UTF8Encoding($false)

function New-DemoToken([int]$Bytes, [bool]$Padding = $false) {
    $buffer = New-Object byte[] $Bytes
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $generator.GetBytes($buffer) } finally { $generator.Dispose() }
    $value = [Convert]::ToBase64String($buffer).Replace('+', '-').Replace('/', '_')
    if (-not $Padding) { $value = $value.TrimEnd('=') }
    return $value
}
function Write-DemoFile([string]$Name, [string]$Value) {
    [IO.File]::WriteAllText((Join-Path $stateDirectory $Name), $Value, $utf8)
}
function Invoke-DemoDocker([string[]]$Arguments) {
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw 'Docker reported a failure. No demo volumes were deleted. Keep this window open to read the error.'
    }
}
function Invoke-DemoCompose([string[]]$Arguments) {
    Invoke-DemoDocker -Arguments (@('compose', '--project-name', 'betterhealth-windows-demo', '--env-file', $composeEnvironment, '-f', $composeFile) + $Arguments)
}
function Initialize-DemoConfiguration {
    $appFile = Join-Path $stateDirectory 'app.env'
    if (Test-Path $appFile) {
        $lines = [IO.File]::ReadAllLines($appFile)
        foreach ($required in @('ENVIRONMENT=development', 'SYNTHETIC_PREVIEW=true', 'CLINICAL_ACTIVATION=false', 'PRODUCT_ACTIVATION=false', 'PILOT_ACTIVATION=false', 'PAYMENT_PROVIDER=local_sandbox', 'PUBLIC_URL=http://127.0.0.1:3000', 'S3_ENDPOINT=http://storage:9000', 'S3_BUCKET=betterhealth-synthetic-local', 'REDIS_URL=redis://redis:6379/0')) {
            if ($lines -notcontains $required) { throw 'Existing configuration is not the isolated synthetic demo. It was not overwritten.' }
        }
        $databaseLine = @($lines | Where-Object { $_ -like 'DATABASE_URL=*' })
        if ($databaseLine.Count -ne 1 -or $databaseLine[0] -notmatch '^DATABASE_URL=postgresql\+psycopg://betterhealth_demo:[A-Za-z0-9_-]+@db:5432/betterhealth_synthetic_windows$') { throw 'Refusing a database outside the generated local synthetic configuration.' }
        foreach ($name in @('compose.env', 'database.env', 's3.json', 'demo-password', 'sign-in.txt')) {
            if (-not (Test-Path (Join-Path $stateDirectory $name))) {
                throw 'Local configuration is incomplete. Keep the original .local folder; encryption keys will not be regenerated automatically.'
            }
        }
        return
    }
    if ($Action -ne 'Configure') {
        $existingVolumes = @(& docker volume ls --quiet --filter 'label=com.docker.compose.project=betterhealth-windows-demo')
        if ($LASTEXITCODE -ne 0) { throw 'Could not check existing demo volumes.' }
        if ($existingVolumes.Count -gt 0) {
            throw 'Saved demo data already exists, but this folder lacks its configuration. Reuse the original extracted folder and its .local directory. No keys or volumes were changed.'
        }
    }
    [IO.Directory]::CreateDirectory($stateDirectory) | Out-Null
    if ([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) {
        $acl = Get-Acl $stateDirectory
        $acl.SetAccessRuleProtection($true, $false)
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent().User
        $rule = New-Object Security.AccessControl.FileSystemAccessRule($identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $acl.SetAccessRule($rule)
        foreach ($sid in @('S-1-5-18', 'S-1-5-32-544')) {
            $principal = New-Object Security.Principal.SecurityIdentifier($sid)
            $rule = New-Object Security.AccessControl.FileSystemAccessRule($principal, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
            $acl.SetAccessRule($rule)
        }
        Set-Acl -Path $stateDirectory -AclObject $acl
    }
    $password = 'dev-' + (New-DemoToken 24)
    $dbPassword = New-DemoToken 32
    $s3Password = New-DemoToken 32
    $config = [ordered]@{
        ENVIRONMENT = 'development'
        SYNTHETIC_PREVIEW = 'true'
        PUBLIC_URL = 'http://127.0.0.1:3000'
        DATABASE_URL = "postgresql+psycopg://betterhealth_demo:${dbPassword}@db:5432/betterhealth_synthetic_windows"
        REDIS_URL = 'redis://redis:6379/0'
        BETTERHEALTH_DEV_PASSWORD = $password
        SECRET_KEY = (New-DemoToken 64)
        TOTP_ENCRYPTION_KEY = (New-DemoToken 32 $true)
        OBJECT_ENCRYPTION_KEY = (New-DemoToken 32 $true)
        AUDIT_SIGNING_KEY = (New-DemoToken 64)
        OPS_TOKEN = (New-DemoToken 48)
        TRUSTED_HOSTS = '["localhost","127.0.0.1","api"]'
        S3_ENDPOINT = 'http://storage:9000'
        S3_ACCESS_KEY = 'windows-local-demo'
        S3_SECRET_KEY = $s3Password
        S3_BUCKET = 'betterhealth-synthetic-local'
        MAIL_MODE = 'local_outbox'
        PAYMENT_PROVIDER = 'local_sandbox'
        PRODUCT_ACTIVATION = 'false'
        CLINICAL_ACTIVATION = 'false'
        PILOT_ACTIVATION = 'false'
        PUBLIC_ENROLLMENT_ENABLED = 'false'
        ENFORCE_STAFF_MFA = 'false'
        BACKUP_SCHEDULE_ENABLED = 'false'
        NO_PROXY = 'localhost,127.0.0.1,db,redis,storage,api'
    }
    # Windows environment variable names are case-insensitive; a single NO_PROXY is sufficient.
    $appText = ($config.GetEnumerator() | ForEach-Object { $_.Key + '=' + $_.Value }) -join "`n"
    Write-DemoFile 'app.env' ($appText + "`n")
    Write-DemoFile 'database.env' "POSTGRES_USER=betterhealth_demo`nPOSTGRES_PASSWORD=$dbPassword`nPOSTGRES_DB=betterhealth_synthetic_windows`n"
    $storage = @{ identities = @(@{ name = 'fictional-demo'; credentials = @(@{ accessKey = 'windows-local-demo'; secretKey = $s3Password }); actions = @('Admin', 'Read', 'Write', 'List') }) }
    Write-DemoFile 's3.json' ($storage | ConvertTo-Json -Depth 8)
    Write-DemoFile 'demo-password' $password
    $directory = $stateDirectory.Replace('\', '/')
    Write-DemoFile 'compose.env' "DEMO_CONFIG_DIR=$directory`n"
    Write-DemoFile 'sign-in.txt' "BetterHealth LOCAL SYNTHETIC DEMO ONLY`r`n`r`nOpen: http://127.0.0.1:3000/`r`nClient: synthetic-patient-01@example.com`r`nClinician: synthetic-clinician@example.com`r`nPassword for both: $password`r`n`r`nThe page also has Open client demo / Open clinician demo buttons.`r`nKeep this .local folder with your saved Docker volumes. Never use real patient information.`r`n"
}

function Get-DemoHealth([ValidateRange(1, 65535)][int]$Port = 3000) {
    # Windows PowerShell 5 can apply a system proxy even to a loopback request.
    # Bypass it only for this fixed local HTTP endpoint; never change system settings.
    $request = [Net.HttpWebRequest]::Create(('http://127.0.0.1:{0}/health/ready' -f $Port))
    $request.Proxy = $null
    $request.Timeout = 5000
    $request.ReadWriteTimeout = 5000
    $response = $null
    $reader = $null
    try {
        $response = $request.GetResponse()
        $reader = New-Object IO.StreamReader($response.GetResponseStream())
        return ($reader.ReadToEnd() | ConvertFrom-Json)
    } finally {
        if ($reader) { $reader.Dispose() }
        if ($response) { $response.Dispose() }
    }
}
function Read-DemoInspection([string[]]$Arguments) {
    $previous = $ErrorActionPreference
    try {
        # A stopped container is diagnostic information, not a reason to abort this report.
        $ErrorActionPreference = 'Continue'
        $lines = @(& docker @Arguments 2>$null)
        return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Lines = $lines }
    } finally { $ErrorActionPreference = $previous }
}
function Show-DemoConnectionCheck {
    $report = New-Object 'System.Collections.Generic.List[string]'
    $report.Add('BetterHealth local connection check - read-only')
    $report.Add('This check does not rebuild, restart, delete or reconfigure services.')
    $report.Add('')
    $result = Read-DemoInspection -Arguments @('context', 'show')
    if ($result.ExitCode -eq 0) { $report.Add('Docker context: ' + ($result.Lines -join ' ')) }
    if ($env:DOCKER_HOST) { $report.Add('DOCKER_HOST override is set. Its value is withheld.') }
    $result = Read-DemoInspection -Arguments @('context', 'inspect', '--format', '{{.Endpoints.docker.Host}}')
    $endpoint = $result.Lines -join ''
    if ($endpoint.StartsWith('npipe:')) { $report.Add('Engine connection: Windows named pipe') }
    elseif ($endpoint.StartsWith('unix:')) { $report.Add('Engine connection: Unix socket') }
    elseif ($endpoint) { $report.Add('Engine connection: network/remote endpoint (address withheld)') }
    if (-not (Test-Path $composeEnvironment)) {
        $report.Add('No local-demo configuration was found in this extracted folder.')
    } else {
        $base = @('compose', '--project-name', 'betterhealth-windows-demo', '--env-file', $composeEnvironment, '-f', $composeFile)
        $report.Add('')
        $report.Add('Local-demo containers:')
        $result = Read-DemoInspection -Arguments ($base + @('ps', '-a', '--format', 'json'))
        $rows = $result.Lines
        if ($result.ExitCode -ne 0) {
            $report.Add('Could not inspect containers. Check that Docker Desktop is running.')
        } elseif (-not $rows.Count) {
            $report.Add('No containers found for this local-demo project.')
        } else {
            try {
                try { $containers = @(($rows -join "`n") | ConvertFrom-Json) }
                catch { $containers = @($rows | ForEach-Object { $_ | ConvertFrom-Json }) }
                foreach ($container in $containers) {
                    $ports = @($container.Publishers | Where-Object { $_ -and $_.PublishedPort -gt 0 } | ForEach-Object { '{0}:{1}->{2}' -f $_.URL, $_.PublishedPort, $_.TargetPort }) -join ', '
                    if (-not $ports) { $ports = '(not published to Windows)' }
                    $report.Add(('{0}: state={1}; health={2}; ports={3}' -f $container.Service, $container.State, $container.Health, $ports))
                }
            } catch { $report.Add('Docker returned an unexpected container-status format.') }
        }
        $code = "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:3000/health/ready',timeout=5).read().decode())"
        $result = Read-DemoInspection -Arguments ($base + @('exec', '-T', 'api', 'python', '-c', $code))
        if ($result.ExitCode -eq 0) {
            try {
                $insideHealth = ($result.Lines -join '') | ConvertFrom-Json
                $report.Add('API check INSIDE Docker: ' + $insideHealth.status)
            } catch { $report.Add('API check INSIDE Docker: response was not valid readiness JSON') }
        } else { $report.Add('API check INSIDE Docker: unavailable') }
    }
    try {
        $health = Get-DemoHealth
        $report.Add('Windows connection to 127.0.0.1:3000 (direct, without proxy): ' + $health.status)
        if ($health.status -eq 'ready' -and $health.clinical_activation -eq $false -and $health.profile -eq 'synthetic_review') {
            $report.Add('READY: open http://127.0.0.1:3000/ in Edge or Chrome.')
        } else { $report.Add('The local response did not match the expected synthetic demo.') }
    } catch { $report.Add('Windows connection to 127.0.0.1:3000 (direct, without proxy): FAILED') }
    $report.Add('')
    $report.Add('This report excludes passwords, keys, environment file contents and patient records.')
    $report | ForEach-Object { Write-Host $_ }
    if (Test-Path $stateDirectory) {
        Write-DemoFile 'connection-check.txt' (($report -join "`r`n") + "`r`n")
        Write-Host ''
        Write-Host 'Saved as .local/windows-demo/connection-check.txt. Send that report in this conversation.'
    }
}

$demoStage = 'checking Docker Desktop'
try {
    Set-Location $projectRoot
    if (-not (Test-Path (Join-Path $projectRoot 'backend/app/main.py'))) { throw 'Extract the complete ZIP before starting BetterHealth.' }
    if ($Action -eq 'Configure') {
        Initialize-DemoConfiguration
        Write-Host 'Local synthetic configuration generated. No services started.'
        exit 0
    }
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Open Docker Desktop first. It must be installed with Linux containers enabled.' }
    if ($Action -eq 'Diagnose') { Show-DemoConnectionCheck; exit 0 }
    $engine = & docker info --format '{{.OSType}}' 2>$null
    if ($LASTEXITCODE -ne 0 -or $engine -ne 'linux') { throw 'Open Docker Desktop and wait for Engine running. Use Linux containers.' }
    & docker compose version | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose is required; update Docker Desktop.' }
    if ($Action -eq 'Stop') {
        if (-not (Test-Path $composeEnvironment)) { Write-Host 'This folder has no running local demo to stop.'; exit 0 }
        Invoke-DemoCompose -Arguments @('stop')
        Write-Host 'BetterHealth stopped. Your fictional records and volumes were kept.'
        exit 0
    }
    $demoStage = 'checking local configuration'
    if ($Action -in @('Repair', 'Update') -and -not (Test-Path (Join-Path $stateDirectory 'app.env'))) {
        throw 'Use Repair or Update in the ORIGINAL BetterHealth folder containing .local/windows-demo. No new credentials or keys were generated.'
    }
    Initialize-DemoConfiguration
    if ($Action -in @('Repair', 'Update')) {
        if ($Action -eq 'Update') {
            $demoStage = 'checking the existing backend image'
            $existingImage = Read-DemoInspection -Arguments @('image', 'inspect', '--format', '{{.Id}}', 'betterhealth:windows-local-core')
            if ($existingImage.ExitCode -ne 0) { throw 'The existing backend image is missing. Keep your saved configuration and use Start-BetterHealth.cmd.' }
            Write-Host 'Updating the client interface using your existing backend and synthetic credentials.'
            $demoStage = 'building the updated app interface'
            $passwordFile = Join-Path $stateDirectory 'demo-password'
            Invoke-DemoDocker -Arguments @('build', '-f', 'Dockerfile.local-demo', '--secret', "id=demo_password,src=$passwordFile", '-t', 'betterhealth:windows-local-demo', '.')
        }
        Write-Host 'Restarting only the local API, using your existing settings.'
        Write-Host 'The database, stored files, worker and encryption keys are kept.'
        if ($Action -eq 'Repair') { Write-Host 'No downloads or builds are requested.' }
        $demoStage = 'validating the repaired local network configuration'
        Invoke-DemoCompose -Arguments @('config', '--quiet')
        $demoStage = 'reconnecting the API to localhost'
        Invoke-DemoCompose -Arguments @('up', '-d', '--no-deps', '--no-build', '--pull', 'never', '--force-recreate', '--wait', '--wait-timeout', '240', 'api')
    } else {
        Write-Host 'Starting BetterHealth locally. No hosting or payment account is used.'
        Write-Host 'The first run downloads/builds software and may take several minutes. Leave Docker Desktop running.'
        $demoStage = 'building the backend image'
        Invoke-DemoDocker -Arguments @('build', '-t', 'betterhealth:windows-local-core', '.')
        $passwordFile = Join-Path $stateDirectory 'demo-password'
        $demoStage = 'building the client and clinician interface'
        Invoke-DemoDocker -Arguments @('build', '-f', 'Dockerfile.local-demo', '--secret', "id=demo_password,src=$passwordFile", '-t', 'betterhealth:windows-local-demo', '.')
        Invoke-DemoCompose -Arguments @('config', '--quiet')
        $demoStage = 'starting database, queue and storage'
        Invoke-DemoCompose -Arguments @('up', '-d', 'db', 'redis', 'storage')
        $demoStage = 'migrating and preparing synthetic records'
        Invoke-DemoCompose -Arguments @('run', '--rm', '-T', 'migrate')
        Invoke-DemoCompose -Arguments @('run', '--rm', '-T', 'storage-init')
        Invoke-DemoCompose -Arguments @('run', '--rm', '-T', 'seed')
        $demoStage = 'starting API and worker'
        Invoke-DemoCompose -Arguments @('up', '-d', '--wait', '--wait-timeout', '240', 'api', 'worker')
    }
    $demoStage = 'checking queue and object storage'
    $dependencyCheck = "from redis import Redis; from app.core.config import get_settings; from app.integrations.providers import object_store; Redis.from_url(get_settings().redis_url).ping(); s=object_store(); s.client.head_bucket(Bucket=s.settings.s3_bucket); print('Queue and object storage ready')"
    Invoke-DemoCompose -Arguments @('exec', '-T', 'api', 'python', '-c', $dependencyCheck)
    $demoStage = 'checking the connection from Windows to the local API'
    $health = Get-DemoHealth
    if ($health.status -ne 'ready' -or $health.clinical_activation -ne $false -or $health.profile -ne 'synthetic_review') { throw 'The demo did not pass its readiness/clinical-release checks.' }
    Write-Host ''
    Get-Content (Join-Path $stateDirectory 'sign-in.txt') | ForEach-Object { Write-Host $_ }
    Write-Host ''
    Write-Host 'Ready. Double-click Stop-BetterHealth.cmd when finished. Do not remove Docker volumes to stop the demo.'
    if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:3000/' }
} catch {
    Write-Host ''
    Write-Host ('SETUP STOPPED during ' + $demoStage + ': ' + $_.Exception.Message) -ForegroundColor Red
    Write-Host 'Double-click Check-BetterHealth.cmd to inspect the existing services without rebuilding.'
    Write-Host 'No saved demo volumes were deleted.'
    exit 1
}
