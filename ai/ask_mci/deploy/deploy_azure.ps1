<#
.SYNOPSIS
  Deploys the Insights Assistant (ai/ask_mci) to Azure App Service (Linux, Python), or tears it down.

.DESCRIPTION
  Run from any folder; paths are resolved from this script. Needs the Azure CLI (az login done) and, for a
  deploy, ANTHROPIC_API_KEY in the environment. Holds no secrets: the API key and the optional access code
  are read from the environment at run time and sent to App Service as app settings. Nothing secret is
  printed or written to disk. Read deploy/RUNBOOK.md first.

  What a deploy does (each step is safe to rerun):
    1. checks the subscription and tenant, registers Microsoft.Web if needed
    2. creates the resource group, the Linux plan and the web app (Python), with a system-assigned identity
    3. sets the app settings (hosted mode, limits, executor), then the API key and access code separately
    4. turns on HTTPS only, TLS 1.2, FTPS off, the /health check, the start-up command
    5. builds a zip (the package, the saved report data, requirements without pytest) and deploys it
    6. smoke test: curl https://<app>/health

.EXAMPLE
  $env:ANTHROPIC_API_KEY = '<from the Anthropic Console>'   # in this shell only
  ./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix hp01

.EXAMPLE
  ./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix hp01 -DryRun     # prints the az commands, runs none

.EXAMPLE
  ./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix hp01 -Teardown   # deletes the resource group and everything in it
#>
#Requires -Version 7.0
[CmdletBinding()]
param(
    # Short unique tag for the names: mci-ask-<suffix> (web app, must be unique across Azure), -rg, -plan.
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-z0-9]{2,12}$')][string]$Suffix,
    [string]$Location = 'polandcentral',
    [ValidateSet('B1', 'F1', 'B2')][string]$Sku = 'B1',
    [string]$PythonVersion = '3.14',
    [string]$Subscription = 'Azure subscription 1',
    [string]$ExpectedTenant = '604bb414-82bb-499e-b1dd-cfa3bafd3a5c',
    # fixture: always the saved data. powerbi: the published model, falling back to the saved data.
    [ValidateSet('fixture', 'powerbi')][string]$Executor = 'fixture',
    [string]$DatasetId = '',
    [string]$WorkspaceId = '',
    [int]$RatePerIpHour = 20,
    [int]$DailyQuestions = 300,
    [double]$DailySpendUsd = 1.00,
    # Sends ASK_MCI_ACCESS_CODE from this shell's environment as an app setting (letters, digits, hyphens).
    [switch]$UseAccessCode,
    [switch]$DryRun,
    [switch]$Teardown,
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Name = "mci-ask-$Suffix"
$ResourceGroup = "$Name-rg"
$Plan = "$Name-plan"
$HostName = "$Name.azurewebsites.net"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$Package = Join-Path $RepoRoot 'ai\ask_mci'
$SavedData = Join-Path $RepoRoot 'docs\stage2\recon\expected_sql.csv'
$SecretNames = @('ANTHROPIC_API_KEY', 'ASK_MCI_ACCESS_CODE')

function Show-Args([string[]]$AzArgs) {
    # Masks secret values before anything reaches the console.
    ($AzArgs | ForEach-Object {
        $a = $_
        foreach ($n in $SecretNames) { if ($a -like "$n=*") { $a = "$n=***" } }
        if ($a -match '\s') { "'$a'" } else { $a }
    }) -join ' '
}

function Invoke-Az {
    param([Parameter(Mandatory)][string[]]$AzArgs, [switch]$ReadOnly, [switch]$Quiet)
    Write-Host "  az $(Show-Args $AzArgs)" -ForegroundColor DarkGray
    if ($DryRun) { return $null }  # a dry run touches nothing in Azure, not even reads
    $out = & az @AzArgs
    if ($LASTEXITCODE -ne 0) { throw "az $($AzArgs[0..2] -join ' ') failed (exit $LASTEXITCODE)" }
    if (-not $Quiet) { return $out }
}

function Step([string]$Text) { Write-Host "`n== $Text" -ForegroundColor Cyan }

if (-not $DryRun -and -not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw 'Azure CLI (az) not found. Install it, then run az login.'
}

# -- 1. subscription and tenant ---------------------------------------------------------------------------
Step "Subscription '$Subscription'"
Invoke-Az @('account', 'set', '--subscription', $Subscription) -Quiet
$acct = Invoke-Az @('account', 'show', '--query', '{tenant:tenantId, name:name}', '-o', 'json') -ReadOnly
if ($acct) {
    $acctObj = $acct | ConvertFrom-Json
    if ($acctObj.tenant -ne $ExpectedTenant) {
        throw "Signed in to tenant $($acctObj.tenant), expected $ExpectedTenant (the Fabric tenant). Run az login --tenant $ExpectedTenant."
    }
}

