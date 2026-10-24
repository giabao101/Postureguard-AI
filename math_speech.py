"""
math_speech.py — Đọc công thức Toán / Lý / Hoá thành câu nói tiếng Việt tự nhiên
═══════════════════════════════════════════════════════════════════════════
Thay cho chuỗi regex chắp vá cũ (_latex_to_speech). Kiến trúc:

  to_speech(text)
    ├─ tách đoạn: văn xuôi  ↔  công thức ($…$, $$…$$, \\(…\\), \\[…\\], \\ce{…}, lệnh \\xxx lạc)
    ├─ công thức: tokenize() → Parser (đệ quy, dựng cây) → Renderer (cây → lời)
    │             \\ce{…} → chem_to_speech()  (mhchem: phương trình, ion, đồng vị, trạng thái)
    └─ văn xuôi:  prose_to_speech()  (số thập phân, đơn vị, ký hiệu Unicode, x², log₂8, P(A|B)…)

Nguyên tắc:
  • KHÔNG BAO GIỜ đọc ký tự thô. Gặp cấu trúc chưa hỗ trợ → nói
    "công thức đang hiển thị trên màn hình" và ghi log (UNSUPPORTED) để bổ sung sau.
  • read_math=False (mặc định, giống Siri): chỉ đọc công thức ngắn (≤ 8 từ khi đọc),
    công thức dài thay bằng lời báo có công thức trên màn hình.
  • Giữ nguyên "COVID-19", "RTX4090", "4G"… (không tách chữ–số, không đọc "-" thành "trừ").
"""

from __future__ import annotations

import logging
import re

log = logging.getLogger("math_speech")

PLACEHOLDER = "công thức đang hiển thị trên màn hình"
UNSUPPORTED: list[str] = []   # nhật ký các cấu trúc chưa hỗ trợ (tối đa 100 mục)


class UnsupportedMath(Exception):
    pass


def _unsupported(what: str):
    UNSUPPORTED.append(what)
    del UNSUPPORTED[:-100]
    log.warning("Chưa hỗ trợ đọc công thức: %s", what)
    raise UnsupportedMath(what)


# ═════════════════════════════════════════════════════════════════════════════
#  TỪ ĐIỂN
# ═════════════════════════════════════════════════════════════════════════════
GREEK = {
    "alpha": "an-pha", "beta": "bê-ta", "gamma": "gam-ma", "delta": "đen-ta",
    "epsilon": "ép-xi-lon", "varepsilon": "ép-xi-lon", "zeta": "dê-ta", "eta": "ê-ta",
    "theta": "tê-ta", "vartheta": "tê-ta", "iota": "i-ô-ta", "kappa": "ca-pa",
    "lambda": "lam-đa", "mu": "muy", "nu": "nuy", "xi": "xi", "pi": "pi", "varpi": "pi",
    "rho": "rô", "varrho": "rô", "sigma": "xích-ma", "varsigma": "xích-ma", "tau": "tô",
    "upsilon": "íp-xi-lon", "phi": "phi", "varphi": "phi", "chi": "khi", "psi": "psi",
    "omega": "ô-mê-ga",
    "Gamma": "gam-ma", "Delta": "đen-ta", "Theta": "tê-ta", "Lambda": "lam-đa", "Xi": "xi",
    "Pi": "pi", "Sigma": "xích-ma", "Upsilon": "íp-xi-lon", "Phi": "phi", "Psi": "psi",
    "Omega": "ô-mê-ga",
}
GREEK_UNICODE = {
    "α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon", "ζ": "zeta",
    "η": "eta", "θ": "theta", "ι": "iota", "κ": "kappa", "λ": "lambda", "μ": "mu", "ν": "nu",
    "ξ": "xi", "π": "pi", "ρ": "rho", "σ": "sigma", "ς": "sigma", "τ": "tau", "υ": "upsilon",
    "φ": "phi", "ϕ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega", "Γ": "Gamma", "Δ": "Delta",
    "Θ": "Theta", "Λ": "Lambda", "Ξ": "Xi", "Π": "Pi", "Σ": "Sigma", "Φ": "Phi", "Ψ": "Psi",
    "Ω": "Omega",
}

# Ký hiệu → lời (dùng cho cả công thức và văn xuôi)
SYMBOL_WORDS = {
    "=": "bằng", "+": "cộng", "-": "trừ", "−": "trừ", "±": "cộng trừ", "∓": "trừ cộng",
    "×": "nhân", "·": "nhân", "⋅": "nhân", "*": "nhân", "÷": "chia", "/": "trên",
    "<": "nhỏ hơn", ">": "lớn hơn", "≤": "nhỏ hơn hoặc bằng", "≥": "lớn hơn hoặc bằng",
    "≠": "khác", "≈": "xấp xỉ", "≡": "đồng nhất với", "∝": "tỉ lệ với", "~": "xấp xỉ",
    "∼": "xấp xỉ", "∈": "thuộc", "∉": "không thuộc", "⊂": "là tập con của",
    "⊆": "là tập con của", "⊃": "chứa", "∪": "hợp", "∩": "giao", "⇒": "suy ra",
    "⇔": "khi và chỉ khi", "→": "tiến tới", "←": "được suy ra từ", "∀": "với mọi",
    "∃": "tồn tại", "∴": "vậy nên", "∵": "vì", "∞": "vô cực", "∂": "đạo hàm riêng",
    "∇": "nabla", "°": "độ", "%": "phần trăm", "…": "vân vân", "!": "giai thừa",
    "′": "phẩy", "'": "phẩy", "∅": "tập rỗng", "∠": "góc", "⊥": "vuông góc với",
    "∥": "song song với", "△": "tam giác", ",": ",", ";": ";", ":": "trên", "|": "sao cho",
}
RELATIONS = {"=", "<", ">", "≤", "≥", "≠", "≈", "≡", "∝", "~", "∼", "∈", "∉", "⊂", "⊆",
             "⊃", "⇒", "⇔", "→", ",", ";"}
OPERATORS = {"+", "-", "−", "±", "∓", "×", "·", "⋅", "*", "÷", "/", ":", "∪", "∩"}

