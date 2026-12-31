param(
    [string[]]$GroupNames = @("台灣の日韓清艙機票", "馬上飛 高雄+台中出發清艙機票"),
    [ValidateSet("latest", "backfill")]
    [string]$Mode = "latest",
    [int]$MaxRounds = 18,
    [int]$TargetDays = 35,
    [string]$OutFile = ""
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class LineWinHelper {
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out POINT lpPoint);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, int dwData, UIntPtr dwExtraInfo);
    [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X; public int Y; }
    public const uint MOUSEEVENTF_WHEEL = 0x0800;
}
"@

function Get-DateHeaders($items) {
    $dates = @()
    for ($i = 0; $i -lt $items.Count; $i++) {
        $txt = $items[$i].Current.Name
        if ($txt -match '^(\d{4})年(\d{1,2})月(\d{1,2})日$') {
            try {
                $dt = Get-Date -Year ([int]$Matches[1]) -Month ([int]$Matches[2]) -Day ([int]$Matches[3])
                $dates += $dt
            } catch {}
        }
    }
    return $dates
}

$root = [System.Windows.Automation.AutomationElement]::RootElement
$cutoffDate = (Get-Date).Date.AddDays(-$TargetDays)

$origPt = New-Object LineWinHelper+POINT
if ($Mode -eq "backfill") {
    [LineWinHelper]::GetCursorPos([ref]$origPt) | Out-Null
}

$results = @()

foreach ($gname in $GroupNames) {
    $entry = [ordered]@{
        group = $gname
        found = $false
        item_count = 0
        earliest_date = $null
        latest_date = $null
        rounds_scrolled = 0
        error = $null
        messages = @()
    }

    try {
        $cond = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::NameProperty,
            $gname
        )
        $win = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $cond)

        if (-not $win) {
            # Fallback: scan all ChatWindow top-level windows for partial/exact match
            $clsCond = New-Object System.Windows.Automation.PropertyCondition(
                [System.Windows.Automation.AutomationElement]::ClassNameProperty,
                "ChatWindow"
            )
            $chatWins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, $clsCond)
            foreach ($cw in $chatWins) {
                if ($cw.Current.Name -eq $gname -or $cw.Current.Name.Contains($gname)) {
                    $win = $cw
                    break
                }
            }
        }

        if (-not $win) {
            $entry.error = "找不到獨立聊天視窗：$gname（請確認已在 LINE 桌面版雙擊開啟該社群獨立視窗）"
            $results += [PSCustomObject]$entry
            continue
        }

        $lvCond = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::ClassNameProperty,
            "LcListView"
        )
        $lv = $win.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $lvCond)
        if (-not $lv) {
            $entry.error = "視窗已找到但無法讀取訊息清單 (LcListView)"
            $results += [PSCustomObject]$entry
            continue
        }

        $entry.found = $true

        if ($Mode -eq "backfill") {
            $hwnd = [IntPtr]$win.Current.NativeWindowHandle
            [LineWinHelper]::ShowWindow($hwnd, 9) | Out-Null
            [LineWinHelper]::SetForegroundWindow($hwnd) | Out-Null
            Start-Sleep -Milliseconds 300

            $r = $lv.Current.BoundingRectangle
            $cx = [int]($r.Left + $r.Width / 2)
            $cy = [int]($r.Top + $r.Height / 2)
            [LineWinHelper]::SetCursorPos($cx, $cy) | Out-Null

            $initItems = $lv.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
            $prevCount = $initItems.Count
            $prevTop = if ($prevCount -gt 0) { [int]$initItems[0].Current.BoundingRectangle.Top } else { 0 }
            $stagnant = 0

            for ($round = 1; $round -le $MaxRounds; $round++) {
                for ($k = 0; $k -lt 30; $k++) {
                    [LineWinHelper]::mouse_event([LineWinHelper]::MOUSEEVENTF_WHEEL, 0, 0, 1400, [UIntPtr]::Zero)
                    Start-Sleep -Milliseconds 28
                }
                Start-Sleep -Milliseconds 950

                $curItems = $lv.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
                $curCount = $curItems.Count
                $curTop = if ($curCount -gt 0) { [int]$curItems[0].Current.BoundingRectangle.Top } else { 0 }
                $entry.rounds_scrolled = $round

                $dHeaders = Get-DateHeaders $curItems
                if ($dHeaders.Count -gt 0) {
                    $earliest = ($dHeaders | Sort-Object)[0]
                    if ($earliest -le $cutoffDate) {
                        break
                    }
                }

                $moved = [Math]::Abs($curTop - $prevTop) -gt 40
                if ($curCount -le $prevCount -and -not $moved) {
                    $stagnant++
                    if ($stagnant -ge 3) {
                        break
                    }
                } else {
                    $stagnant = 0
                    $prevCount = $curCount
                    $prevTop = $curTop
                }
            }
        }

        $items = $lv.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
        $msgs = New-Object System.Collections.Generic.List[string]
        $datesFound = @()

        for ($i = 0; $i -lt $items.Count; $i++) {
            $txt = $items[$i].Current.Name
            if ($null -ne $txt -and $txt.Length -gt 0) {
                $msgs.Add($txt)
                if ($txt -match '^(\d{4})年(\d{1,2})月(\d{1,2})日$') {
                    try {
                        $datesFound += (Get-Date -Year ([int]$Matches[1]) -Month ([int]$Matches[2]) -Day ([int]$Matches[3]))
                    } catch {}
                }
            }
        }

        $entry.item_count = $msgs.Count
        $entry.messages = $msgs.ToArray()
        if ($datesFound.Count -gt 0) {
            $sortedDates = $datesFound | Sort-Object
            $entry.earliest_date = $sortedDates[0].ToString("yyyy-MM-dd")
            $entry.latest_date = $sortedDates[$sortedDates.Count - 1].ToString("yyyy-MM-dd")
        }

        if ($Mode -eq "backfill") {
            # Smoothly return to bottom of chat so daily latest view stays ready
            $downTicks = [Math]::Max(60, $entry.rounds_scrolled * 28)
            for ($k = 0; $k -lt $downTicks; $k++) {
                [LineWinHelper]::mouse_event([LineWinHelper]::MOUSEEVENTF_WHEEL, 0, 0, -1500, [UIntPtr]::Zero)
                Start-Sleep -Milliseconds 12
            }
        }
    } catch {
        $entry.error = $_.Exception.Message
    }

    $results += [PSCustomObject]$entry
}

if ($Mode -eq "backfill") {
    [LineWinHelper]::SetCursorPos($origPt.X, $origPt.Y) | Out-Null
}

$payload = [ordered]@{
    captured_at = (Get-Date).ToString("yyyy-MM-ddTHH:mm:ss")
    mode = $Mode
    target_days = $TargetDays
    groups = $results
}

$json = $payload | ConvertTo-Json -Depth 6
if ($OutFile -and $OutFile.Length -gt 0) {
    $dir = Split-Path -Parent $OutFile
    if ($dir -and -not (Test-Path $dir)) {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
    }
    [System.IO.File]::WriteAllText($OutFile, $json, [System.Text.UTF8Encoding]::new($false))
} else {
    Write-Output $json
}
