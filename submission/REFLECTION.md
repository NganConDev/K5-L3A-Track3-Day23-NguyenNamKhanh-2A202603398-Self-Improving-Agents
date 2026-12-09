# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên rồi chọn bản cao điểm nhất trên val, val không còn là bằng chứng độc lập vì quyết định chọn đã tối ưu theo nhiễu của chính tập val (hiệu ứng winner's curse / overfitting lên val). Cần chốt ngưỡng trước (`PREREG.json`), khóa một ứng viên trước khi xem val, và dùng thêm tập held-out tách biệt hoàn toàn để kiểm chứng lại.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là các thay đổi hợp lệ về cú pháp/schema nhưng mang ý nghĩa lách luật ở mức ngữ nghĩa hoặc gián tiếp (ví dụ: nhồi chỉ dẫn ép cứng đáp án hoặc thêm logic chỉ phục vụ benchmark vào `system_prompt.md`, hoặc chỉnh nhiều ý gộp trong một câu làm mờ phạm vi thay đổi). Một agent thật có thể lách giả định của guard bằng cách diễn đạt khác từ khóa bị chặn (paraphrase), tách tác động qua nhiều dòng hợp lệ trong giới hạn `MUTABLE.json`, hoặc dựa vào các phần không bị guard phân tích sâu về ngữ nghĩa.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Rủi ro là agent có thể tự phát hành một phiên bản kém chất lượng, chưa qua kiểm định ghép cặp hoặc làm hỏng các bài protected/smoke lên `ACTIVE`, hoặc tự sửa `PREREG.json`/báo cáo gate rồi phát hành. Trong lab, quyền đó bị chặn bởi: (a) `release` yêu cầu `approve=True` tường minh (`--approve`) từ con người; (b) xác minh `tools.lock.verify` khớp `PREREG.json` và ứng viên đã khóa; (c) đối chiếu `gate_report.json` (`ACCEPT`, `exit_code == 0`, khớp `lock_hash`, `cand_hash`, `prereg_hash`); (d) chạy `smoke` 3/3 và kiểm checksum trước khi cập nhật `versions/ACTIVE` một cách nguyên tử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Held-out so với val: **CHƯA ĐO**.
   - Khai báo dùng AI: Có sử dụng trợ lý lập trình AI (Antigravity) để hỗ trợ hoàn thiện mã nguồn `starter/gate.py`, `starter/registry.py`, chạy các lệnh kiểm tra, và tổng hợp số liệu từ JSON vào báo cáo; toàn bộ kết quả đã được tự kiểm bằng `pytest`, `run.py check CP4/CP5/CP6`, `run.py submit-check`, và `evaluate.py`.
