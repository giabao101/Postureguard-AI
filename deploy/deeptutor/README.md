# Gia sư DeepTutor chạy 24/24 trên Oracle Cloud (miễn phí)

PostureGuard trên Render vẫn giữ nguyên. Thêm một máy chủ **Oracle Cloud Always Free** chạy
**DeepTutor bản đầy đủ** (giao diện, kho tài liệu, Guided Learning, Quiz, Mastery Path, bộ nhớ…).
Máy chủ chạy liên tục, không phụ thuộc máy tính của bạn.

```
 Điện thoại / laptop ──► Render (PostureGuard) ──┬─ giọng nói, câu hỏi tư thế ──► Groq (nhanh)
                                                 └─ câu hỏi học tập (chat) ─────► DeepTutor (Oracle)
 Nút "📚 Gia sư" trên dashboard ─────────────────────────────────────────────────► giao diện DeepTutor
```

DeepTutor tắt, lỗi hoặc chậm → web tự trả lời bằng Groq, không bao giờ bị treo.

## 1. Tạo máy chủ Oracle (làm một lần, ~20 phút)

1. Đăng ký <https://www.oracle.com/cloud/free/> (cần thẻ ngân hàng để xác minh; gói Always Free
   không tính tiền nếu bạn không nâng cấp). Chọn **Home Region** gần Việt Nam (ví dụ Singapore) —
   không đổi được về sau.
2. **Compute → Instances → Create instance**
   - Image: **Ubuntu 24.04** (Canonical)
   - Shape: **Ampere → VM.Standard.A1.Flex**, **2 OCPU, 12 GB RAM** (mức Always Free hiện tại)
   - Networking: giữ mặc định, bật *Assign a public IPv4 address*
   - SSH keys: **Generate a key pair** → tải *private key* về máy (giữ kỹ, mất là không vào được)
   - Báo "Out of capacity" → thử lại sau vài giờ hoặc chọn Availability Domain khác.
3. Mở cổng web: vào **Virtual Cloud Network** của máy → **Security Lists → Default** →
   **Add Ingress Rules**: Source `0.0.0.0/0`, TCP, Destination port `80`; thêm một dòng nữa cho `443`.
4. Ghi lại **Public IP** của máy.

## 2. Cài DeepTutor (một lệnh)

Trên Windows mở PowerShell (thay đường dẫn khoá và IP):

```powershell
ssh -i C:\duong-dan\ssh-key.key ubuntu@<PUBLIC_IP>
```

Trên máy chủ:

```bash
git clone https://github.com/ngyenvy621-art/postureguard.git
cd postureguard/deploy/deeptutor
bash setup.sh
```

(Kho GitHub để riêng tư → dùng `git clone` kèm token, hoặc chép thư mục `deploy/deeptutor` lên bằng `scp`.)

`setup.sh` sẽ: cài Docker, mở cổng 80/443 trong tường lửa của máy, tạo tên miền HTTPS miễn phí
`<ip>.sslip.io`, hỏi **tên + mật khẩu** đăng nhập giao diện, sinh **khoá bí mật** cho PostureGuard,
rồi chạy DeepTutor 1.7.4 + Caddy. Cuối cùng in ra 3 dòng cần điền vào Render.

## 3. Cấu hình DeepTutor

Mở `https://<ip>.sslip.io`, đăng nhập bằng tên/mật khẩu vừa đặt, rồi:

- **Settings → General**: giao diện *Tiếng Việt*, ngôn ngữ trả lời *Tiếng Việt*.
- **Settings → Models & services**: thêm nhà cung cấp LLM. Dùng Groq: kiểu *OpenAI-compatible*,
  Base URL `https://api.groq.com/openai/v1`, API key Groq của bạn, chọn model.
- **Kho tài liệu (Knowledge)** cần thêm một nhà cung cấp *embedding* — Groq không có embedding.
  Chọn một nhà cung cấp embedding mà DeepTutor hỗ trợ (xem danh sách trong Settings).

## 4. Nối với PostureGuard

Render → service PostureGuard → **Environment** → điền 3 dòng `setup.sh` in ra → **Save**:

| Biến | Giá trị |
|---|---|
| `DEEPTUTOR_URL` | `https://<ip>.sslip.io/pg` |
| `DEEPTUTOR_KEY` | khoá trong file `.pg_key` |
| `DEEPTUTOR_WEB_URL` | `https://<ip>.sslip.io` |

Tải lại dashboard: khung chat hiện **TRỢ LÝ AI (DeepTutor + Groq)** và nút **📚 Gia sư**.

**Kiểm tra nhanh trên máy chủ:**

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://<ip>.sslip.io/          # 401 = đang bắt đăng nhập (đúng)
curl -s -o /dev/null -w "%{http_code}\n" https://<ip>.sslip.io/pg/ws     # 403 = thiếu khoá bị chặn (đúng)
sudo docker compose logs --tail 50 deeptutor caddy                         # xem lỗi nếu có
```

## Vận hành

| Việc | Lệnh (trong `deploy/deeptutor`) |
|---|---|
| Xem trạng thái | `sudo docker compose ps` |
| Khởi động lại | `sudo docker compose restart` |
| Cập nhật DeepTutor | sửa tag `image:` trong `docker-compose.yml` → `sudo docker compose pull && sudo docker compose up -d` |
| Đổi mật khẩu | xoá file `.basic_auth` → `bash setup.sh` |
| Đổi khoá PostureGuard | xoá `.pg_key` → `bash setup.sh` → sửa `DEEPTUTOR_KEY` trên Render |

Dữ liệu DeepTutor nằm trong volume Docker `deeptutor-data`, còn nguyên khi cập nhật / khởi động lại.

## Lưu ý quan trọng

- **Bảo mật:** giao diện luôn bắt đăng nhập; kênh `/pg/ws` chỉ mở khi đúng khoá. Không chia sẻ
  mật khẩu, khoá `.pg_key`, khoá SSH; không commit các file đó (đã có `.gitignore`).
- **Oracle thu hồi máy "nhàn rỗi":** máy Always Free dùng rất ít CPU/mạng/RAM trong 7 ngày có thể bị
  Oracle thu hồi. Nâng tài khoản lên *Pay As You Go* thì không bị thu hồi và vẫn miễn phí trong hạn mức
  Always Free, nhưng vượt hạn mức sẽ bị tính tiền — đặt *Budget alert* nếu nâng cấp.
- **Giới hạn Always Free có thể đổi** (giữa 2026 Oracle đã giảm từ 4 OCPU/24 GB xuống 2 OCPU/12 GB) —
  xem trang Free Tier chính thức trước khi tạo máy.
- DeepTutor ra bản mới gần như hằng tuần, đôi khi đổi giao thức. Đã cố định `1.7.4`; khi nâng cấp,
  thử hỏi một câu học tập trên dashboard — nếu web chỉ trả lời bằng Groq thì giao thức đã đổi.