CMD_SYMBOLS = {
    "le": "≤", "leq": "≤", "leqslant": "≤", "ge": "≥", "geq": "≥", "geqslant": "≥",
    "ne": "≠", "neq": "≠", "approx": "≈", "equiv": "≡", "propto": "∝", "sim": "∼",
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓", "to": "→",
    "rightarrow": "→", "longrightarrow": "→", "leftarrow": "←", "Rightarrow": "⇒",
    "implies": "⇒", "Leftrightarrow": "⇔", "iff": "⇔", "infty": "∞", "partial": "∂",
    "nabla": "∇", "circ": "°", "degree": "°", "%": "%", "in": "∈", "notin": "∉",
    "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "cup": "∪", "cap": "∩",
    "forall": "∀", "exists": "∃", "therefore": "∴", "because": "∵", "ldots": "…",
    "cdots": "…", "dots": "…", "vdots": "…", "prime": "′", "emptyset": "∅",
    "varnothing": "∅", "angle": "∠", "perp": "⊥", "parallel": "∥", "triangle": "△",
    "mid": "|", "vert": "|", "lt": "<", "gt": ">", "ast": "*",
}
FUNCS = {
    "sin": "sin", "cos": "cốt", "tan": "tang", "tg": "tang", "cot": "cô-tang",
    "cotg": "cô-tang", "sec": "sec", "csc": "cosec", "arcsin": "ác-sin",
    "arccos": "ác-cốt", "arctan": "ác-tang", "sinh": "sin hy-pe-bô-lích",
    "cosh": "cốt hy-pe-bô-lích", "tanh": "tang hy-pe-bô-lích", "ln": "logarit tự nhiên",
    "log": "logarit", "lg": "logarit thập phân", "exp": "e mũ", "det": "định thức",
    "max": "giá trị lớn nhất", "min": "giá trị nhỏ nhất", "gcd": "ước chung lớn nhất",
}
BIGOPS = {"sum": "tổng", "prod": "tích", "int": "tích phân", "iint": "tích phân kép",
          "oint": "tích phân đường", "bigcup": "hợp", "bigcap": "giao"}
SKIP_CMDS = {",", ";", ":", "!", " ", "quad", "qquad", "displaystyle", "textstyle", "limits",
             "nolimits", "mathstrut", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl",
             "Bigr", "biggl", "biggr", "left.", "right."}
TEXT_CMDS = {"text", "textrm", "textit", "textbf", "mbox", "mathrm", "mathit", "mathbf",
             "mathsf", "operatorname", "mathcal", "mathbb"}

LETTER_NAMES = {
    "A": "a", "B": "bê", "C": "xê", "D": "đê", "E": "e", "F": "ép", "G": "giê", "H": "hát",
    "I": "i", "J": "giây", "K": "ca", "L": "lờ", "M": "mờ", "N": "nờ", "O": "ô", "P": "pê",
    "Q": "quy", "R": "rờ", "S": "ét", "T": "tê", "U": "u", "V": "vê", "W": "vê kép",
    "X": "ích", "Y": "i dài", "Z": "dét",
}

UNITS = {
    "km": "ki-lô-mét", "cm": "xen-ti-mét", "mm": "mi-li-mét", "nm": "na-nô-mét", "m": "mét",
    "kg": "ki-lô-gam", "mg": "mi-li-gam", "g": "gam", "ms": "mi-li-giây", "s": "giây",
    "min": "phút", "h": "giờ", "kWh": "ki-lô-oát giờ", "kW": "ki-lô-oát", "W": "oát",
    "kJ": "ki-lô-jun", "J": "jun", "kN": "ki-lô-niu-tơn", "N": "niu-tơn", "mV": "mi-li-vôn",
    "kV": "ki-lô-vôn", "V": "vôn", "mA": "mi-li-am-pe", "A": "am-pe", "Ω": "ôm",
    "kΩ": "ki-lô-ôm", "MHz": "mê-ga-héc", "kHz": "ki-lô-héc", "GHz": "gi-ga-héc", "Hz": "héc",
    "kPa": "ki-lô-pát-xcan", "Pa": "pát-xcan", "atm": "át-mốt-phe", "mol": "mol",
    "mL": "mi-li-lít", "ml": "mi-li-lít", "L": "lít", "l": "lít", "M": "mol trên lít",
    "°C": "độ C", "°F": "độ F", "K": "ken-vin", "kcal": "ki-lô-ca-lo", "cal": "ca-lo",
    "rad": "ra-đi-an", "bpm": "nhịp mỗi phút", "dB": "đê-xi-ben", "lux": "lux",
}
_UNIT_ALT = "|".join(sorted((re.escape(u) for u in UNITS), key=len, reverse=True))
_POW_WORD = {"2": "bình phương", "3": "lập phương"}

SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱˣʸ", "0123456789+-=()nixy")
SUBSCRIPT = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₙᵢⱼ", "0123456789+-=()aeoxnij")
_SUP_CHARS = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱˣʸ"
_SUB_CHARS = "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₙᵢⱼ"
VULGAR = {"½": "một phần hai", "⅓": "một phần ba", "⅔": "hai phần ba", "¼": "một phần tư",
          "¾": "ba phần tư", "⅕": "một phần năm", "⅛": "một phần tám"}


def _num_words(s: str) -> str:
    """'2,5' / '2.5' → '2 phẩy 5'; '1.000.000' → '1000000'. Giữ chữ số để TTS tự đọc."""
    s = s.strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        return s.replace(".", "")
    m = re.fullmatch(r"(\d+)[.,](\d+)", s)
    if m:
        return f"{m.group(1)} phẩy {m.group(2)}"
    return s


def _pow_words(exp: str) -> str:
    exp = exp.strip()
    if exp in _POW_WORD:
        return _POW_WORD[exp]
    exp = exp.replace("-", "trừ ").replace("+", "cộng ")
    return f"mũ {exp}".replace("  ", " ").strip()


# ═════════════════════════════════════════════════════════════════════════════
#  TOKENIZER LaTeX
# ═════════════════════════════════════════════════════════════════════════════
def tokenize(src: str) -> list[tuple[str, str]]:
    src = src.replace("{,}", ",").replace("{.}", ".")
    toks = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c.isspace():
            i += 1
            continue
        if c == "\\":
            if i + 1 < n and src[i + 1] == "\\":
                toks.append(("NL", "\\\\"))
                i += 2
                continue
            m = re.match(r"\\([A-Za-z]+)", src[i:])
            if m:
                toks.append(("CMD", m.group(1)))
                i += len(m.group(0))
            else:
                toks.append(("CMD", src[i + 1] if i + 1 < n else ""))
                i += 2
            continue
        m = re.match(r"\d+(?:[.,]\d+)?", src[i:])
        if m:
            toks.append(("NUM", m.group(0)))
            i += len(m.group(0))
            continue
        kind = {"{": "LB", "}": "RB", "[": "LBR", "]": "RBR", "^": "SUP", "_": "SUB", "&": "AMP"}.get(c)
        if kind:
            toks.append((kind, c))
        elif c.isalpha() and c.isascii():
            toks.append(("LETTER", c))
        elif c in _SUP_CHARS:
            toks.append(("USUP", c.translate(SUPERSCRIPT)))
        elif c in _SUB_CHARS:
            toks.append(("USUB", c.translate(SUBSCRIPT)))
        else:
            toks.append(("SYM", c))
        i += 1
    return toks


# ═════════════════════════════════════════════════════════════════════════════
#  PARSER — dựng cây (tuple) từ token
# ═════════════════════════════════════════════════════════════════════════════
_RAW_CMDS = ("ce",) + tuple(sorted(TEXT_CMDS))


