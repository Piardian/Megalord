param(
    [ValidateRange(1, 1440)]
    [int]$IntervalMinutes = 17,
    [switch]$Once,
    [switch]$Stop
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$LogPath = Join-Path $Root 'backtests\profitability-monitor.jsonl'
$PidPath = Join-Path $Root 'backtests\profitability-monitor.pid'
$ReadingReport = Join-Path $Root 'backtests\2026-12-04-reading-major-crypto-forward-current.json'
$StigmaReport = Join-Path $Root 'backtests\2026-12-04-stigma-h1-forex-forward-current.json'
$ReadingGenerator = Join-Path $Root 'megalord\research\report_reading_major_crypto_forward.py'
$StigmaGenerator = Join-Path $Root 'megalord\research\report_stigma_h1_fx_forward.py'

if ($Stop) {
    if (-not (Test-Path $PidPath)) { Write-Output 'İzleyici PID dosyası yok; çalıştırılacak süreç bulunamadı.'; exit 0 }
    $SavedPid = [int](Get-Content $PidPath -Raw).Trim()
    $Proc = Get-CimInstance Win32_Process -Filter "ProcessId = $SavedPid" -ErrorAction SilentlyContinue
    if ($Proc -and $Proc.CommandLine -and $Proc.CommandLine.Contains('watch_profitability_progress.ps1')) {
        Stop-Process -Id $SavedPid -Force
        Remove-Item -LiteralPath $PidPath -Force -ErrorAction SilentlyContinue
        Write-Output "İzleyici durduruldu (PID $SavedPid)."
    } else {
        Remove-Item -LiteralPath $PidPath -Force -ErrorAction SilentlyContinue
        Write-Output 'Kayıtlı izleyici süreci çalışmıyor.'
    }
    exit 0
}

function Read-JsonFile([string]$Path) {
    if (-not (Test-Path $Path)) { return $null }
    return Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
}

function Invoke-Report([string]$Python, [string]$Generator, [string]$OutputPath) {
    $OutputText = & $Python $Generator 2>&1 | Out-String
    $ExitCode = $LASTEXITCODE
    $Report = Read-JsonFile $OutputPath
    return [pscustomobject]@{
        exit_code = $ExitCode
        report = $Report
        error = if ($ExitCode -ne 0) { $OutputText.Trim() } else { $null }
    }
}

function Get-PortfolioSnapshot {
    $Registry = Read-JsonFile (Join-Path $Root 'audit\forward_portfolio\current.json')
    if (-not $Registry -or -not $Registry.home) { return $null }
    $HealthPath = Join-Path $Registry.home 'health.jsonl'
    $StatePath = Join-Path $Registry.home 'state.json'
    $Health = $null
    if (Test-Path $HealthPath) {
        $LastHealthLine = Get-Content -LiteralPath $HealthPath -Tail 1
        if ($LastHealthLine) { $Health = $LastHealthLine | ConvertFrom-Json }
    }
    $State = Read-JsonFile $StatePath
    $Summary = if ($State) { $State.summary } else { $null }
    return [pscustomobject]@{
        home = $Registry.home
        observed_at = if ($Health) { $Health.observed_at } else { $null }
        source_health = if ($Health) { $Health.source_health } else { $null }
        issues = if ($Health) { $Health.issues } else { @('NO_HEALTH_RECORD') }
        cumulative_data_quality_issues = if ($Health) { $Health.cumulative_data_quality_issues } else { $null }
        source_pipeline_ready = if ($State) { $State.source_pipeline_ready } else { $false }
        closed_model_trades = if ($Summary) { $Summary.closed_model_trades } else { $null }
        open_model_trades = if ($Summary) { $Summary.open_model_trades } else { $null }
        realized_weighted_quote_r = if ($Summary) { $Summary.realized_weighted_quote_r } else { $null }
        complete_venue_net_r = if ($Summary) { $Summary.complete_venue_net_r } else { $null }
        net_edge_proven = if ($Summary) { $Summary.net_edge_proven } else { $false }
        live_approved = if ($State) { $State.live_approved } else { $false }
    }
}

function Write-Snapshot {
    $PythonCommand = Get-Command python -ErrorAction Stop
    $ReadingRun = Invoke-Report $PythonCommand.Source $ReadingGenerator $ReadingReport
    $StigmaRun = Invoke-Report $PythonCommand.Source $StigmaGenerator $StigmaReport
    $Reading = $ReadingRun.report
    $Stigma = $StigmaRun.report

    $ReadingProcess = Get-CimInstance Win32_Process -Filter "ProcessId = 11096" -ErrorAction SilentlyContinue
    $SourceRegistry = Read-JsonFile (Join-Path $Root 'audit\forward_sources\current.json')
    $SourcePids = @{}
    if ($SourceRegistry -and $SourceRegistry.processes) {
        foreach ($Property in $SourceRegistry.processes.PSObject.Properties) {
            $Proc = Get-Process -Id ([int]$Property.Value) -ErrorAction SilentlyContinue
            $SourcePids[$Property.Name] = [bool]$Proc
        }
    }
    $Portfolio = Get-PortfolioSnapshot

    $Snapshot = [ordered]@{
        observed_utc = [DateTimeOffset]::UtcNow.ToString('o')
        interval_minutes = $IntervalMinutes
        reading = [ordered]@{
            report_exit_code = $ReadingRun.exit_code
            report_status = if ($Reading) { $Reading.status } else { 'REPORT_MISSING' }
            report_generated_utc = if ($Reading) { $Reading.generated_utc } else { $null }
            elapsed_days = if ($Reading) { $Reading.elapsed_calendar_days } else { $null }
            new_trades = if ($Reading) { $Reading.counts.new_trades } else { $null }
            closed_trades = if ($Reading) { $Reading.counts.new_closed_with_gross_result } else { $null }
            gross_r = if ($Reading) { $Reading.metrics.gross_r } else { $null }
            base_net_proxy_r = if ($Reading) { $Reading.metrics.base_net_proxy_r } else { $null }
            stress_net_proxy_r = if ($Reading) { $Reading.metrics.stress_net_proxy_r } else { $null }
            runtime_state = if ($Reading) { $Reading.runtime.state } else { $null }
            order_routing = if ($Reading) { $Reading.runtime.order_routing } else { $null }
            collector_connection = if ($Reading) { $Reading.runtime.collector.connection } else { 'UNKNOWN' }
            service_pid_11096_alive = [bool]$ReadingProcess
            report_error = $ReadingRun.error
        }
        stigma_h1_fx = [ordered]@{
            report_exit_code = $StigmaRun.exit_code
            report_status = if ($Stigma) { $Stigma.status } else { 'REPORT_MISSING' }
            report_generated_utc = if ($Stigma) { $Stigma.generated_utc } else { $null }
            elapsed_days = if ($Stigma) { $Stigma.elapsed_calendar_days } else { $null }
            eligible_closed_trades = if ($Stigma) { $Stigma.counts.eligible_new_closed_trades } else { $null }
            net_r_at_1_5x_cost = if ($Stigma) { $Stigma.metrics.net_r_at_1_5x_cost } else { $null }
            pf_at_1_5x_cost = if ($Stigma) { $Stigma.metrics.pf_at_1_5x_cost } else { $null }
            linked_broker_fills = if ($Stigma) { $Stigma.broker_cash.linked_fills } else { $null }
            report_error = $StigmaRun.error
        }
        four_engine_source_pids_alive = $SourcePids
        coupled_quote_portfolio = $Portfolio
    }
    $JsonLine = $Snapshot | ConvertTo-Json -Depth 12 -Compress
    Add-Content -LiteralPath $LogPath -Value $JsonLine -Encoding UTF8
    Write-Output $JsonLine
}

if (-not (Test-Path (Split-Path $LogPath))) { New-Item -ItemType Directory -Path (Split-Path $LogPath) -Force | Out-Null }
if ($Once) { Write-Snapshot; exit 0 }

$CurrentPid = $PID
Set-Content -LiteralPath $PidPath -Value $CurrentPid -Encoding ASCII
try {
    while ($true) {
        Write-Snapshot
        Start-Sleep -Seconds ($IntervalMinutes * 60)
    }
} finally {
    if ((Test-Path $PidPath) -and [int](Get-Content $PidPath -Raw).Trim() -eq $CurrentPid) {
        Remove-Item -LiteralPath $PidPath -Force -ErrorAction SilentlyContinue
    }
}
