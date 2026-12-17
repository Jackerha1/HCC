# Hướng dẫn duyệt phần mở của bộ câu chuẩn

> **Đã duyệt bởi AI, chưa có người am hiểu pháp luật xác nhận.** 201 câu (225 lượt hỏi). Ngày 17/12/2026 anh giao AI (Claude) duyệt hồ sơ kho thử và bộ câu chuẩn. AI đã duyệt cả hai, ghi tên "Claude (AI)" trong `gold-open-approved.json`, trên kho thử phiên bản 13. Máy kiểm chạy lại không lỗi trên phiên bản 15. Trước khi dùng cho kho thật, người am hiểu pháp luật cần duyệt lại theo hướng dẫn dưới đây. Phiếu AI đã điền nằm ở `gold-open-reviewed.xlsx`.

Mở `gold-open-review.xlsx`. Nếu không dùng Excel thì mở `gold-open-review.csv` (cùng nội dung trang 1). Thời gian duyệt ước khoảng 7 giờ. Các dòng được sắp theo nhóm, rồi theo Điều, để duyệt liền mạch.

## Khung duyệt

- Đáp án **đúng** khi khớp ba văn bản **như đã nạp vào kho thử** (Nghị định 168/2024, Nghị định 238/2026, Thông tư 108/2026), xét tại mốc ngày áp dụng ghi ở dòng đó.
- Có chỗ pháp luật hiện hành khác kho vì một văn bản ngoài kho (ví dụ Nghị định 336/2025, mức phạt riêng của Hà Nội, Thông tư 12/2025)? Khi đó vẫn chấm theo kho, và ghi điều đó vào cột `Ghi chú`. Nếu người hỏi cần thấy ghi chú ấy ngay trong câu trả lời, hãy viết "đề xuất ghi chú phạm vi".
- Trang 2 "Kết luận pháp lý": ngày 17/12/2026, theo yêu cầu của anh, **AI (Claude) đã kết luận cả 13 câu hỏi pháp lý**. Đây chưa phải kết luận của người am hiểu pháp luật. Căn cứ của từng câu nằm trong `legal-sources/legal-rulings.md`. Xin anh/chị đọc trang này trước. Kết luận nào anh/chị không đồng ý thì ghi vào `Ghi chú` của dòng liên quan và báo lại; các câu phụ thuộc vào kết luận đó sẽ được sửa và kiểm lại. Các câu đã soạn theo các kết luận này:
  - Từ 01/7/2026 đến hết 28/02/2027, sát hạch theo Thông tư 12/2025 (ngoài kho). Câu hỏi về nội dung sát hạch của Thông tư 108 trong khoảng này có hành vi "báo chưa đến ngày áp dụng"; các câu muốn hỏi nội dung thì đặt mốc từ 01/3/2027 (kết luận 1, 2).
  - Phần thi thực hành hạng A1, A từ 01/3/2027 đến hết 2027 chỉ gồm bài số 1; bài số 2 từ 01/01/2028 (kết luận 3).
  - Điểm b khoản 1 Điều 32 Nghị định 168 vẫn "trả lời kèm điều kiện", vì ngày áp dụng nằm ở văn bản ngoài kho (kết luận 4).
  - Mốc 01/01/2028 chỉ hoãn một phần nút: trước mốc này là "trả lời kèm điều kiện" (phần đã áp dụng cộng mốc của phần bị hoãn). Mốc 01/01/2029 hoãn cả nút: trước mốc này là "báo chưa đến ngày áp dụng"; từ 2029 là "trả lời kèm điều kiện" (kết luận 10, bổ sung 17/12/2026).
  - Câu thiếu đối tượng thì hỏi lại khi mức phạt khác nhau theo loại xe hoặc đối tượng (kết luận 5).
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

**Duyệt chéo:** có 30 câu (34 lượt), rải trên 24 nhóm. Theo yêu cầu của anh, lần này AI (Claude) đã duyệt chéo thay người duyệt thứ hai. Cách làm: đọc lại chữ của từng nút nguồn, không dựa vào bản nháp. Kết quả nằm ở cột `Duyệt chéo` và `Ghi chú duyệt chéo`: 29 lượt Đúng, 5 lượt Sửa (MO-047, MO-076, MO-156, MO-190, MO-192). Năm chỗ Sửa **đã được sửa sẵn trong file này**; ghi chú nói rõ đã sửa gì. Xin anh/chị xem kỹ năm dòng đó.
- Vì người soạn nháp và người duyệt chéo đều là AI, phần duyệt chéo này không độc lập như hai người khác nhau. Anh/chị vẫn chấm `Đúng/Sai/Sửa` cho mọi dòng, kể cả 30 câu này.
- Nếu anh/chị khác ý với AI ở một dòng duyệt chéo, chỉ cần ghi lý do vào `Ghi chú`; kết luận của anh/chị là kết luận cuối.
- Ngoài 30 câu, AI còn soát máy cả 201 câu để tìm hình thức phạt bổ sung, trừ điểm và biện pháp khắc phục bị bỏ sót, và sửa thêm 3 câu: MO-070, MO-107, MO-108.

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
- ngày hỏi hoặc mốc ngày khác hôm nay (20/12/2026): 37 câu (cần ít nhất 12%);
- từ chối hoặc hỏi lại: 14 câu (không quá 20%).

Câu nói thường ngày có độ trùng từ với điều khoản tối đa là 0,3. Anh/chị được đổi số câu của từng nhóm khi duyệt, miễn giữ tổng và các hạn mức.