# -- teardown -------------------------------------------------------------------------------------------
if ($Teardown) {
    Step "Teardown: delete resource group $ResourceGroup (web app, plan, identity, logs)"
    if (-not $Force -and -not $DryRun) {
        $answer = Read-Host "Type the resource group name to delete it"
        if ($answer -ne $ResourceGroup) { Write-Host 'Not deleted.'; exit 1 }
    }
    Invoke-Az @('group', 'delete', '--name', $ResourceGroup, '--yes', '--no-wait') -Quiet
    Write-Host "Deletion started. Check with: az group exists --name $ResourceGroup  (false = gone, billing stopped)"
    Write-Host 'Then set the Ask Base URL measure back to http://127.0.0.1:8765 or hide the Ask button.'
    exit 0
}

# -- secrets from the environment -----------------------------------------------------------------------
if (-not $env:ANTHROPIC_API_KEY -and -not $DryRun) {
    throw 'ANTHROPIC_API_KEY is not set in this shell. Set it for this session only, then rerun.'
}
if ($UseAccessCode) {
    if (-not $env:ASK_MCI_ACCESS_CODE -and -not $DryRun) { throw 'UseAccessCode: ASK_MCI_ACCESS_CODE is not set in this shell.' }
    if ($env:ASK_MCI_ACCESS_CODE -and $env:ASK_MCI_ACCESS_CODE -notmatch '^[A-Za-z0-9-]{8,64}$') {
        throw 'ASK_MCI_ACCESS_CODE must be 8 to 64 letters, digits or hyphens (it sits in a URL path).'
    }
}
if ($Executor -eq 'powerbi' -and -not $DatasetId) { throw 'Executor powerbi needs -DatasetId (and -WorkspaceId).' }

# -- 2. resource provider, group, plan, app -------------------------------------------------------------
Step 'Resource provider Microsoft.Web'
$state = Invoke-Az @('provider', 'show', '--namespace', 'Microsoft.Web', '--query', 'registrationState', '-o', 'tsv') -ReadOnly
if ($DryRun -or $state -ne 'Registered') {
    Invoke-Az @('provider', 'register', '--namespace', 'Microsoft.Web', '--wait') -Quiet
}

Step "Resource group $ResourceGroup ($Location)"
Invoke-Az @('group', 'create', '--name', $ResourceGroup, '--location', $Location, '--tags', 'project=mci-ask', 'purpose=demo', '-o', 'none') -Quiet

Step "App Service plan $Plan (Linux $Sku)"
Invoke-Az @('appservice', 'plan', 'create', '--name', $Plan, '--resource-group', $ResourceGroup, '--location', $Location,
    '--is-linux', '--sku', $Sku, '-o', 'none') -Quiet

Step "Web app $Name (Python $PythonVersion)"
$existing = @(Invoke-Az @('webapp', 'list', '--resource-group', $ResourceGroup, '--query', '[].name', '-o', 'tsv') -ReadOnly)
if ($DryRun -or $existing -notcontains $Name) {
    Invoke-Az @('webapp', 'create', '--name', $Name, '--resource-group', $ResourceGroup, '--plan', $Plan,
        '--runtime', "PYTHON:$PythonVersion", '-o', 'none') -Quiet
}
$principal = Invoke-Az @('webapp', 'identity', 'assign', '--name', $Name, '--resource-group', $ResourceGroup,
    '--query', 'principalId', '-o', 'tsv')
if ($principal) { Write-Host "  Managed identity object id: $principal (add this app to the Fabric workspace, see RUNBOOK)" }

# -- 3. app settings ------------------------------------------------------------------------------------
Step 'App settings (no secrets in this call)'
$settings = @(
    'ASK_MCI_HOSTED=true', 'WEBSITES_PORT=8000', 'SCM_DO_BUILD_DURING_DEPLOYMENT=true', 'PYTHONUNBUFFERED=1',
    "ASK_MCI_EXECUTOR=$Executor", 'ASK_MCI_FALLBACK=fixture', 'ASK_MCI_PBI_AUTH=identity',
    "ASK_MCI_RATE_PER_IP_HOUR=$RatePerIpHour", "ASK_MCI_DAILY_QUESTIONS=$DailyQuestions",
    "ASK_MCI_DAILY_SPEND_USD=$([string]::Format([cultureinfo]::InvariantCulture, '{0:0.00}', $DailySpendUsd))",
    'ASK_MCI_LOG_DIR=/home/LogFiles/ask_mci'
)
if ($DatasetId) { $settings += "ASK_MCI_DATASET_ID=$DatasetId" }
if ($WorkspaceId) { $settings += "ASK_MCI_WORKSPACE_ID=$WorkspaceId" }
Invoke-Az (@('webapp', 'config', 'appsettings', 'set', '--name', $Name, '--resource-group', $ResourceGroup, '--settings') + $settings + @('-o', 'none')) -Quiet

