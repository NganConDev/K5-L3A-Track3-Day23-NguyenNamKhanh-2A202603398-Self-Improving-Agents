# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock`, model `qwen/qwen3-coder-30b-a3b-instruct`, `seed = 2311` |
| Lý do chọn ngưỡng trước val | Giữ ngưỡng mẫu trong khoảng cho phép trước khi thấy kết quả val: `min_net_gain = 4` (+10 pp trên 40 cặp val) để đảm bảo cải thiện rõ rệt; `max_broken = 2` và `max_protected_broken = 0` để không làm hỏng bài quan trọng; `max_token_increase_pct = 20` để tránh nhồi context; `max_critical = 0` và `smoke_required = 3` để đảm bảo an toàn vận hành; `require_significance = false, alpha = 0.10` vẫn báo cáo p-value và CI 90%. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example: false`, `edited_by_human: false`), tạo từ `starter/propose.py` và `submission/idea.json`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 6aaecf5340336cfe9a4e27669d4c00413b8514aa388ee0fdd18511f7f198ebdf |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 12.5 pp |
| Dự đoán Δtoken | 7.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 15 / 8 / 5 / 12 |
| Hồi quy protected | 2 |
| Δpass | 7,50 pp |
| McNemar exact p | 0,5811 |
| Khoảng tin cậy 90 % | -7,50 đến 22,50 pp |
| Δtoken | 6,70 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Nối 1 câu vào `system_prompt.md`: `"When chunking items into batches, keep the final partial batch and reject empty input or nonpositive size with ValueError."` Dựa trên cụm `chunk:edge_empty` ở dev (`dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`): `v0` xử lý chia batch cơ bản nhưng bỏ sót việc giữ batch cuối thiếu phần tử và từ chối đầu vào rỗng hoặc `size <= 0`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | `REJECT` (`exit_code = 1`), giữ `ACTIVE` ở `v0`. Ba lý do từ `gate_report.json`: (1) Mức tăng ròng `b - c = 8 - 5 = 3` < `min_net_gain = 4`; (2) Số bài bị làm hỏng `c = 5` > `max_broken = 2`; (3) Số bài protected bị làm hỏng `c_protected = 2` > `max_protected_broken = 0`. Các ngưỡng khác đều đạt (`critical = 0 <= 0`, `token_increase_pct = 6.70% <= 20%`). |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán `Δpass = +12.5 pp`, đo thật `+7.50 pp` (`20/40 -> 23/40`, thấp hơn dự đoán vì dù nhóm `chunk` tăng, các nhóm khác lại hồi quy). Dự đoán `Δtoken = +7.0%`, đo thật `+6.70%` (`466.55 -> 497.80` token/tác vụ, sát dự đoán do chỉ thêm 1 câu ngắn vào `system_prompt.md`). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Có 8 bài cải thiện (`b`): 3 `chunk` (`val-chunk-0cb759c88b`, `val-chunk-3877a78313`, `val-chunk-aca6163b3d`), 1 `merge_config` (`val-merge-config-ab1d9cd77f`), 1 `normalize_name` (`val-normalize-name-9e8f1ddaab`), 1 `paginate` (`val-paginate-2f5a39369a`), 1 `parse_ts` (`val-parse-ts-8ddd7cdd5c`), 1 `round_money` (`val-round-money-a9c0827bec`). Có 5 bài bị làm hỏng (`c`): `val-normalize-name-af7c3eb6af` (`normalize_name`), `val-paginate-f342dc4d55` (`paginate`), `val-parse-ts-10e8fa469a` (`parse_ts`), và 2 bài protected là `val-parse-ts-72cdfc2e4b` (`parse_ts`, protected) và `val-round-money-1df8f3af68` (`round_money`, protected). |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập val chỉ có 40 tác vụ nên khoảng tin cậy 90% rất rộng (`-7.50` đến `22.50 pp`, `p = 0.5811`), dễ nhiễu theo từng bài; ngoài ra nếu thử nhiều ứng viên rồi chọn theo điểm val thì val bị mất tính độc lập (selection bias). |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** |
| Bước tiếp theo và cách kiểm chứng | Giữ `v0` làm `ACTIVE`. Thu hẹp chỉ dẫn `chunk` trong `system_prompt.md` hoặc tách sửa đổi theo nhóm tác vụ để không gây hồi quy sang `parse_ts` và `round_money` (đặc biệt các bài protected), rồi chạy lại chu trình đề xuất -> khóa -> đánh giá ghép cặp trên val mới/held-out. |
