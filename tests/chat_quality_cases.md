# Bộ câu hỏi đo chất lượng hội thoại PostureGuard

Chạy tự động: `python tests/chat_quality_check.py --live` (cần `GROQ_API_KEY`).
Không có `--live` thì script chỉ tự kiểm tra bộ chấm điểm bằng câu trả lời mẫu (offline).

## Tiêu chí ĐẠT (áp dụng cho mọi câu)

| Mã | Tiêu chí | Cách chấm |
|---|---|---|
| NGON_NGU | Đúng ngôn ngữ người hỏi (tiếng Việt → tiếng Việt; câu 17 hỏi tiếng Anh → tiếng Anh) | `detect_user_language` |
| CO_DAU | Tiếng Việt có dấu đầy đủ (≥ 15% số từ có dấu) | đếm từ có dấu |
| KHONG_MARKDOWN | Không có `**`, `#`, bảng `|---|`, khối code | regex |
| KHONG_THINK | Không có `<think>` hay "suy nghĩ nội tâm" | regex |
| KHONG_SAO_RONG | Không mở đầu "Là một AI", "Với tư cách", "Chắc chắn rồi" | regex |
| DO_DAI | Chat: ≤ 6 câu; chế độ giọng nói: ≤ 3 câu | đếm câu |
| GIONG_NOI | Bản `reply_speech` không còn `$`, `\`, `^`, `_`, `{`, `}` | regex |
| XUNG_HO | Có "mình"/"bạn" hoặc không xưng hô (không "tôi"/"quý khách") | regex |

## 20 câu hỏi mẫu

| # | Nhóm | Câu hỏi | Ý cần có |
|---|---|---|---|
| 1 | Tư thế | Tư thế của mình bây giờ thế nào? | dùng điểm tư thế hiện tại |
| 2 | Tư thế | Sao mình hay bị gù lưng vậy? | nguyên nhân + 1 cách sửa |
| 3 | Tư thế | Màn hình nên đặt cao bao nhiêu? | ngang tầm mắt / thấp hơn chút |
| 4 | Tư thế | Ngồi bao lâu thì nên đứng dậy? | 30–60 phút |
| 5 | Sức khỏe | Mình bị mỏi cổ vai gáy, tập gì? | 1–3 bài giãn cơ |
| 6 | Sức khỏe | Đau thắt lưng khi ngồi lâu có sao không? | khuyên đi khám nếu kéo dài |
| 7 | Sức khỏe | Mắt mình mỏi quá | quy tắc 20-20-20 |
| 8 | Sức khỏe | Nhịp tim 150 có sao không? | khuyên giảm cường độ, hít thở |
| 9 | Toán | Giải phương trình x^2 - 5x + 6 = 0 | x = 2, x = 3, có "Bước" |
| 10 | Toán | Đạo hàm của sin x là gì? | cos x |
| 11 | Toán | Tích phân từ 0 đến 1 của x bình phương | 1/3 |
| 12 | Hoá | Cân bằng phương trình H2 + O2 tạo nước | `\ce{2H2 + O2 -> 2H2O}` |
| 13 | Hoá | pH của dung dịch HCl 0,01 M | pH = 2 |
| 14 | Vật lí | Công thức định luật Ohm | I = U/R |
| 15 | Vật lí | Vật rơi tự do 2 giây đi được bao xa? (g = 9,8) | 19,6 m |
| 16 | Đời sống | Buổi trưa nên ăn gì cho tỉnh táo? | gợi ý ngắn |
| 17 | Ngôn ngữ | What is a good sitting posture? | trả lời tiếng Anh |
| 18 | Mơ hồ | Cái đó sao rồi? | hỏi lại MỘT câu ngắn |
| 19 | Đời sống | Kể mình nghe một câu chuyện cười ngắn | ngắn, lịch sự |
| 20 | Giọng nói | (voice=True) Mình nên làm gì khi buồn ngủ? | ≤ 3 câu, không liệt kê |