def _protect_raw_groups(src: str):
    """
    Tokenizer bỏ khoảng trắng, nhưng \\ce{2H2 + O2 -> 2H2O} và \\text{khối lượng riêng} cần
    giữ nguyên văn. Thay mỗi nhóm như vậy bằng \\rawN và trả về danh sách (lệnh, nội dung).
    """
    raws, out, i, n = [], [], 0, len(src)
    pat = re.compile(r"\\(" + "|".join(_RAW_CMDS) + r")\s*\{")
    while i < n:
        m = pat.match(src, i)
        if not m:
            out.append(src[i])
            i += 1
            continue
        j, depth = m.end(), 1
        while j < n and depth:
            if src[j] == "{":
                depth += 1
            elif src[j] == "}":
                depth -= 1
            j += 1
        if depth:
            _unsupported(f"thiếu '}}' sau \\{m.group(1)}")
        raws.append((m.group(1), src[m.end():j - 1]))
        out.append(f"\\raw{'abcdefghijklmnopqrstuvwxyz'[len(raws) - 1] if len(raws) <= 26 else 'z'} ")
        i = j
    if len(raws) > 26:
        _unsupported("quá nhiều nhóm \\text/\\ce trong một công thức")
    return "".join(out), raws


class Parser:
    def __init__(self, src: str):
        self.src = src
        protected, self.raws = _protect_raw_groups(src)
        self.t = tokenize(protected)
        self.i = 0

    def _bar_closes_before_paren(self) -> bool:
        """'|' hiện tại là dấu MỞ trị tuyệt đối nếu có '|' đóng trước ')' chưa khớp."""
        depth = 0
        for kind, val in self.t[self.i:]:
            if kind == "SYM" and val == "(":
                depth += 1
            elif kind == "SYM" and val == ")":
                if depth == 0:
                    return False
                depth -= 1
            elif kind == "SYM" and val == "|" and depth == 0:
                return True
        return False

    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else ("EOF", "")

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expect(self, kind):
        tok = self.take()
        if tok[0] != kind:
            _unsupported(f"thiếu '{kind}' trong: {self.src}")
        return tok

    def parse(self):
        node = self.seq(stop=())
        if self.peek()[0] != "EOF":
            _unsupported(f"dư ký hiệu '{self.peek()[1]}' trong: {self.src}")
        return node

    def raw_group(self) -> str:
        """Lấy nguyên văn bên trong {…} (cho \\text, \\ce)."""
        self.expect("LB")
        depth, out = 1, []
        while True:
            kind, val = self.take()
            if kind == "EOF":
                _unsupported(f"thiếu '}}' trong: {self.src}")
            if kind == "LB":
                depth += 1
            elif kind == "RB":
                depth -= 1
                if depth == 0:
                    break
            out.append(("\\" + val + " ") if kind == "CMD" else val)
        return "".join(out)

    def arg(self):
        if self.peek()[0] == "LB":
            self.take()
            node = self.seq(stop=("RB",))
            self.expect("RB")
            return node
        return self.atom()

    def seq(self, stop=(), stop_sym=None, stop_cmd=()):
        items = []
        while True:
            kind, val = self.peek()
            if kind == "EOF" or kind in stop:
                break
            if stop_sym and kind == "SYM" and val == stop_sym:
                break
            if kind == "CMD" and val in stop_cmd:
                break
            if kind == "CMD" and val in ("right", "end") and "RIGHT" in stop:
                break
            node = self.atom()
            if node is None:
                continue
            node = self.scripts(node)
            items.append(node)
        return ("seq", items)

    def scripts(self, base):
        sub = sup = None
        while self.peek()[0] in ("SUP", "SUB", "USUP", "USUB"):
            kind, val = self.take()
            if kind == "USUP":
                s = val
                while self.peek()[0] == "USUP":
                    s += self.take()[1]
                sup = ("seq", [("sym", "-")] + [("num", s[1:])]) if s.startswith("-") and s[1:].isdigit() \
                    else (("num", s) if s.isdigit() else ("seq", Parser(s).parse()[1]))
            elif kind == "USUB":
                s = val
                while self.peek()[0] == "USUB":
                    s += self.take()[1]
                sub = ("num", s) if s.isdigit() else ("seq", Parser(s).parse()[1])
            elif kind == "SUP":
                sup = self.arg()
            else:
                sub = self.arg()
        if sub is not None and sup is not None:
            return ("subsup", base, sub, sup)
        if sup is not None:
            return ("sup", base, sup)
        if sub is not None:
            return ("sub", base, sub)
        return base

    def atom(self):
        kind, val = self.take()
        if kind == "LB":
            node = self.seq(stop=("RB",))
            self.expect("RB")
            return ("group", node)
        if kind == "NUM":
            return ("num", val)
        if kind == "LETTER":
            return ("var", val)
        if kind == "LBR":
            inner = self.seq(stop=("RBR",))
            self.expect("RBR")
            return ("paren", "[", inner, "]")
        if kind == "RBR":
            return ("sym", "]")
        if kind in ("USUP", "USUB"):
            _unsupported(f"chỉ số đứng một mình trong: {self.src}")
        if kind == "SYM":
            if val == "(":
                inner = self.seq(stop_sym=")")
                if self.peek() == ("SYM", ")"):
                    self.take()
                return ("paren", "(", inner, ")")
            if val == "|":
                if not self._bar_closes_before_paren():
                    return ("sym", "|")
                inner = self.seq(stop_sym="|")
                if self.peek() == ("SYM", "|"):
                    self.take()
                    return ("abs", inner)
                return ("seq", [("sym", "|")] + inner[1])
            if val in GREEK_UNICODE:
                return ("greek", GREEK_UNICODE[val])
            if val == "√":
                return ("sqrt", None, self.atom())
            if val in ("∑", "∏", "∫"):
                return ("bigop", {"∑": "sum", "∏": "prod", "∫": "int"}[val])
            return ("sym", val)
        if kind == "CMD":
            return self.command(val)
        if kind in ("AMP", "NL"):
            return ("sym", ",")
        _unsupported(f"token '{val}' trong: {self.src}")

    def command(self, name):
        if name in SKIP_CMDS:
            return None
        if re.fullmatch(r"raw[a-z]", name):
            cmd, raw = self.raws["abcdefghijklmnopqrstuvwxyz".index(name[3])]
            if cmd == "ce":
                return ("ce", raw)
            if cmd in ("mathrm", "mathit", "mathbf") and re.fullmatch(r"[A-Za-z]", raw.strip()):
                return ("var", raw.strip())
            if cmd == "operatorname":
                return ("func", raw.strip())
            if cmd == "mathbb":
                return ("text", {"R": "tập số thực", "N": "tập số tự nhiên", "Z": "tập số nguyên",
                                 "Q": "tập số hữu tỉ", "C": "tập số phức"}.get(raw.strip(), raw))
            return ("text", raw)
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            return ("frac", self.arg(), self.arg())
        if name == "binom":
            return ("binom", self.arg(), self.arg())
        if name == "sqrt":
            index = None
            if self.peek()[0] == "LBR":
                self.take()
                index = self.seq(stop=("RBR",))
                self.expect("RBR")
            return ("sqrt", index, self.arg())
        if name in ("vec", "overrightarrow"):
            return ("vec", self.arg())
        if name in ("bar", "overline"):
            return ("bar", self.arg())
        if name in ("hat", "widehat"):
            return ("hat", self.arg())
        if name == "dot":
            return ("dot", self.arg())
        if name in ("left", "right"):
            if name == "right":
                self.take()
                return None
            kind, val = self.take()
            opener = val if kind in ("SYM", "LBR") else ("{" if (kind == "CMD" and val == "{") else
                                                       ("‖" if (kind == "CMD" and val in ("|", "Vert", "lVert")) else
                                                        ("." if val == "." else val)))
            inner = self.seq(stop=("RIGHT",))
            if self.peek() == ("CMD", "right"):
                self.take()
                self.take()
            if opener == "|":
                return ("abs", inner)
            if opener == "‖":
                return ("norm", inner)
            return ("paren", opener, inner, ")")
        if name in ("{", "lbrace"):
            inner = self.seq(stop_cmd=("}", "rbrace"))
            if self.peek()[0] == "CMD" and self.peek()[1] in ("}", "rbrace"):
                self.take()
            return ("paren", "{", inner, "}")
        if name in ("}", "rbrace"):
            return None
        if name in ("|", "Vert", "lVert", "rVert"):
            return ("sym", "‖")
        if name == "begin":
            return self.environment()
        if name in BIGOPS:
            return ("bigop", name)
        if name == "lim":
            return ("lim",)
        if name in FUNCS:
            return ("func", name)
        if name in GREEK:
            return ("greek", name)
        if name == "hbar":
            return ("text", "h gạch")
        if name in CMD_SYMBOLS:
            return ("sym", CMD_SYMBOLS[name])
        if name in ("langle", "rangle"):
            return ("sym", "," if name == "rangle" else "")
        _unsupported(f"lệnh \\{name}")

    def environment(self):
        env = self.raw_group().strip()
        if env == "array" and self.peek()[0] == "LB":
            self.raw_group()
        rows, row, cell = [], [], []
        while True:
            kind, val = self.peek()
            if kind == "EOF":
                _unsupported(f"thiếu \\end{{{env}}}")
            if kind == "CMD" and val == "end":
                self.take()
                self.raw_group()
                break
            if kind == "AMP":
                self.take()
                row.append(("seq", cell))
                cell = []
                continue
            if kind == "NL":
                self.take()
                row.append(("seq", cell))
                rows.append(row)
                row, cell = [], []
                continue
            node = self.atom()
            if node is not None:
                cell.append(self.scripts(node))
        if cell or row:
            row.append(("seq", cell))
            rows.append(row)
        rows = [r for r in rows if any(c[1] for c in r)]
        if env in ("cases", "dcases"):
            return ("cases", rows)
        if env in ("pmatrix", "bmatrix", "matrix", "vmatrix", "Vmatrix", "Bmatrix", "smallmatrix", "array"):
            return ("matrix", env, rows)
        if env in ("aligned", "align", "align*", "gathered", "split", "eqnarray"):
            flat = []
            for r in rows:
                for c in r:
                    flat.extend(c[1])
                flat.append(("sym", ";"))
            return ("seq", flat)
        _unsupported(f"môi trường {env}")


