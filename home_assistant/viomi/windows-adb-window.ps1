# Windows PowerShell 5.1+; Viomi V8 legacy ADB connection probe.
# READ ONLY on robot. Uses already running local adb.exe server, not USB drivers.
param(
    [ValidateSet('Inspect','Id')][string]$Mode='Inspect',
    [ValidateRange(10,180)][int]$Seconds=75,
    [ValidateRange(1,65535)][int]$Port=5037,
    [string]$Serial='20080411'
)
$ErrorActionPreference='Stop'
$ascii=[Text.Encoding]::ASCII
$utf8=[Text.Encoding]::UTF8

function Read-Exact($stream,[int]$count) {
    if($count -lt 0 -or $count -gt 1048576){throw 'Invalid packet size'}
    [byte[]]$b=New-Object byte[] $count
    $p=0
    while($p -lt $count){
        $n=$stream.Read($b,$p,$count-$p)
        if($n -eq 0){throw 'ADB channel closed'}
        $p+=$n
    }
    return ,$b
}
function Read-Text($stream,[int]$count){
    return $ascii.GetString((Read-Exact $stream $count))
}
function Read-HexPacket($stream) {
    $len=[Convert]::ToInt32((Read-Text $stream 4),16)
    return $utf8.GetString((Read-Exact $stream $len))
}
function Send-Request($stream,[string]$request) {
    [byte[]]$p=$ascii.GetBytes($request)
    [byte[]]$head=$ascii.GetBytes($p.Length.ToString('X4'))
    $stream.Write($head,0,$head.Length)
    $stream.Write($p,0,$p.Length)
    $state=Read-Text $stream 4
    if($state -eq 'FAIL'){throw ('ADB: '+(Read-HexPacket $stream))}
    if($state -ne 'OKAY'){throw ('Unexpected ADB status: '+$state)}
}
function New-Client {
    $c=New-Object Net.Sockets.TcpClient
    try {
        $c.NoDelay=$true
        $c.ReceiveTimeout=1200
        $c.SendTimeout=1200
        $c.Connect('127.0.0.1',$Port)
        return $c
    } catch { $c.Dispose(); throw }
}
function Open-Service([string]$service) {
    $c=New-Client
    try {
        $s=$c.GetStream()
        Send-Request $s ('host:transport:'+$Serial)
        Send-Request $s $service
        return $c
    } catch {$c.Dispose();throw}
}
function Read-RemoteFile([string]$path){
    $c=Open-Service 'sync:'
    $mem=New-Object IO.MemoryStream
    try {
        $s=$c.GetStream()
        [byte[]]$p=$ascii.GetBytes($path)
        [byte[]]$cmd=$ascii.GetBytes('RECV')
        [byte[]]$len=[BitConverter]::GetBytes([uint32]$p.Length)
        [byte[]]$packet=$cmd+$len+$p
        $s.Write($packet,0,$packet.Length)
        while($true){
            $tag=Read-Text $s 4
            $n=[BitConverter]::ToUInt32((Read-Exact $s 4),0)
            if($tag -eq 'DONE'){break}
            if($n -gt 65536){throw 'Oversized SYNC reply'}
            if($tag -eq 'FAIL'){throw ('SYNC: '+$utf8.GetString((Read-Exact $s ([int]$n))))}
            if($tag -ne 'DATA' -or ($mem.Length+$n) -gt 65536){throw 'Invalid SYNC reply'}
            [byte[]]$chunk=Read-Exact $s ([int]$n)
            $mem.Write($chunk,0,$chunk.Length)
        }
        if($mem.Length -eq 0){throw 'Empty remote file'}
        return ,($mem.ToArray())
    } finally {$mem.Dispose();$c.Dispose()}
}
function Read-LegacyId {
    $c=Open-Service 'shell:id'
    $mem=New-Object IO.MemoryStream
    try {
        $s=$c.GetStream()
        [byte[]]$buf=New-Object byte[] 1024
        try {
            while($mem.Length -lt 8192){
                $n=$s.Read($buf,0,$buf.Length)
                if($n -eq 0){break}
                $mem.Write($buf,0,$n)
                if($utf8.GetString($mem.ToArray()) -match 'uid=\d+'){break}
            }
        } catch [IO.IOException] {
            # Legacy shell may disconnect or time out without returning an exit code.
        }
        return $utf8.GetString($mem.ToArray())
    } finally {$mem.Dispose();$c.Dispose()}
}

$deadline=[DateTime]::UtcNow.AddSeconds($Seconds)
$attempts=0
$success=$false
$tracker=New-Client
try {
    $ts=$tracker.GetStream()
    Send-Request $ts 'host:track-devices'
    Write-Host "Listening on local ADB port $Port for $Seconds seconds. Mode: $Mode. No robot writes."
    Write-Host 'Connect USB now. If the battery is disconnected, use USB power only. Do not press button combinations.'
    while([DateTime]::UtcNow -lt $deadline) {
        if(-not $tracker.Client.Poll(200000,[Net.Sockets.SelectMode]::SelectRead)){continue}
        $listing=Read-HexPacket $ts
        Write-Host ('['+(Get-Date -Format 'HH:mm:ss.fff')+'] '+($listing.Trim() -replace '\r?\n','; '))
        if($listing -notmatch ('(?m)^'+[regex]::Escape($Serial)+'\s+device(?:\s|$)')){continue}
        $attempts++
        try {
            if($Mode -eq 'Inspect'){
                [byte[]]$raw=Read-RemoteFile '/bin/adb_shell'
                $out=Join-Path $HOME ('Downloads\viomi-adb_shell-'+(Get-Date -Format 'yyyyMMdd-HHmmssfff')+'.bin')
                [IO.File]::WriteAllBytes($out,$raw)
                Write-Host "SYNC OK: $($raw.Length) bytes -> $out"
                Write-Host ($utf8.GetString($raw))
                $success=$true
                # Try direct legacy shell only after the file has been saved.
                try {
                    $answer=Read-LegacyId
                    if($answer){Write-Host "SHELL: $answer"}else{Write-Host 'SHELL: no output'}
                } catch {Write-Host ('SHELL: '+$_.Exception.Message)}
                break
            } else {
                $answer=Read-LegacyId
                if($answer){Write-Host "SHELL: $answer"}else{Write-Host 'SHELL: no output'}
                if($answer -match 'uid=\d+'){$success=$true;break}
            }
        } catch {
            Write-Host ('Window missed: '+$_.Exception.Message)
        }
    }
} finally {$tracker.Dispose()}
Write-Host "Finished. ADB device events: $attempts; confirmed read: $success"
if(-not $success){exit 2}
