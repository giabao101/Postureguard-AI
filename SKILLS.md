# 4 bộ skill đã tải & đã cài (2026-10-28)

Nguồn clone: `vendor/skills-src/` · Đích cài: `C:\Users\FRT\.dsh\skills\` (dùng cho mọi project).
Tổng: **77 skill**, mỗi skill là `<tên>/SKILL.md` + frontmatter `name`/`description`, không trùng tên.

| Bộ | Repo | Số skill | Ghi chú |
|---|---|---|---|
| Ponytail | DietrichGebert/ponytail | 6 | triết lý "lập trình viên senior lười" |
| Agent Skills | addyosmani/agent-skills | 25 | quy trình kỹ thuật theo 6 pha |
| Graphify | Graphify-Labs/graphify | 1 | knowledge graph cho codebase |
| OmniRoute | diegosouzapw/OmniRoute | 45 | tài liệu CLI/API của AI gateway |

---

## 1. Ponytail — code ít nhất mà vẫn xong việc

- Chọn giải pháp đầu tiên **thật sự chạy được**: có cần tồn tại → đã có trong codebase → stdlib/platform → dependency đã cài → một dòng → code tối thiểu.
- "Lười với giải pháp, không lười với thay đổi": vẫn phải sửa callers, tests, fixtures bị ảnh hưởng.
- Xoá code tốt hơn thêm code; không abstraction/wrapper/config "để sau".
- Không bao giờ cắt: validation ở biên tin cậy, xử lý lỗi chống mất dữ liệu, security, accessibility, calibration cho hardware thật.
- Mọi chỗ vá tạm ghi `shortcut: <giới hạn>, <khi nào nâng cấp>` để `/ponytail-debt` thu thành sổ nợ.
- 3 mức: `lite` (làm đúng yêu cầu, nêu lựa chọn nhỏ hơn), `full` (mặc định), `ultra` (chất vấn cả yêu cầu).
- Bộ lệnh: `ponytail`, `ponytail-audit` (audit cả repo, 3 nhóm Must/Should/Nice), `ponytail-review` (review diff + code liên quan), `ponytail-debt`, `ponytail-gain` (benchmark: −53% LOC, −45% token, −26% cost, −41% thời gian), `ponytail-help`.

## 2. Agent Skills — vòng đời 6 pha

```
DEFINE → PLAN → BUILD → VERIFY → REVIEW → SHIP
```

- Định tuyến: ý tưởng mơ hồ → `interview-me`/`idea-refine`; chưa có spec → `spec-driven-development`; chưa có chuẩn chất lượng → `constraint-driven-development`; có spec → `planning-and-task-breakdown`; code → `incremental-implementation` (+ `test-driven-development`, `frontend-ui-engineering`, `api-and-interface-design`, `source-driven-development`, `doubt-driven-development`); lỗi → `debugging-and-error-recovery`; review → `code-review-and-quality` (+ `code-simplification`, `security-and-hardening`, `performance-optimization`); ship → `git-workflow-and-versioning`, `ci-cd-and-automation`, `observability-and-instrumentation`, `documentation-and-adrs`, `shipping-and-launch`.
- 6 hành vi bắt buộc: nêu giả định trước khi làm; gặp mâu thuẫn thì DỪNG và hỏi; phản biện khi thiết kế sai (không máy nói "vâng"); ép đơn giản; giữ đúng phạm vi (không dọn code ngoài task); verify bằng bằng chứng (test/build/runtime), không "chắc là đúng".
- 10 failure mode: giả định sai, lờ mơ hồ, bỏ qua mâu thuẫn, không nêu tradeoff, xu nịnh, over-engineer, sửa code ngoài phạm vi, xoá thứ không hiểu, code không spec, bỏ verify.

## 3. Graphify — biến repo thành đồ thị tri thức

- Pipeline: detect file → trích xuất AST (code, miễn phí, không cần API key) + trích xuất ngữ nghĩa bằng LLM/subagent cho docs/papers/images → build graph → community detection → god nodes → report.
- Output trong `graphify-out/`: `graph.json`, `GRAPH_REPORT.md`, `graph.html` (+ tuỳ chọn Obsidian/Neo4j/FalkorDB/SVG/GraphML/MCP).
- Truy vấn: `graphify query "<câu hỏi>"`, `graphify path A B`, `graphify explain Node`; cập nhật tăng dần `graphify update .` (AST-only).
- Nguyên tắc trung thực: không bịa cạnh (dùng AMBIGUOUS), luôn hiện chi phí token, không giấu cohesion score.
- Cần package Python `graphifyy` (`pip install graphifyy` / `uv tool install graphifyy`) mới chạy được.

## 4. OmniRoute — AI gateway (376 provider, 1 endpoint)

- Kiến trúc: Next.js route → CORS/Zod/auth/policy → `handleChatCore` → cache/rate-limit/combo routing → translate → executor → retry/backoff → stream.
- **Combo routing**: 20 chiến lược (priority, weighted, round-robin, p2c, cost-optimized, auto-combo 16 nhân tố, fusion, pipeline…).
- **3 tầng resilience** độc lập: provider circuit breaker (4 trạng thái), connection cooldown, model lockout — phân biệt rõ khi debug 401/403/429 vs 5xx.
- Nén prompt: RTK (output lệnh) + Caveman (văn xuôi) + stacked, giảm 15–95% token.
- MCP server 110 tool / 33 scope, A2A JSON-RPC 2.0, skills framework, memory, guardrails.
- 45 skill đã cài là **tài liệu CLI/API** (`cli-*` cho lệnh `omniroute`, `omni-*` cho REST endpoint) — chỉ dùng được sau khi cài `npm i -g omniroute`.

---

## Cách dùng trong DSH

DSH không có slash command; gọi bằng tool `skill` với đúng tên, hoặc chỉ cần nêu tên ("dùng ponytail", "review theo ponytail-review").

- Code thường: `ponytail` (mặc định nên bật cho task code).
- Trước khi merge: `code-review-and-quality` hoặc `ponytail-review`.
- Audit repo lớn: `ponytail-audit`.
- Việc mơ hồ: `interview-me` → `spec-driven-development`.
- Hỏi kiến trúc codebase: `graphify` (sau khi build graph).
- Dùng OmniRoute làm backend LLM: `cli-setup`/`omni-inference`/`omni-combos-routing`.

## Điều kiện & dọn dẹp

- `graphify` cần Python package `graphifyy`; `browser-testing-with-devtools` cần MCP chrome-devtools.
- 45 skill OmniRoute chỉ có nghĩa khi thực sự dùng OmniRoute; nếu thấy catalog dài, xoá `~/.dsh/skills/cli-*` và `omni-*`.
- Repo nguồn chiếm ~1 GB (`omniroute/docs/i18n` ~589 MB). Xoá `vendor/skills-src/omniroute/docs/i18n` nếu cần nhẹ; skill đã copy sang `~/.dsh` nên xoá cả `vendor/` cũng không mất skill.
