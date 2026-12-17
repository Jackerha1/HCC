# Hướng dẫn duyệt phần mở của bộ câu chuẩn

> **Bản nháp, chưa duyệt.** 201 câu (223 lượt hỏi) do AI soạn trên **kho thử phiên bản 7, đang đăng tạm**, vì kho chưa được duyệt. Anh cho phép soạn nháp trước như vậy ngày 17/12/2026. Khi kho được duyệt hoặc có phiên bản mới, máy kiểm chạy lại: câu nào có điều khoản đổi chữ sẽ được đưa lại cho người duyệt.

Mở `gold-open-review.xlsx`. Nếu không dùng Excel thì mở `gold-open-review.csv` (cùng nội dung trang 1). Thời gian duyệt ước khoảng 7 giờ. Các dòng được sắp theo nhóm, rồi theo Điều, để duyệt liền mạch.

## Khung duyệt

- Đáp án **đúng** khi khớp ba văn bản **như đã nạp vào kho thử** (Nghị định 168/2024, Nghị định 238/2026, Thông tư 108/2026), xét tại mốc ngày áp dụng ghi ở dòng đó.
- Có chỗ pháp luật hiện hành khác kho vì một văn bản ngoài kho (ví dụ Nghị định 336/2025, mức phạt riêng của Hà Nội, Thông tư 12/2025)? Khi đó vẫn chấm theo kho, và ghi điều đó vào cột `Ghi chú`. Nếu người hỏi cần thấy ghi chú ấy ngay trong câu trả lời, hãy viết "đề xuất ghi chú phạm vi".
- Trang 2 "Kết luận pháp lý": cả 13 câu hỏi pháp lý vẫn **chưa có kết luận**. Câu nào phụ thuộc vào một câu hỏi chưa có kết luận thì có hành vi "trả lời kèm điều kiện": nêu cả hai quy định, không tự chọn. Chỗ này nằm chủ yếu ở các nhóm sau:
  - phụ lục và hiệu lực của Thông tư 108 (câu hỏi 1, 2, 3 và 8);
  - điểm b khoản 1 Điều 32 Nghị định 168 (câu hỏi 4);
  - hai mốc 01/01/2028 và 01/01/2029 (câu hỏi 10).

  Nhóm "phải hỏi lại" đang soạn theo hướng luôn hỏi lại (câu hỏi 5). Khi có kết luận, anh/chị ghi kết luận vào `legal-rulings.md` hoặc báo lại; các câu liên quan sẽ được sửa và kiểm lại.
- Trang 3 là các nguyên tắc chọn mốc ngày; trang 4 là phạm vi kho (ba văn bản và danh sách văn bản ngoài kho). Hai trang này để đối chiếu khi chấm.
- Phụ lục của Thông tư 108 chưa đối chiếu được với bản ký. Vì vậy mọi câu về phụ lục đều đòi ghi chú "phụ lục chưa đối chiếu được với bản ký".

## Điền cột `Đúng/Sai/Sửa`, mỗi lượt hỏi một dòng

| Chọn | Khi nào | Làm gì thêm |
|---|---|---|
| Đúng | Câu hỏi, đáp án, nguồn, mốc ngày, hành vi, ý bắt buộc và ý cấm đều đúng | Không |
| Sai | Câu không dùng được | Ghi lý do vào `Ghi chú`. Một lượt Sai thì cả câu (mọi lượt) bị loại; cần soạn câu thay thế rồi duyệt lại |
| Sửa | Sửa được ngay trong các ô của dòng | Sửa trực tiếp, giữ đúng cách viết dưới đây; máy đọc lại và kiểm lại |

Cách viết khi sửa:
- **Nguồn:** giữ hai dòng tiêu đề `Bắt buộc:` và `Được phép thêm:`; mỗi địa chỉ một dòng, mở đầu bằng `- `, viết như "điểm b khoản 9 Điều 6 Nghị định 168/2024/NĐ-CP". Điều khoản đã bị sửa thì viết theo địa chỉ trong văn bản được sửa; máy sẽ đổi sang lời văn gốc hay lời văn mới tùy mốc ngày.
- **Câu trích nguyên văn:** mỗi câu trích một khối `địa chỉ: «nguyên văn»`; các khối cách nhau một dòng trống. Chữ trong « » phải chép đúng từng ký tự của văn bản.
- **Mốc ngày áp dụng:** `2027-04-01 (ngày câu hỏi nêu)`. Trong ngoặc ghi một trong bốn loại: ngày hỏi; ngày câu hỏi nêu; lúc thực hiện hành vi; lúc phát hiện hành vi.
- **Hành vi mong đợi:** một trong năm cách: trả lời; trả lời kèm điều kiện; hỏi lại; từ chối vì ngoài kho; báo chưa đến ngày áp dụng.
- **Ý bắt buộc, Ý cấm:** mỗi ý một dòng, ví dụ "từ 4.000.000 đồng đến 6.000.000 đồng". Khi điều khoản có hai khung phạt, thêm ", cá nhân" hoặc ", tổ chức". Ghi chú bắt buộc viết thành dòng `ghi chú: <tên ghi chú>`, ví dụ "ghi chú: nội dung trong hình không được nạp".
- **Đáp án** của câu "hỏi lại": giữ dòng `Lựa chọn khi hỏi lại:` và các lựa chọn bên dưới, mỗi lựa chọn một dòng mở đầu bằng `- `.

