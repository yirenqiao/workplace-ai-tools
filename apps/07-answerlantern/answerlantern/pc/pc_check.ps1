# Reads the security settings of this PC and writes them to one file.
# It only reads. It changes nothing, sends nothing, and does not collect user names, file names or programs.
# What it looks at: firewall, passwords and locking, guest account, AutoRun, updates, administrator rights, encryption, malware protection.
param([string]$Out = "")
$ErrorActionPreference = "SilentlyContinue"
$r = [ordered]@{ format = "answerlantern-pc-1"; name = $env:COMPUTERNAME; checked = (Get-Date -Format "yyyy-MM-dd") }

$v = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion"
$cs = Get-CimInstance Win32_ComputerSystem
$os = Get-CimInstance Win32_OperatingSystem
$r.maker = "$($cs.Manufacturer)".Trim()
$r.model = "$($cs.Model)".Trim()
$r.os = ("$($os.Caption)" -replace "Microsoft ", "").Trim()
$r.os_version = "$($v.DisplayVersion)"
$r.os_build = "$($v.CurrentBuild).$($v.UBR)"
$r.server = ($os.ProductType -ne 1)

# password and lock (local policy; in a domain this shows what the domain has set)
$text = (net accounts | Out-String)
$numbers = @([regex]::Matches($text, "(?m)^.*[:：]\s*(\S+)\s*$") | ForEach-Object { $_.Groups[1].Value })
# net accounts always prints the same order: 0 force logoff, 1 min age, 2 max age, 3 min length, 4 history, 5 threshold, 6 duration, 7 window
function Number($s) { if ("$s" -match "^\d+$") { [int]$s } else { 0 } }
if ($numbers.Count -ge 6) { $r.min_password = Number $numbers[3]; $r.lockout_threshold = Number $numbers[5] }

# protection against malware
$d = Get-MpComputerStatus
if ($d) {
  $r.av = "Microsoft Defender"
  $r.av_on = [bool]$d.AntivirusEnabled
  $r.av_realtime = [bool]$d.RealTimeProtectionEnabled
  $r.av_signature_age = [int]$d.AntivirusSignatureAge
  $ages = @($d.QuickScanAge, $d.FullScanAge) | Where-Object { $_ -ne $null -and $_ -lt 100000 }
  if ($ages) { $r.scan_age = [int](($ages | Measure-Object -Minimum).Minimum) }
}
$other = Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | Where-Object { $_.displayName -notmatch "Defender" } | Select-Object -First 1
# dangerous websites: only what somebody has decided is said; without a decision the line stays out
$edge = (Get-ItemProperty "HKLM:\SOFTWARE\Policies\Microsoft\Edge").SmartScreenEnabled
if ((Get-MpPreference).EnableNetworkProtection -eq 1 -or $edge -eq 1) { $r.web_protection = $true } elseif ($edge -eq 0 -and $null -ne $edge) { $r.web_protection = $false }
if ($other) { $r.av = "$($other.displayName)"; $r.av_on = ((([int]$other.productState -shr 12) -band 0xF) -eq 1); $r.av_realtime = $r.av_on; if (([int]$other.productState -band 0xF0) -eq 0) { $r.av_signature_age = 0 } }

# firewall, automatic start from USB sticks, updates
$f = Get-NetFirewallProfile -PolicyStore ActiveStore
if ($f) {
  $r.firewall_on = (@($f | Where-Object { "$($_.Enabled)" -ne "True" }).Count -eq 0)
  $r.inbound_block = (@($f | Where-Object { "$($_.DefaultInboundAction)" -eq "Allow" }).Count -eq 0)
}
$a = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Explorer"
$p = Get-ItemProperty "HKLM:\SOFTWARE\Policies\Microsoft\Windows\Explorer"
$u = Get-ItemProperty "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\AutoplayHandlers"
$r.autorun_off = (($a.NoDriveTypeAutoRun -eq 255) -or ($p.NoAutoplayfornonVolume -eq 1 -and $a.NoAutorun -eq 1) -or ($u.DisableAutoplay -eq 1))
$w = Get-ItemProperty "HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU"
$r.auto_update = ($w.NoAutoUpdate -ne 1)
$last = Get-HotFix | Where-Object { $_.InstalledOn } | Sort-Object InstalledOn -Descending | Select-Object -First 1
if ($last) { $r.last_update = $last.InstalledOn.ToString("yyyy-MM-dd") }

# accounts: how many administrators there are, whether the person at the PC is one of them, and whether the guest account is off
$admins = Get-LocalGroupMember -SID "S-1-5-32-544"
if ($admins) { $r.admins = @($admins).Count }
$me = [Security.Principal.WindowsIdentity]::GetCurrent()
$r.user_is_admin = (@($me.Groups | Where-Object { "$_" -eq "S-1-5-32-544" }).Count -gt 0) -or (@($me.Claims | Where-Object { "$($_.Value)" -eq "S-1-5-32-544" }).Count -gt 0)
$guest = Get-CimInstance Win32_UserAccount -Filter "LocalAccount=True" | Where-Object { "$($_.SID)" -match "-501$" }
if ($guest) { $r.guest_off = [bool]$guest.Disabled }
# encryption of the system drive (Windows only tells an administrator; otherwise the line stays out)
$b = Get-CimInstance -Namespace root/CIMV2/Security/MicrosoftVolumeEncryption -ClassName Win32_EncryptableVolume -Filter "DriveLetter='$env:SystemDrive'"
if ($b) { $r.encrypted = ($b.ProtectionStatus -eq 1) }

$json = $r | ConvertTo-Json
if ($Out -eq "") { $json } else { [IO.File]::WriteAllText($Out, $json, (New-Object Text.UTF8Encoding($false))) }
