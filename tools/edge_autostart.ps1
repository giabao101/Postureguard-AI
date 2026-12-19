# Cho PC Mini tự chạy edge_client.py NỀN (không cửa sổ) mỗi khi đăng nhập Windows.
# Tắt web / app / cửa sổ trên PC Mini thì điện thoại VẪN thấy camera + số liệu (edge_client giữ webcam).
#
#   Cài + chạy ngay :  powershell -ExecutionPolicy Bypass -File tools\edge_autostart.ps1
#   Xem tình trạng  :  powershell -ExecutionPolicy Bypass -File tools\edge_autostart.ps1 -Status
#   Gỡ tự chạy      :  powershell -ExecutionPolicy Bypass -File tools\edge_autostart.ps1 -Remove
#
# Không cần quyền Admin (tác vụ chạy dưới tài khoản đang dùng, để mở được webcam). Log: edge.log
param(
    [switch]$Remove,
    [switch]$Status,
    [string]$Python = ""
)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$TaskName = "PostureGuard Edge (PC Mini)"
$Root = Split-Path -Parent $PSScriptRoot
$Log = Join-Path $Root "edge.log"

if ($Status) {
    $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $t) { Write-Host "Chưa cài tự chạy."; exit 0 }
    $i = $t | Get-ScheduledTaskInfo
    Write-Host ("Tác vụ: {0}  |  lần chạy cuối: {1}  |  mã kết quả: {2}" -f $t.State, $i.LastRunTime, $i.LastTaskResult)
    if (Test-Path $Log) { Write-Host "--- 15 dòng cuối edge.log ---"; Get-Content $Log -Tail 15 -Encoding UTF8 }
    exit 0
}

if ($Remove) {
    $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($t) {
        Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Đã gỡ tự chạy. (edge_client đang chạy nền đã dừng.)"
    } else { Write-Host "Chưa cài tự chạy, không có gì để gỡ." }
    exit 0
}

if (-not (Test-Path (Join-Path $Root ".env"))) {
    Write-Host "Thiếu file .env (CLOUD_URL, DEVICE_TOKEN, DEVICE_ID, DEVICE_PIN). Tạo .env trước rồi chạy lại." -ForegroundColor Yellow
    exit 1
}

# pythonw.exe = Python không mở cửa sổ. Lấy cùng thư mục với python đang dùng (đã cài ultralytics).
if (-not $Python) {
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { Write-Host "Không tìm thấy python. Cài Python hoặc truyền -Python <đường dẫn pythonw.exe>." -ForegroundColor Yellow; exit 1 }
    $Python = Join-Path (Split-Path -Parent $py.Source) "pythonw.exe"
}
if (-not (Test-Path $Python)) { Write-Host "Không thấy $Python" -ForegroundColor Yellow; exit 1 }

$check = & (Join-Path (Split-Path -Parent $Python) "python.exe") -c "import ultralytics, cv2, requests" 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "Python này chưa có thư viện PC Mini. Chạy: python -m pip install -r requirements_edge.txt" -ForegroundColor Yellow
    exit 1
}

$action = New-ScheduledTaskAction -Execute $Python -Argument "edge_client.py" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "PostureGuard: webcam + YOLO PC Mini đẩy lên web, chạy nền" -Force | Out-Null

# Đang mở run_edge.bat? Đóng cửa sổ đó trước — chỉ một bản được chạy (bản sau tự thoát).
Start-ScheduledTask -TaskName $TaskName
Start-Sleep -Seconds 8
Write-Host "Đã cài: edge_client chạy nền ngay bây giờ và mỗi lần đăng nhập Windows." -ForegroundColor Green
Write-Host "Xem log: edge.log  |  Kiểm tra: tools\edge_autostart.ps1 -Status  |  Gỡ: tools\edge_autostart.ps1 -Remove"
if (Test-Path $Log) { Get-Content $Log -Tail 12 -Encoding UTF8 }