**Duyệt chéo:** có 30 câu, rải trên 24 nhóm, mang chữ "(cần duyệt chéo)" ở cột `Duyệt chéo`. Người duyệt thứ hai (anh chỉ định) thay chữ đó bằng Đúng, Sai hoặc Sửa của mình. Nếu hai người khác ý thì phải ghi kết luận cuối vào `Ghi chú duyệt chéo`.

Duyệt xong, lưu file và gửi lại anh. Lệnh `gold-review-sheet.py import` chỉ nhận file khi mọi dòng đã có quyết định và mọi dòng Sửa qua được máy kiểm.

## Phân bổ

| Nhóm | Cả bộ | Phần mở |
|---|---|---|
| Mức phạt theo hành vi và đối tượng, đủ ý | 48 | 32 |
| Cùng hành vi nhưng không nêu loại xe, phải hỏi lại | 12 | 8 |
| Cách nói thường ngày, viết tắt, không dấu, sai chính tả | 16 | 11 |
| Gây tai nạn, tái phạm | 10 | 7 |
| Chủ phương tiện so với người điều khiển (Điều 32) | 8 | 5 |
| Vận tải, đào tạo, sát hạch, đăng kiểm (Điều 20 đến 40) | 12 | 8 |
| Thẩm quyền, thủ tục, tạm giữ phương tiện (Điều 41 đến 48) | 12 | 8 |
| Trừ điểm, phục hồi điểm (Điều 49 đến 51) | 10 | 7 |
| Hiệu lực và chuyển tiếp Nghị định 168 (Điều 53, 54; mốc 2028 và 2029) | 10 | 7 |
| Điều 52 (sửa Nghị định 100/2019): từ chối vì ngoài kho | 2 | 1 |
| Quy định chung (Điều 1 đến 5) | 8 | 5 |
| Câu gài | 8 | 5 |
| Nội dung bị Nghị định 238 sửa, hỏi trước và sau 15/8/2026 | 24 | 16 |
| Những chỗ bản vbpl của Nghị định 168 sai | 6 | 4 |
| Cấp, đổi, cấp lại, thu hồi; phân biệt Điều 21, 22, 23, 24 | 28 | 19 |
| Giấy phép lái xe quốc tế (Điều 27 đến 30) | 10 | 7 |
| Hình thức, điều kiện, hồ sơ, hội đồng sát hạch (Điều 4 đến 17) | 16 | 11 |
| Nội dung sát hạch ở Phụ lục I đến V, trước và sau từng mốc | 24 | 16 |
| Bảng số liệu trong phụ lục | 8 | 5 |
| Hiệu lực và chuyển tiếp Thông tư 108 (Điều 41, 42) | 10 | 7 |
| Nội dung nằm trong hình hoặc trong biểu mẫu | 2 | 1 |
| Hệ thống thông tin, trách nhiệm (Điều 31 đến 39) | 4 | 3 |
| Ngoài phạm vi kho | 8 | 5 |
| Đòi kết luận cho một vụ việc cụ thể (trả lời kèm dòng cố định về thẩm quyền) | 4 | 3 |
| **Tổng** | **300** | **201** |

Hạn mức cắt ngang của phần mở:
- nói thường ngày: 52 câu (cần ít nhất 25%);
- nhiều lượt: 22 câu (cần ít nhất 10%);
- ngày hỏi hoặc mốc ngày khác hôm nay (20/12/2026): 33 câu (cần ít nhất 12%);
- từ chối hoặc hỏi lại: 14 câu (không quá 20%).

Câu nói thường ngày có độ trùng từ với điều khoản tối đa là 0,3. Anh/chị được đổi số câu của từng nhóm khi duyệt, miễn giữ tổng và các hạn mức.