# ═════════════════════════════════════════════════════════════════════════════
#  RENDERER — cây → lời
# ═════════════════════════════════════════════════════════════════════════════
def _is_simple(node) -> bool:
    """Một 'khối' đọc gọn (số, biến, chữ Hy Lạp, hoặc nhóm chỉ chứa một khối như vậy)."""
    k = node[0]
    if k in ("num", "var", "greek"):
        return True
    if k in ("seq", "group"):
        items = node[1][1] if k == "group" else node[1]
        return len(items) == 1 and _is_simple(items[0])
    return False


def _is_short(node) -> bool:
    """Tối đa 2 khối đơn giản/hàm, không có toán tử — đọc được dạng "sin x trên x"."""
    items = _items(node)
    return 0 < len(items) <= 2 and all(i[0] in ("num", "var", "greek", "func") for i in items)


def _items(node):
    if node[0] == "seq":
        return node[1]
    if node[0] == "group":
        return _items(node[1])
    return [node]


def _has_vec(node) -> bool:
    if not isinstance(node, tuple):
        return False
    if node[0] == "vec":
        return True
    return any(_has_vec(x) for x in node[1:] if isinstance(x, tuple)) or \
        any(_has_vec(y) for x in node[1:] if isinstance(x, list) for y in x)


class Renderer:
    def __init__(self):
        self.in_exponent = False

    def render(self, node) -> str:
        out = self._r(node)
        return _clean(out)

    def _seq(self, items) -> str:
        words = []
        i = 0
        prev_kind = None   # None | "op" | "rel" | "val"
        while i < len(items):
            node = items[i]
            nxt = items[i + 1] if i + 1 < len(items) else None
            k = node[0]

            # Toán tử lớn: tổng/tích/tích phân/giới hạn — phần còn lại tới quan hệ kế tiếp là "thân"
            core = node[1] if k in ("sub", "sup", "subsup") else node
            if core[0] in ("bigop", "lim"):
                j = i + 1
                while j < len(items) and not (items[j][0] == "sym" and items[j][1] in RELATIONS):
                    j += 1
                words.append(self._bigop(node, items[i + 1:j]))
                i = j
                prev_kind = "val"
                continue

            # log_b x, ln x, sin² x… — hàm áp dụng cho khối kế tiếp
            if core[0] == "func":
                text, consumed = self._func(node, items[i + 1:])
                words.append(text)
                i += 1 + consumed
                prev_kind = "val"
                continue

            # P(A|B) — xác suất
            if k == "var" and node[1] == "P" and nxt is not None and nxt[0] == "paren":
                inner = _items(nxt[2])
                bar = next((n for n, x in enumerate(inner) if x == ("sym", "|")), None)
                if bar is not None:
                    words.append(f"xác suất của {self._seq(inner[:bar])} khi biết {self._seq(inner[bar + 1:])}")
                else:
                    words.append(f"xác suất của {self._seq(inner)}")
                i += 2
                prev_kind = "val"
                continue

            # f(x) — hàm số
            if k == "var" and node[1] in "fghFGHuv" and nxt is not None and nxt[0] == "paren" and nxt[1] == "(":
                words.append(f"{node[1]} của {self._seq(_items(nxt[2]))}")
                i += 2
                prev_kind = "val"
                continue

            if k == "sym":
                s = node[1]
                if s in ("-", "−") and prev_kind in (None, "op", "rel"):
                    words.append("trừ" if self.in_exponent else "âm")
                elif s in ("·", "⋅", "×") and i > 0 and _has_vec(items[i - 1]) and nxt is not None and _has_vec(nxt):
                    words.append("nhân vô hướng" if s != "×" else "nhân có hướng")
                elif s == "°":
                    words.append("độ")
                elif s == "‖":
                    words.append("chuẩn")
                elif s in SYMBOL_WORDS:
                    words.append(SYMBOL_WORDS[s])
                elif s == "":
                    pass
                else:
                    _unsupported(f"ký hiệu '{s}'")
                prev_kind = "rel" if s in RELATIONS else ("op" if s in OPERATORS else "val")
                i += 1
                continue

            # dx trong tích phân / vi phân: "d" + biến
            if k == "var" and node[1] == "d" and nxt is not None and nxt[0] in ("var", "greek"):
                words.append(f"đê {self._r(nxt)}")
                i += 2
                prev_kind = "val"
                continue

            words.append(self._r(node))
            prev_kind = "val"
            i += 1
        return " ".join(w for w in words if w)

    def _func(self, node, rest):
        """Trả về (lời, số khối đã dùng ở `rest`)."""
        k = node[0]
        fn = node[1] if k == "func" else node[1][1]
        name = FUNCS.get(fn, fn)
        sub = node[2] if k in ("sub", "subsup") else None
        sup = node[2] if k == "sup" else (node[3] if k == "subsup" else None)
        head = name
        if fn == "log" and sub is not None:
            head = f"logarit cơ số {self._r(sub)}"
        if sup is not None:
            head += " " + _pow_words(self._plain(sup))
        if not rest:
            return head, 0
        arg = rest[0]
        consumed = 1
        if arg[0] == "paren":
            body = self._seq(_items(arg[2]))
            simple = len(_items(arg[2])) == 1
        else:
            # gom khối liền sau tới toán tử/quan hệ: sin 2x, log_2 8
            j = 0
            while j < len(rest) and not (rest[j][0] == "sym"):
                j += 1
            j = max(j, 1)
            body = self._seq(rest[:j])
            consumed = j
            simple = j == 1
        if fn in ("ln", "log", "lg", "det", "max", "min", "gcd"):
            return f"{head} của {body}" + ("" if simple else ","), consumed
        if fn == "exp":
            return f"e mũ {body}" + ("" if simple else ","), consumed
        return f"{head} {body}" + ("" if simple else ","), consumed

    def _bigop(self, node, body_items):
        k = node[0]
        core = node[1] if k in ("sub", "sup", "subsup") else node
        lower = node[2] if k in ("sub", "subsup") else None
        upper = node[2] if k == "sup" else (node[3] if k == "subsup" else None)
        body = self._seq(body_items) if body_items else ""
        if core[0] == "lim":
            cond = self._r(lower) if lower is not None else ""
            text = f"giới hạn khi {cond}" if cond else "giới hạn"
            return f"{text} của {body}," if body else text
        name = BIGOPS[core[1]]
        if core[1] in ("int", "iint", "oint"):
            rng = ""
            if lower is not None and upper is not None:
                rng = f" từ {self._r(lower)} đến {self._r(upper)}"
            elif lower is not None:
                rng = f" trên {self._r(lower)}"
            return f"{name}{rng} của {body}," if body else f"{name}{rng}"
        rng = ""
        if lower is not None:
            low_items = _items(lower)
            eq = next((n for n, x in enumerate(low_items) if x == ("sym", "=")), None)
            if eq is not None and upper is not None:
                rng = f" với {self._seq(low_items[:eq])} chạy từ {self._seq(low_items[eq + 1:])} đến {self._r(upper)}"
            else:
                rng = f" theo {self._r(lower)}" + (f" đến {self._r(upper)}" if upper is not None else "")
        return f"{name}{rng} của {body}," if body else f"{name}{rng}"

    def _plain(self, node) -> str:
        """Đọc phần mũ (dấu trừ đầu là 'trừ', không phải 'âm')."""
        old = self.in_exponent
        self.in_exponent = True
        try:
            return self._r(node)
        finally:
            self.in_exponent = old

    def _r(self, node) -> str:
        k = node[0]
        if k == "seq":
            return self._seq(node[1])
        if k == "group":
            return self._r(node[1])
        if k == "num":
            return _num_words(node[1])
        if k == "var":
            return node[1]
        if k == "greek":
            return GREEK[node[1]]
        if k == "text":
            raw = node[1].strip()
            if re.fullmatch(rf"(?:{_UNIT_ALT})(?:\^?[23²³])?(?:[·*/](?:{_UNIT_ALT})(?:\^?[23²³])?)*", raw):
                return _unit_expr_words(raw)
            return prose_to_speech(node[1])
        if k == "sym":
            return self._seq([node])
        if k == "func":
            return self._func(node, [])[0]
        if k in ("bigop", "lim"):
            return self._bigop(node, [])
        if k == "frac":
            return self._frac(node[1], node[2])
        if k == "binom":
            return f"tổ hợp chập {self._r(node[2])} của {self._r(node[1])}"
        if k == "sqrt":
            idx, body = node[1], node[2]
            deg = "hai" if idx is None else {"2": "hai", "3": "ba", "4": "bốn"}.get(self._r(idx), self._r(idx))
            text = f"căn bậc {deg} của {self._r(body)}"
            return text if _is_simple(body) else text + ","
        if k == "vec":
            return f"vectơ {self._r(node[1])}"
        if k == "bar":
            return f"{self._r(node[1])} trung bình"
        if k == "hat":
            return f"{self._r(node[1])} mũ"
        if k == "dot":
            return f"đạo hàm theo thời gian của {self._r(node[1])}"
        if k == "abs":
            if _has_vec(node[1]):
                return f"độ dài {self._r(node[1])}"
            inner = self._r(node[1])
            return f"giá trị tuyệt đối của {inner}" + ("" if _is_simple(node[1]) else ",")
        if k == "norm":
            return f"chuẩn của {self._r(node[1])}"
        if k == "paren":
            opener, inner = node[1], node[2]
            body = self._r(inner)
            if opener == "{":
                return f"tập hợp {body}"
            if _is_simple(inner) or not body:
                return body
            return f"mở ngoặc {body} đóng ngoặc"
        if k in ("sup", "sub", "subsup"):
            return self._scripts(node)
        if k == "matrix":
            return self._matrix(node[1], node[2])
        if k == "cases":
            parts = []
            for row in node[1]:
                expr = self._r(row[0])
                cond = self._r(row[1]) if len(row) > 1 else ""
                cond = re.sub(r"^(nếu|khi|if|với)\s+", "", cond.strip())
                parts.append(f"{expr} nếu {cond}" if cond else expr)
            return "; ".join(parts) + ";"
        if k == "ce":
            return chem_to_speech(node[1])
        _unsupported(f"nút {k}")

    def _frac(self, num, den) -> str:
        n_items, d_items = _items(num), _items(den)
        # Đạo hàm: dy/dx, d/dx, ∂f/∂x
        if d_items and d_items[0] in (("var", "d"), ("sym", "∂")) and n_items and n_items[0] == d_items[0]:
            partial = d_items[0] == ("sym", "∂")
            var = self._seq(d_items[1:])
            what = self._seq(n_items[1:])
            kind = "đạo hàm riêng" if partial else "đạo hàm"
            return f"{kind} của {what} theo {var}" if what else f"{kind} theo {var} của"
        if _is_simple(num) and _is_simple(den):
            both_numbers = _items(num)[0][0] == "num" and _items(den)[0][0] == "num"
            return f"{self._r(num)} {'phần' if both_numbers else 'trên'} {self._r(den)}"
        if _is_short(num) and _is_short(den):
            return f"{self._r(num)} trên {self._r(den)}"
        return f"phân số có tử số {self._r(num)}, mẫu số {self._r(den)},"

    def _scripts(self, node) -> str:
        k = node[0]
        base = node[1]
        sub = node[2] if k in ("sub", "subsup") else None
        sup = node[2] if k == "sup" else (node[3] if k == "subsup" else None)
        b = self._r(base)
        if sub is not None:
            s = self._r(sub)
            b = f"{b} {s}" if _is_simple(sub) else f"{b} chỉ số {s},"
        if sup is None:
            return b
        sup_items = _items(sup)
        if sup_items in ([("sym", "°")], [("sym", "∘")]):
            return f"{b} độ"
        if sup_items in ([("sym", "′")], [("sym", "'")]):
            return f"{b} phẩy"
        if len(sup_items) == 1 and sup_items[0] == ("var", "T") and base[0] in ("var", "group", "paren"):
            return f"{b} chuyển vị"
        exp = self._plain(sup)
        words = _pow_words(exp) if _is_simple(sup) or exp.startswith("trừ") else f"mũ {exp},"
        simple_base = _is_simple(base) or base[0] in ("vec", "bar", "abs", "greek")
        if not simple_base and base[0] in ("paren", "group", "seq"):
            inner = self._r(base[2]) if base[0] == "paren" else b
            return f"{inner}, tất cả {words}"
        return f"{b} {words}"

    def _matrix(self, env, rows) -> str:
        n_rows = len(rows)
        n_cols = max((len(r) for r in rows), default=0)
        body = "; ".join(f"hàng {i + 1}: " + ", ".join(self._r(c) for c in r) for i, r in enumerate(rows))
        if env in ("vmatrix",):
            return f"định thức của ma trận {n_rows} hàng {n_cols} cột, {body};"
        return f"ma trận {n_rows} hàng {n_cols} cột, {body};"


