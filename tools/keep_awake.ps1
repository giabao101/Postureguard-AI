# Giữ web PostureGuard trên Render luôn thức: cứ 5 phút gọi /api/health một lần (Render gói Free ngủ sau 15 phút không ai vào).
# Chạy:  powershell -ExecutionPolicy Bypass -File tools\keep_awake.ps1      (Ctrl+C để dừng)
# Chỉ chạy khi máy tính bật. Muốn chạy cả khi tắt máy: dùng UptimeRobot (miễn phí) trỏ vào cùng địa chỉ.
param(
    [string]$Url = "https://postureguard-rnfj.onrender.com/api/health",
    [int]$Minutes = 5
)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Write-Host "Đánh thức $Url mỗi $Minutes phút. Ctrl+C để dừng."
while ($true) {
    $t = Get-Date -Format "HH:mm:ss"
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try {
        $r = Invoke-RestMethod -Uri $Url -TimeoutSec 120 -UseBasicParsing
        Write-Host ("[{0}] OK {1:n1}s  csdl={2}  thiết bị online={3}" -f $t, $sw.Elapsed.TotalSeconds, $r.storage, $r.devices_online)
    } catch {
        Write-Host ("[{0}] LỖI sau {1:n1}s: {2}" -f $t, $sw.Elapsed.TotalSeconds, $_.Exception.Message) -ForegroundColor Yellow
    }
    Start-Sleep -Seconds ($Minutes * 60)
}
