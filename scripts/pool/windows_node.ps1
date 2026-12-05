# A Windows machine joins the FLATS compute pool through WSL2 (FOLLOWUPS 65,
# docs/ops/compute-pool.md). Run in an elevated PowerShell (Terminal (Admin)).
# This is what was done by hand on pool-laptop on 2026-12-02, as one script.
#
#   .\windows_node.ps1 -Name pool-laptop -MemoryGB 14 -Processors 16
#   .\windows_node.ps1 -Name pool-main   -MemoryGB 24 -Processors 14 -KeepAwake:$false
#
# -KeepAwake (default on) stops Windows sleeping on AC power and ignores the lid:
# right for a spare laptop, wrong for Steph's own PC, whose time is lent in
# compute mode (compute_mode.ps1) instead.
param(
    [Parameter(Mandatory)] [string] $Name,
    [int] $MemoryGB = 14,
    [int] $Processors = 16,
    [string] $Driver = "192.168.1.50",
    [switch] $KeepAwake = $true
)
$ErrorActionPreference = "Stop"

if ($KeepAwake) {
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
    powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
    powercfg /setactive SCHEME_CURRENT
}

# Mirrored networking: the distro answers on this machine's own LAN address.
"[wsl2]`nnetworkingMode=mirrored`nvmIdleTimeout=-1`nmemory=${MemoryGB}GB`nprocessors=$Processors" |
    Set-Content -Encoding ascii "$env:USERPROFILE\.wslconfig"

# Only the home network may reach the distro.
if (-not (Get-NetFirewallHyperVRule -Name FlatsPool -ErrorAction SilentlyContinue)) {
    New-NetFirewallHyperVRule -Name FlatsPool -DisplayName "FLATS pool (home network only)" -Direction Inbound `
        -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -RemoteAddresses 192.168.1.0/24 -Action Allow | Out-Null
}

# Debian 12, as on 137 (the driver hands out debian:bookworm as bookworm.tar while a machine is set up).
if (-not ((wsl -l -q) -replace "`0", "" | Where-Object { $_ -eq $Name })) {
    New-Item -ItemType Directory -Force "C:\wsl\$Name" | Out-Null
    Invoke-WebRequest "http://${Driver}:8765/bookworm.tar" -OutFile "C:\wsl\bookworm.tar"
    wsl --shutdown
    wsl --import $Name "C:\wsl\$Name" "C:\wsl\bookworm.tar"
    Remove-Item "C:\wsl\bookworm.tar"
}
$inside = "printf '[boot]\nsystemd=true\n[network]\nhostname=$Name\n[user]\ndefault=root\n' > /etc/wsl.conf; " +
    "apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq systemd systemd-sysv openssh-server wget >/dev/null && " +
    "mkdir -p /root/.ssh && wget -qO- http://${Driver}:8765/k >> /root/.ssh/authorized_keys && " +
    "sort -u -o /root/.ssh/authorized_keys /root/.ssh/authorized_keys && chmod 700 /root/.ssh && chmod 600 /root/.ssh/authorized_keys && echo LINUX-OK"
wsl -d $Name -u root -- sh -c $inside
wsl --terminate $Name

# Keep the distro running from boot, whether anyone is logged in or not.
$a = New-ScheduledTaskAction -Execute "wsl.exe" -Argument "-d $Name --exec sleep infinity"
$t = New-ScheduledTaskTrigger -AtStartup
$p = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType S4U -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask FlatsPool -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
Start-ScheduledTask FlatsPool
Start-Sleep 20
(Get-NetIPAddress -AddressFamily IPv4 | Where-Object IPAddress -like '192.168.1.*').IPAddress