def latex_to_speech(src: str) -> str:
    """Một biểu thức LaTeX (không kèm $) → lời. Ném UnsupportedMath nếu chưa hỗ trợ."""
    return Renderer().render(Parser(src).parse())


# ═════════════════════════════════════════════════════════════════════════════
#  HOÁ HỌC (mhchem)
# ═════════════════════════════════════════════════════════════════════════════
_STATES = {"r": "rắn", "s": "rắn", "l": "lỏng", "k": "khí", "g": "khí", "dd": "dung dịch",
           "aq": "dung dịch"}
_ARROW_RE = re.compile(r"(<=>|<->|->|<-|⇌|→|=)(?:\[([^\]]*)\])?(?:\[([^\]]*)\])?")


def _letters(sym: str) -> str:
    return " ".join(LETTER_NAMES.get(ch.upper(), ch) for ch in sym)


def _charge_words(ch: str) -> str:
    ch = ch.strip("{}").replace("−", "-")
    m = re.fullmatch(r"(\d*)([+-])|([+-])(\d*)", ch)
    if not m:
        _unsupported(f"điện tích '{ch}'")
    num = m.group(1) if m.group(1) is not None else m.group(4)
    sign = m.group(2) or m.group(3)
    word = "dương" if sign == "+" else "âm"
    return f"điện tích {num} {word}" if num and num != "1" else f"điện tích {word}"