Step 'Secret app settings from the environment (values masked, output suppressed)'
$secretSettings = @("ANTHROPIC_API_KEY=$($env:ANTHROPIC_API_KEY)")
if ($UseAccessCode) { $secretSettings += "ASK_MCI_ACCESS_CODE=$($env:ASK_MCI_ACCESS_CODE)" }
Invoke-Az (@('webapp', 'config', 'appsettings', 'set', '--name', $Name, '--resource-group', $ResourceGroup, '--settings') + $secretSettings + @('-o', 'none')) -Quiet
if (-not $UseAccessCode) {
    # a code set by an earlier run would otherwise stay active
    Invoke-Az @('webapp', 'config', 'appsettings', 'delete', '--name', $Name, '--resource-group', $ResourceGroup,
        '--setting-names', 'ASK_MCI_ACCESS_CODE', '-o', 'none') -Quiet
}

# -- 4. HTTPS only and site config ----------------------------------------------------------------------
Step 'HTTPS only, TLS 1.2, FTPS off, start-up command, health check'
Invoke-Az @('webapp', 'update', '--name', $Name, '--resource-group', $ResourceGroup, '--https-only', 'true', '-o', 'none') -Quiet
$siteConfig = @('webapp', 'config', 'set', '--name', $Name, '--resource-group', $ResourceGroup,
    '--startup-file', 'python ai/ask_mci/app.py', '--min-tls-version', '1.2', '--ftps-state', 'Disabled',
    '--http20-enabled', 'true', '-o', 'none')
if ($Sku -ne 'F1') { $siteConfig += @('--always-on', 'true', '--generic-configurations', 'healthCheckPath=/health') }
Invoke-Az $siteConfig -Quiet
# container output (start-up, spend lines, errors) to the file system, for az webapp log tail
Invoke-Az @('webapp', 'log', 'config', '--name', $Name, '--resource-group', $ResourceGroup,
    '--docker-container-logging', 'filesystem', '-o', 'none') -Quiet

# -- 5. package and deploy ------------------------------------------------------------------------------
Step 'Package (ai/ask_mci without tests, logs, venv or local config; the saved report data)'
$stage = Join-Path ([IO.Path]::GetTempPath()) "mci-ask-deploy-$Suffix"
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
$pkgDir = New-Item -ItemType Directory -Force (Join-Path $stage 'ai\ask_mci')
Get-ChildItem -Path $Package -File -Filter '*.py' | Copy-Item -Destination $pkgDir
$dataDir = New-Item -ItemType Directory -Force (Join-Path $stage 'docs\stage2\recon')
Copy-Item $SavedData -Destination $dataDir
# requirements.txt at the root tells the App Service build (Oryx) to install them; pytest stays local
Get-Content (Join-Path $Package 'requirements.txt') | Where-Object { $_ -notmatch '^\s*pytest' } |
    Set-Content -Encoding utf8 (Join-Path $stage 'requirements.txt')
$zip = "$stage.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip)  # forward-slash entries, safe on Linux
$entries = [IO.Compression.ZipFile]::OpenRead($zip)
try {
    $names = $entries.Entries | ForEach-Object FullName
    $bad = $names | Where-Object { $_ -match 'local\.json|\.venv|logs/|tests/|\.env' }
    if ($bad) { throw "Package holds files that must stay local: $($bad -join ', ')" }
    Write-Host "  $($names.Count) files, $([math]::Round((Get-Item $zip).Length / 1KB)) KB: $zip"
} finally { $entries.Dispose() }

Step "Deploy to $Name (the build installs requirements; first deploy takes 5 to 10 minutes)"
Invoke-Az @('webapp', 'deploy', '--name', $Name, '--resource-group', $ResourceGroup, '--src-path', $zip,
    '--type', 'zip', '-o', 'none') -Quiet

# -- 6. smoke test --------------------------------------------------------------------------------------
Step "Smoke test: https://$HostName/health"
if ($DryRun) {
    Write-Host "  curl.exe -fsS https://$HostName/health"
} else {
    $ok = $false
    foreach ($i in 1..20) {
        $body = & curl.exe -fsS --max-time 30 "https://$HostName/health" 2>$null
        if ($LASTEXITCODE -eq 0 -and $body -match '"status": "ok"') { $ok = $true; break }
        Start-Sleep -Seconds 15
    }
    if (-not $ok) { throw "No healthy answer from https://$HostName/health after 5 minutes. See RUNBOOK: if it is down." }
    Write-Host "  $body"
}

Write-Host "`nDone. App: https://$HostName/?page=overview" -ForegroundColor Green
if ($UseAccessCode) {
    Write-Host "Ask Base URL measure: https://$HostName/k/<your access code>   (the code from ASK_MCI_ACCESS_CODE)"
} else {
    Write-Host "Ask Base URL measure: https://$HostName"
}
Write-Host "Teardown when the demo ends: ./ai/ask_mci/deploy/deploy_azure.ps1 -Suffix $Suffix -Teardown"
