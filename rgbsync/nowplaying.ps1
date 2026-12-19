# Prints the current Windows media session (Spotify, browser, ...) as one JSON line every 2 seconds.
# Uses Windows' own media controls API (the same info as the volume flyout); read-only.
# -ParentPid: quit as soon as RGB Sync itself is gone.
param([int]$ParentPid = 0)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)  # keep ü, ş, ğ ... intact
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$type) {
    $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result
}
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]
$propType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]
$mgr = Await ($mgrType::RequestAsync()) $mgrType
while ($true) {
    if ($ParentPid -and -not (Get-Process -Id $ParentPid -ErrorAction SilentlyContinue)) { exit }
    try {
        $s = $mgr.GetCurrentSession()
        if ($s) {
            $p = Await ($s.TryGetMediaPropertiesAsync()) $propType
            $tl = $s.GetTimelineProperties()
            [pscustomobject]@{
                app = $s.SourceAppUserModelId; title = $p.Title; artist = $p.Artist
                status = "$($s.GetPlaybackInfo().PlaybackStatus)"
                pos = [math]::Round($tl.Position.TotalSeconds, 1); dur = [math]::Round($tl.EndTime.TotalSeconds, 1)
            } | ConvertTo-Json -Compress
        } else { '{}' }
    } catch { '{}' }
    [Console]::Out.Flush()
    Start-Sleep -Seconds 2
}