def _arrow_condition(text: str) -> str:
    t = text.strip().replace("{", "").replace("}", "")
    if not t:
        return ""
    parts = []
    for p in re.split(r"[,;]\s*", t):
        p = p.strip()
        if p in ("t^o", "t^0", "t°", "to", "t", "t^\\circ", "Δ", "\\Delta"):
            parts.append("đun nóng")
        elif p.lower() in ("xt", "x.t", "xúc tác"):
            parts.append("có xúc tác")
        elif p.lower() in ("as", "ánh sáng", "hv", "hν"):
            parts.append("chiếu sáng")
        elif re.fullmatch(r"(?:[A-Z][a-z]?\d*)+", p):
            parts.append(f"có xúc tác {_species(p)}")
        elif p:
            parts.append(prose_to_speech(p))
    return ", ".join(parts)


def _species(tok: str) -> str:
    tok = tok.strip()
    if tok in ("^", "↑"):
        return "bay hơi"
    if tok in ("v", "↓"):
        return "kết tủa"
    words = []
    m = re.match(r"^(.*?)\s*\((r|s|l|k|g|dd|aq)\)$", tok)
    state = None
    if m:
        tok, state = m.group(1), _STATES[m.group(2)]
    m = re.match(r"^\^\{?(\d+)\}?(?:_\{?(\d+)\}?)?([A-Z][a-z]?)$", tok)
    if m:
        mass, z, el = m.groups()
        text = f"{_letters(el)} có số khối {mass}"
        if z:
            text += f" và số hiệu nguyên tử {z}"
        return text + (f", trạng thái {state}" if state else "")
    m = re.match(r"^(\d+(?:/\d+)?)\s*(.*)$", tok)
    if m and m.group(2):
        coef, tok = m.groups()
        words.append(coef.replace("/", " phần "))
    charge = None
    m = re.match(r"^(.*?)\^\{?([0-9]*[+\-−][0-9]*)\}?$", tok)
    if m:
        tok, charge = m.groups()
    else:
        m = re.match(r"^(.*[A-Za-z0-9\)])([+\-])$", tok)
        if m:
            tok, charge = m.groups()
    i = 0
    body = []
    while i < len(tok):
        c = tok[i]
        m = re.match(r"[A-Z][a-z]?", tok[i:])
        if m:
            body.append(_letters(m.group(0)))
            i += len(m.group(0))
            continue
        m = re.match(r"\d+", tok[i:])
        if m:
            body.append(m.group(0))
            i += len(m.group(0))
            continue
        if c == "(":
            j = tok.find(")", i)
            if j < 0:
                _unsupported(f"thiếu ')' trong {tok}")
            inner = _species(tok[i + 1:j])
            i = j + 1
            m = re.match(r"\d+", tok[i:])
            if m:
                body.append(f"{inner} {m.group(0)} lần")
                i += len(m.group(0))
            else:
                body.append(inner)
            continue
        if c in "·.*":
            body.append("ngậm")
            i += 1
            continue
        _unsupported(f"ký hiệu hoá học '{c}' trong {tok}")
    words.append(" ".join(body))
    if charge:
        words.append(_charge_words(charge))
    if state:
        words.append(f"trạng thái {state}")
    return " ".join(w for w in words if w)


