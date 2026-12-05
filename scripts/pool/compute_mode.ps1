# Compute mode for a Windows machine of the FLATS pool (FOLLOWUPS 65, Steph
# 2026-11-29): one switch. ON closes the programs listed in
# %USERPROFILE%\.flats-pool-close.txt (one process name a line, e.g. "Spotify")
# and lends the machine's spike CPU count; OFF lends the low count again and
# hands the machine back. A chunk running on this machine when the switch
# moves goes back to the queue and runs elsewhere: time lost, never an answer.
#
#   compute_mode.ps1 on     # leaving the house / overnight
#   compute_mode.ps1 off    # back at the desk
#   compute_mode.ps1        # show the current setting
#
# Make two desktop shortcuts to it ("Compute mode ON" / "OFF"):
#   powershell.exe -ExecutionPolicy Bypass -File <path>\compute_mode.ps1 on
param([ValidateSet("on", "off", "")] [string] $Mode = "", [string] $Distro = "pool-main")

if ($Mode -eq "on") {
    $list = "$env:USERPROFILE\.flats-pool-close.txt"
    if (Test-Path $list) {
        foreach ($name in Get-Content $list | Where-Object { $_.Trim() }) {
            Get-Process -Name $name.Trim() -ErrorAction SilentlyContinue | Stop-Process -ErrorAction SilentlyContinue
        }
    }
    wsl -d $Distro -u root -- bash /root/node.sh mode spike
} elseif ($Mode -eq "off") {
    wsl -d $Distro -u root -- bash /root/node.sh mode low
} else {
    wsl -d $Distro -u root -- bash /root/node.sh status
}
