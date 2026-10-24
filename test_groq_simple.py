"""Kiểm tra nhanh kết nối Groq. Key đọc từ biến môi trường / file .env, KHÔNG ghi vào code."""

import os
import sys

from dotenv import load_dotenv
from groq import Groq

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
api_key = os.getenv("GROQ_API_KEY", "").strip()
if not api_key:
    sys.exit("❌ Chưa có GROQ_API_KEY trong .env hoặc biến môi trường.")

client = Groq(api_key=api_key)
try:
    response = client.chat.completions.create(
        model=os.getenv("GROQ_MODEL", "groq/compound-mini"),
        messages=[{"role": "user", "content": "Nói 'Xin chào' bằng tiếng Việt"}],
        temperature=0.5,
        max_tokens=50,
    )
    print("✅ Kết nối Groq thành công. Trả lời:")
    print(response.choices[0].message.content)
except Exception as e:
    print(f"❌ Lỗi: {type(e).__name__}: {e}")