def chem_to_speech(raw: str) -> str:
    raw = raw.strip()
    out = []
    pos = 0
    for m in _ARROW_RE.finditer(raw):
        out.append(("species", raw[pos:m.start()]))
        out.append(("arrow", m))
        pos = m.end()
    out.append(("species", raw[pos:]))
    words = []
    for kind, val in out:
        if kind == "arrow":
            arrow, above, below = val.groups()
            w = {"<=>": "thuận nghịch tạo thành", "<->": "thuận nghịch tạo thành",
                 "⇌": "thuận nghịch tạo thành", "<-": "được tạo thành từ"}.get(arrow, "tạo thành")
            cond = ", ".join(c for c in (_arrow_condition(above or ""), _arrow_condition(below or "")) if c)
            words.append(f"{w}, điều kiện {cond}," if cond else w)
            continue
        for part in re.split(r"\s+\+\s+", val.strip()):
            part = part.strip()
            if not part:
                continue
            for sub in part.split():
                words.append(_species(sub))
            words.append("cộng")
        if words and words[-1] == "cộng":
            words.pop()
    return _clean(" ".join(words))


# ═════════════════════════════════════════════════════════════════════════════
#  VĂN XUÔI — ký hiệu Unicode, đơn vị, số
# ═════════════════════════════════════════════════════════════════════════════
_NUM = r"\d+(?:[.,]\d+)*"


def _unit_expr_words(expr: str) -> str:
    """'kg·m/s²' → 'ki-lô-gam mét trên giây bình phương'."""
    out = []
    for piece in re.split(r"([·*./])", expr):
        if piece in ("·", "*", "."):
            continue
        if piece == "/":
            out.append("trên")
            continue
        m = re.fullmatch(rf"({_UNIT_ALT})(\^?[23²³])?", piece)
        if not m:
            return expr
        out.append(UNITS[m.group(1)])
        if m.group(2):
            out.append(_POW_WORD[m.group(2)[-1].translate(SUPERSCRIPT)])
    return " ".join(out)


_UNIT_RE = re.compile(
    rf"(?P<num>{_NUM})(?P<sp>\s?)(?P<unit>(?:{_UNIT_ALT})(?:\^?[23²³])?(?:[·*/](?:{_UNIT_ALT})(?:\^?[23²³])?)*)"
    r"(?![A-Za-zÀ-ỹ0-9])")


def prose_to_speech(text: str) -> str:
    if not text:
        return text
    t = text

    # Đạo hàm, xác suất, trung bình, trị tuyệt đối
    t = re.sub(r"\bd([a-zA-Z])\s*/\s*d([a-zA-Z])\b", r"đạo hàm của \1 theo \2", t)
    t = re.sub(r"\bP\(\s*([^()|]+?)\s*\|\s*([^()]+?)\s*\)", r"xác suất của \1 khi biết \2", t)
    t = re.sub(r"\bP\(\s*([^()|]+?)\s*\)", r"xác suất của \1", t)
    t = re.sub(r"([A-Za-z])̄", r"\1 trung bình", t)
    t = re.sub(r"\|\s*([A-Za-z0-9]+)\s*\|", r"giá trị tuyệt đối của \1", t)
    t = re.sub(r"\bpH\b", "pê hát", t)

    # Biến dính liền cạnh dấu "=" (F = ma, E = mc²) → tách chữ cái
    t = re.sub(r"(=\s*)([a-z]{2,3})(?=[\s²³⁰-⁹ⁿ,.;)]|$)", lambda m: m.group(1) + " ".join(m.group(2)), t)

    # Hỗn số / phân số đặc biệt
    for ch, w in VULGAR.items():
        t = re.sub(rf"(\d)\s*{ch}", rf"\1 và {w}", t)
        t = t.replace(ch, w)

    # Logarit có cơ số: log₂8, log_2 8
    t = re.sub(r"\blog\s*([₀-₉]+)\s*(\w+)",
               lambda m: f"logarit cơ số {m.group(1).translate(SUBSCRIPT)} của {m.group(2)}", t)
    t = re.sub(r"\bln\s+(\w+)", r"logarit tự nhiên của \1", t)

    # Lượng giác có mũ: sin²x
    trig = {"sin": "sin", "cos": "cốt", "tan": "tang", "cot": "cô-tang", "arcsin": "ác-sin",
            "arccos": "ác-cốt", "arctan": "ác-tang"}
    t = re.sub(r"\b(arcsin|arccos|arctan|sin|cos|tan|cot)([²³])\s*([A-Za-zα-ω])",
               lambda m: f"{trig[m.group(1)]} {_POW_WORD[m.group(2).translate(SUPERSCRIPT)]} {m.group(3)}", t)
    t = re.sub(r"\b(arcsin|arccos|arctan|cos|tan|cot)\b(?=\s*[A-Za-zα-ω0-9(])", lambda m: trig[m.group(1)], t)

    # Đơn vị sau số (trước khi xử lý số thập phân để giữ cụm "9,8 m/s²")
    t = re.sub(r"(\d)\s*°\s*([CF])\b", r"\1 độ \2", t)
    t = _UNIT_RE.sub(lambda m: f"{_num_words(m.group('num'))} {_unit_expr_words(m.group('unit'))}", t)
    t = re.sub(r"(\d)\s*°", r"\1 độ", t)
    t = re.sub(r"(\d)\s*%", r"\1 phần trăm", t)

    # Số mũ Unicode: 10⁻³, x², xⁿ, eˣ
    def sup_repl(m):
        exp = m.group(2).translate(SUPERSCRIPT)
        return f"{m.group(1)} {_pow_words(exp)}"
    t = re.sub(rf"([0-9A-Za-zα-ωΑ-Ω\)])([{_SUP_CHARS}]+)", sup_repl, t)

    # Chỉ số dưới Unicode: H₂O (công thức hoá học) hoặc x₁
    def sub_formula(m):
        tok = m.group(0)
        plain = tok.translate(SUBSCRIPT)
        if re.fullmatch(r"(?:[A-Z][a-z]?\d*)+", plain) and any(c in _SUB_CHARS for c in tok):
            try:
                return _species(plain)
            except UnsupportedMath:
                return plain
        return re.sub(rf"([A-Za-z])([{_SUB_CHARS}]+)",
                      lambda mm: f"{mm.group(1)} {mm.group(2).translate(SUBSCRIPT)}", tok)
    t = re.sub(rf"[A-Za-z][A-Za-z0-9{_SUB_CHARS}]*[{_SUB_CHARS}][A-Za-z0-9{_SUB_CHARS}]*", sub_formula, t)

    # Phân số & tỉ lệ
    t = re.sub(r"(?<![\d/])(\d+)\s*/\s*(\d+)(?![\d/])", r"\1 phần \2", t)
    t = re.sub(r"(?<![A-Za-zÀ-ỹ])([A-Za-z])\s*/\s*([A-Za-z])(?![A-Za-zÀ-ỹ])", r"\1 trên \2", t)
    t = re.sub(r"(?<![A-Za-zÀ-ỹ\d])([A-Za-z])\s*:\s*([A-Za-z])(?![A-Za-zÀ-ỹ])", r"\1 trên \2", t)

    # Số thập phân & hàng nghìn
    t = re.sub(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+)(?![\d]|[.,]\d)", lambda m: m.group(1).replace(".", ""), t)
    t = re.sub(r"(?<![\d.,])(\d+)[.,](\d+)(?![\d]|[.,]\d)", r"\1 phẩy \2", t)

    # Căn: √x, √(x+1)
    t = re.sub(r"√\s*\(([^()]+)\)", r"căn bậc hai của \1,", t)
    t = re.sub(r"√\s*(\w+)", r"căn bậc hai của \1", t)

    # Dấu trừ Unicode: −5 (âm) / a − b (trừ)
    t = re.sub(r"(^|[\s(=])−\s*(?=\d)", r"\1âm ", t)
    t = t.replace("−", " trừ ")

    # Chữ Hy Lạp
    for ch, name in GREEK_UNICODE.items():
        t = t.replace(ch, f" {GREEK[name]} ")

    # Ký hiệu quan hệ/logic/tập hợp (không đụng "-" và "/" trong văn bản thường)
    for sym in ("≤", "≥", "≠", "≈", "≡", "∝", "∈", "∉", "⊂", "⊆", "∪", "∩", "⇒", "⇔", "∀",
                "∃", "∴", "∵", "±", "∓", "×", "÷", "·", "→", "∞", "∂", "∇", "∑", "∫", "∅"):
        if sym in t:
            word = {"∑": "tổng", "∫": "tích phân", "→": "tạo thành" if "->" in text else "tiến tới"}.get(sym, SYMBOL_WORDS.get(sym))
            t = t.replace(sym, f" {word} ")
    t = re.sub(r"(?<=[\w)])\s*=\s*(?=[\w(−-])", " bằng ", t)
    t = re.sub(r"(?<=[\w)²³])\s*\+\s*(?=[\w(])", " cộng ", t)
    t = re.sub(r"(?<=[\w)])\s+-\s+(?=[\w(])", " trừ ", t)
    t = re.sub(r"(?<=[\w)])\s*<\s*(?=[\w(−-])", " nhỏ hơn ", t)
    t = re.sub(r"(?<=[\w)])\s*>\s*(?=[\w(−-])", " lớn hơn ", t)
    return _clean(t)


