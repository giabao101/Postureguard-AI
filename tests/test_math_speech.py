"""
Kiểm thử đọc công thức Toán/Lý/Hoá → câu nói tiếng Việt. Chạy offline, không cần API.
Mỗi case: (đầu vào, câu nói kỳ vọng) với read_math=True.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import math_speech as ms  # noqa: E402

CASES = [
    # ── Số & đơn vị ────────────────────────────────────────────────────────
    ("1,5", "1 phẩy 5"),
    ("2,5×10⁻³", "2 phẩy 5 nhân 10 mũ trừ 3"),
    ("$2{,}5 \\times 10^{-3}$", "2 phẩy 5 nhân 10 mũ trừ 3"),
    ("đạt 98%", "đạt 98 phần trăm"),
    ("Nhiệt độ cơ thể 37°C", "Nhiệt độ cơ thể 37 độ C"),
    ("g = 9,8 m/s²", "g bằng 9 phẩy 8 mét trên giây bình phương"),
    ("$9{,}8\\ \\text{m/s}^2$", "9 phẩy 8 mét trên giây bình phương"),
    ("động lượng 5 kg·m/s", "động lượng 5 ki-lô-gam mét trên giây"),
    ("điện áp 220 V, tần số 50 Hz", "điện áp 220 vôn, tần số 50 héc"),
    ("giá 1.000.000 đồng", "giá 1000000 đồng"),
    # ── Phân số / hỗn số / tỉ lệ ──────────────────────────────────────────
    ("3/4 quãng đường", "3 phần 4 quãng đường"),
    ("$\\frac{3}{4}$", "3 phần 4"),
    ("tỉ số a/b", "tỉ số a trên b"),
    ("$\\frac{a+b}{c}$", "phân số có tử số a cộng b, mẫu số c"),
    ("$\\frac{\\frac{1}{2}}{3}$", "phân số có tử số 1 phần 2, mẫu số 3"),
    ("2½ cốc", "2 và một phần hai cốc"),
    ("tỉ lệ x:y", "tỉ lệ x trên y"),
    # ── Lũy thừa, căn, log ────────────────────────────────────────────────
    ("x² + y² = r²", "x bình phương cộng y bình phương bằng r bình phương"),
    ("xⁿ", "x mũ n"),
    ("$x^{10}$", "x mũ 10"),
    ("$(a+b)^2$", "a cộng b, tất cả bình phương"),
    ("$\\sqrt{x}$", "căn bậc hai của x"),
    ("$\\sqrt[3]{x}$", "căn bậc ba của x"),
    ("log₂8 = 3", "logarit cơ số 2 của 8 bằng 3"),
    ("$\\log_2 8 = 3$", "logarit cơ số 2 của 8 bằng 3"),
    ("$\\ln x$", "logarit tự nhiên của x"),
    ("eˣ", "e mũ x"),
    ("$e^{x+1}$", "e mũ x cộng 1"),
    # ── Giải tích ──────────────────────────────────────────────────────────
    ("$\\sum_{i=1}^{n} i^2$", "tổng với i chạy từ 1 đến n của i bình phương"),
    ("$\\prod_{k=1}^{n} k$", "tích với k chạy từ 1 đến n của k"),
    ("$\\int_0^1 x^2 \\, dx$", "tích phân từ 0 đến 1 của x bình phương đê x"),
    ("$\\lim_{x \\to 0} \\frac{\\sin x}{x} = 1$", "giới hạn khi x tiến tới 0 của sin x trên x, bằng 1"),
    ("dy/dx", "đạo hàm của y theo x"),
    ("$\\frac{dy}{dx}$", "đạo hàm của y theo x"),
    ("$\\frac{\\partial f}{\\partial x}$", "đạo hàm riêng của f theo x"),
    ("$\\nabla f$", "nabla f"),
    # ── Lượng giác ─────────────────────────────────────────────────────────
    ("sin²x + cos²x = 1", "sin bình phương x cộng cốt bình phương x bằng 1"),
    ("$\\sin^2 x + \\cos^2 x = 1$", "sin bình phương x cộng cốt bình phương x bằng 1"),
    ("$\\tan 30^\\circ$", "tang 30 độ"),
    ("góc 30°", "góc 30 độ"),
    ("$\\arcsin x$", "ác-sin x"),
    # ── Vector & đại số tuyến tính ────────────────────────────────────────
    ("$\\vec{v}$", "vectơ v"),
    ("$|\\vec{v}|$", "độ dài vectơ v"),
    ("$\\vec{a} \\cdot \\vec{b}$", "vectơ a nhân vô hướng vectơ b"),
    ("$\\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}$", "ma trận 2 hàng 2 cột, hàng 1: a, b; hàng 2: c, d"),
    ("$\\begin{vmatrix} 1 & 2 \\\\ 3 & 4 \\end{vmatrix} = -2$",
     "định thức của ma trận 2 hàng 2 cột, hàng 1: 1, 2; hàng 2: 3, 4; bằng âm 2"),
    # ── So sánh / logic / tập hợp ─────────────────────────────────────────
    ("a ≤ b ≥ c ≠ d ≈ e ∝ f ≡ g",
     "a nhỏ hơn hoặc bằng b lớn hơn hoặc bằng c khác d xấp xỉ e tỉ lệ với f đồng nhất với g"),
    ("x ∈ A, y ∉ B, A ⊂ B, A ∪ B, A ∩ B",
     "x thuộc A, y không thuộc B, A là tập con của B, A hợp B, A giao B"),
    ("p ⇒ q, p ⇔ q, ∀x ∃y, ∴ ∵ ±",
     "p suy ra q, p khi và chỉ khi q, với mọi x tồn tại y, vậy nên vì cộng trừ"),
    ("$x \\in \\mathbb{R}$", "x thuộc tập số thực"),
    ("$x = \\pm 2$", "x bằng cộng trừ 2"),
    ("$f(x) = \\begin{cases} x & \\text{nếu } x \\ge 0 \\\\ -x & \\text{nếu } x < 0 \\end{cases}$",
     "f của x bằng x nếu x lớn hơn hoặc bằng 0; âm x nếu x nhỏ hơn 0"),
    # ── Chữ Hy Lạp ─────────────────────────────────────────────────────────
    ("α + β = γ, Δ, Σ, Ω, π, λ, θ, ω",
     "an-pha cộng bê-ta bằng gam-ma, đen-ta, xích-ma, ô-mê-ga, pi, lam-đa, tê-ta, ô-mê-ga"),
    ("$\\Delta = b^2 - 4ac$", "đen-ta bằng b bình phương trừ 4 a c"),
    # ── Hoá học ────────────────────────────────────────────────────────────
    ("$\\ce{H2SO4}$", "hát 2 ét ô 4"),
    ("$\\ce{2H2 + O2 -> 2H2O}$", "2 hát 2 cộng ô 2 tạo thành 2 hát 2 ô"),
    ("$\\ce{N2 + 3H2 <=> 2NH3}$", "nờ 2 cộng 3 hát 2 thuận nghịch tạo thành 2 nờ hát 3"),
    ("$\\ce{CaCO3 ->[t^o] CaO + CO2 ^}$",
     "xê a xê ô 3 tạo thành, điều kiện đun nóng, xê a ô cộng xê ô 2 bay hơi"),
    ("$\\ce{2H2O2 ->[MnO2] 2H2O + O2}$",
     "2 hát 2 ô 2 tạo thành, điều kiện có xúc tác mờ nờ ô 2, 2 hát 2 ô cộng ô 2"),
    ("$\\ce{SO4^2-}$", "ét ô 4 điện tích 2 âm"),
    ("$\\ce{Na+ + Cl- -> NaCl}$", "nờ a điện tích dương cộng xê lờ điện tích âm tạo thành nờ a xê lờ"),
    ("$\\ce{^{14}_{6}C}$", "xê có số khối 14 và số hiệu nguyên tử 6"),
    ("$\\ce{NaCl(dd)}$", "nờ a xê lờ trạng thái dung dịch"),
    ("$\\ce{H2O(l)}$", "hát 2 ô trạng thái lỏng"),
    ("$\\ce{Ca(OH)2}$", "xê a ô hát 2 lần"),
    ("H₂O và CO₂", "hát 2 ô và xê ô 2"),
    ("nồng độ 0,1 M", "nồng độ 0 phẩy 1 mol trên lít"),
    ("pH = 7 và ΔH < 0", "pê hát bằng 7 và đen-ta H nhỏ hơn 0"),
    ("$H = 70\\%$", "H bằng 70 phần trăm"),
    # ── Vật lí ─────────────────────────────────────────────────────────────
    ("F = ma", "F bằng m a"),
    ("$F = ma$", "F bằng m a"),
    ("v = s/t", "v bằng s trên t"),
    ("$v = \\frac{s}{t}$", "v bằng s trên t"),
    ("E = mc²", "E bằng m c bình phương"),
    ("$E = mc^2$", "E bằng m c bình phương"),
    ("P = U·I", "P bằng U nhân I"),
    ("$p = \\frac{F}{S}$", "p bằng F trên S"),
    ("$I = \\frac{U}{R}$", "I bằng U trên R"),
    # ── Xác suất / thống kê ───────────────────────────────────────────────
    ("P(A|B)", "xác suất của A khi biết B"),
    ("$P(A|B) = \\frac{P(A \\cap B)}{P(B)}$",
     "xác suất của A khi biết B bằng phân số có tử số xác suất của A giao B, mẫu số xác suất của B"),
    ("x̄ và σ, μ", "x trung bình và xích-ma, muy"),
    ("$\\bar{x}$", "x trung bình"),
    ("$\\sigma^2$", "xích-ma bình phương"),
    ("Tổng $\\binom{5}{2}$ cách", "Tổng tổ hợp chập 2 của 5 cách"),
    # ── Văn bản hỗn hợp ────────────────────────────────────────────────────
    ("Kết quả là $$\\int_0^1 x^2 dx = \\frac{1}{3}$$ nhé.",
     "Kết quả là tích phân từ 0 đến 1 của x bình phương đê x, bằng 1 phần 3 nhé."),
    ("Model quên bọc: \\frac{1}{2} và \\ce{H2O}", "Model quên bọc: 1 phần 2 và hát 2 ô"),
]


class TestDocCongThuc(unittest.TestCase):
    def test_so_luong_case(self):
        self.assertGreaterEqual(len(CASES), 40)

    def test_tung_case(self):
        for src, expected in CASES:
            with self.subTest(src=src):
                self.assertEqual(ms.to_speech(src, read_math=True), expected)

    def test_khong_con_ky_tu_tho(self):
        for src, _ in CASES:
            out = ms.to_speech(src, read_math=True)
            with self.subTest(src=src):
                for bad in ("\\", "$", "^", "_", "{", "}", "²", "√", "∫", "∑", "≤"):
                    self.assertNotIn(bad, out)


class TestKhongPhaVanBanThuong(unittest.TestCase):
    def test_ma_san_pham_giu_nguyen(self):
        self.assertEqual(ms.to_speech("COVID-19 và RTX4090 dùng 4G"), "COVID-19 và RTX4090 dùng 4G")

    def test_gach_noi_trong_tu(self):
        self.assertEqual(ms.to_speech("bài tập giãn cơ vai-gáy 5-10 phút"), "bài tập giãn cơ vai-gáy 5-10 phút")

    def test_van_ban_tieng_viet(self):
        s = "Bạn nên ngồi thẳng lưng, thả lỏng vai và đặt màn hình ngang tầm mắt."
        self.assertEqual(ms.to_speech(s), s)


class TestCheDoDocNgan(unittest.TestCase):
    def test_cong_thuc_dai_thay_bang_loi_bao(self):
        out = ms.to_speech("Kết quả là $$\\int_0^1 x^2 dx = \\frac{1}{3}$$ nhé.")
        self.assertEqual(out, f"Kết quả là {ms.PLACEHOLDER} nhé.")

    def test_cong_thuc_ngan_van_doc(self):
        self.assertEqual(ms.to_speech("Ta có $x^2$"), "Ta có x bình phương")

    def test_phuong_trinh_hoa_hoc_duoc_doc(self):
        self.assertEqual(ms.to_speech("$\\ce{2H2 + O2 -> 2H2O}$"), "2 hát 2 cộng ô 2 tạo thành 2 hát 2 ô")

    def test_gop_loi_bao_lien_tiep(self):
        out = ms.to_speech("$$\\sum_{i=1}^{n} i^2 = \\frac{n(n+1)(2n+1)}{6}$$ $$\\int_0^1 x\\,dx$$")
        self.assertEqual(out.count(ms.PLACEHOLDER), 1)


class TestFallback(unittest.TestCase):
    def test_lenh_chua_ho_tro_khong_doc_tho(self):
        out = ms.to_speech("Xem $\\unknowncmd{x}$ nhé", read_math=True)
        self.assertEqual(out, f"Xem {ms.PLACEHOLDER} nhé")
        self.assertTrue(any("unknowncmd" in u for u in ms.UNSUPPORTED))

    def test_cu_phap_hong(self):
        out = ms.to_speech("$\\frac{1}{$", read_math=True)
        self.assertNotIn("\\", out)


if __name__ == "__main__":
    unittest.main()