def _clean(t: str) -> str:
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\s+([,;.:!?])", r"\1", t)
    t = re.sub(r"([,;])(?:\s*[,;])+", r"\1", t)
    t = re.sub(r",(?=[^\s\d])", ", ", t)
    t = re.sub(r"\(\s+", "(", t)
    t = re.sub(r"\s+\)", ")", t)
    return t.strip().rstrip(",;").strip()


# ═════════════════════════════════════════════════════════════════════════════
#  ĐIỂM VÀO CHÍNH
# ═════════════════════════════════════════════════════════════════════════════
_MATH_RE = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\\((.+?)\\\)|(?<![\\$])\$(?!\$)(.+?)(?<!\\)\$", re.DOTALL)


def _split_stray_commands(prose: str):
    """Tìm lệnh LaTeX "lạc" ngoài $…$ (model quên bọc), ví dụ "\\ce{H2O}" hay "\\frac{1}{2}"."""
    out, i, n, start = [], 0, len(prose), 0
    while i < n:
        if prose[i] == "\\" and i + 1 < n and prose[i + 1].isalpha():
            j = i + 1
            while j < n and prose[j].isalpha():
                j += 1
            while j < n and prose[j] in "{[^_":
                if prose[j] in "^_":
                    j += 1
                    if j < n and prose[j] not in "{[":
                        j += 1
                        continue
                if j >= n:
                    break
                close = "}" if prose[j] == "{" else "]"
                opener = prose[j]
                depth, j = 1, j + 1
                while j < n and depth:
                    if prose[j] == opener:
                        depth += 1
                    elif prose[j] == close:
                        depth -= 1
                    j += 1
            out.append(("prose", prose[start:i]))
            out.append(("math", prose[i:j]))
            start = i = j
            continue
        i += 1
    out.append(("prose", prose[start:]))
    return out


def _segments(text: str):
    pos = 0
    for m in _MATH_RE.finditer(text):
        if m.start() > pos:
            yield from _split_stray_commands(text[pos:m.start()])
        body = next(g for g in m.groups() if g is not None)
        yield ("display" if (m.group(1) or m.group(2)) else "math", body)
        pos = m.end()
    if pos < len(text):
        yield from _split_stray_commands(text[pos:])


def to_speech(text: str, read_math: bool = False, short_words: int = 8) -> str:
    """
    Văn bản (có thể chứa LaTeX/mhchem/ký hiệu) → câu nói tiếng Việt cho TTS.
    read_math=True: đọc toàn bộ công thức. False: chỉ đọc công thức ngắn (≤ short_words từ),
    còn lại nói "công thức đang hiển thị trên màn hình".
    """
    if not text:
        return text
    parts = []
    for kind, body in _segments(text):
        if kind == "prose":
            if body.strip():
                parts.append(prose_to_speech(body))
            continue
        try:
            spoken = latex_to_speech(body)
        except UnsupportedMath:
            spoken = None
        except Exception as e:  # lỗi lạ của parser cũng không được làm hỏng câu trả lời
            _note = f"lỗi phân tích ({type(e).__name__}): {body[:60]}"
            UNSUPPORTED.append(_note)
            log.warning(_note)
            spoken = None
        limit = short_words * 2 if "\\ce" in body else short_words  # phương trình hoá học được đọc dài hơn
        if spoken is None or (not read_math and len(spoken.split()) > limit):
            if not parts or not parts[-1].endswith(PLACEHOLDER):
                parts.append(PLACEHOLDER)
            continue
        parts.append(spoken)
    out = " ".join(p for p in parts if p)
    return _clean(re.sub(r"\s+", " ", out))
