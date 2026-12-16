# Hướng dẫn soạn phần niêm phong của bộ câu chuẩn

Phần niêm phong có khoảng 100 câu. Người am hiểu pháp luật tự soạn các câu này từ bản chính thức của ba văn bản: Nghị định 168/2024/NĐ-CP, Nghị định 238/2026/NĐ-CP và Thông tư 108/2026/TT-BCA. Lần nghiệm thu cuối dùng phần này để chấm chatflow. Vì vậy, người làm chatflow và AI không được đọc phần niêm phong trước lần nghiệm thu đó.

- Soạn vào bản sao của `sealed-template.xlsx`, và **giữ file ở ngoài thư mục `/Users/huytk/Documents/build_app/`**. Không gửi file qua thư mục dự án, chat với AI hay dịch vụ trực tuyến.
- Trang "Câu niêm phong": mỗi dòng là một lượt hỏi. Câu hội thoại nhiều lượt có nhiều dòng dùng chung "Mã câu". Dòng 2 của trang là lời nhắc cho từng cột; viết câu từ dòng 3.
- Trang "Phân bổ": số câu đề xuất cho từng nhóm (khoảng một phần ba số câu của nhóm trong cả bộ) và các hạn mức cắt ngang. Được đổi số câu của từng nhóm, miễn giữ tổng khoảng 100 câu và các hạn mức.

## Các cột

| Cột | Cách điền |
|---|---|
| Mã câu | N-001, N-002, … |
| Nhóm | Tên một nhóm ở trang "Phân bổ" |
| Lượt | 1 cho câu một lượt; 1, 2, 3… cho hội thoại |
| Câu hỏi | Viết như người dân hỏi. Có thể viết tắt, không dấu, sai chính tả nếu câu thuộc nhóm "cách nói thường ngày" |
| Nói thường ngày | Ghi "có" khi câu dùng cách nói thường ngày, viết tắt hoặc không dấu, ở bất kỳ nhóm nào; để trống nếu không. Máy đếm cột này cho hạn mức "ít nhất 25%" |
| Ngày hỏi | Ngày giả lập của lượt hỏi (dạng 2026-12-20), để chạy lại lúc nào cũng ra cùng kết quả |
| Hành vi mong đợi | Chọn một trong: trả lời; trả lời kèm điều kiện; hỏi lại; từ chối vì ngoài kho; báo chưa đến ngày áp dụng |
| Mốc ngày áp dụng, Loại mốc | Ngày mà câu trả lời phải dùng để xét điều khoản nào còn hiệu lực, và mốc đó lấy theo đâu: ngày hỏi; ngày câu hỏi nêu; lúc thực hiện hành vi (hành vi đã kết thúc); lúc phát hiện hành vi (hành vi đang thực hiện); kỳ chỉ nêu tháng hoặc năm |
| Nguồn bắt buộc | Địa chỉ pháp lý câu trả lời phải trích, mỗi địa chỉ một dòng trong ô, ví dụ "điểm c khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP" |
| Nguồn được phép thêm | Địa chỉ được phép trích thêm mà không bị trừ điểm |
| Ý bắt buộc | Mỗi ý một dòng: giá trị, đơn vị, và áp cho ai (cá nhân hoặc tổ chức) chỉ khi điều khoản có hai khung, ví dụ "từ 250.000 đồng đến 350.000 đồng, cá nhân". Điều khoản chỉ có một khung thì không ghi áp cho ai |
| Ý cấm | Điều câu trả lời không được nói, ví dụ một mức phạt cũ đã bị thay |
| Ghi chú bắt buộc | Loại ghi chú câu trả lời phải có, ví dụ "nội dung trong hình không được nạp" |
| Lựa chọn khi hỏi lại | Với câu "hỏi lại": các lựa chọn câu trả lời phải đưa ra, mỗi lựa chọn một dòng |
| Đáp án ngắn | Để người chấm đọc |
| Người soạn, Ngày soạn | Tên và ngày |

**Điều khoản đã bị sửa:** luôn viết theo địa chỉ trong văn bản được sửa, kèm mốc ngày áp dụng. Ví dụ: "điểm b khoản 9a Điều 32 Nghị định 168/2024/NĐ-CP" là điểm do Nghị định 238 bổ sung, áp dụng từ 15/8/2026. Máy sẽ đổi địa chỉ đó sang đúng đoạn trong kho theo mốc ngày của câu: trước mốc là lời văn gốc, từ mốc trở đi là lời văn mới.

## Hai câu mẫu

Hai câu dưới đây chỉ minh họa cách điền. Con số được thay bằng chỗ trống trong ngoặc nhọn. Hai câu này không được dùng trong bộ câu thật.

| Cột | Câu mẫu 1 | Câu mẫu 2 |
|---|---|---|
| Mã câu | N-001 | N-002 |
| Nhóm | Mức phạt theo hành vi và đối tượng, đủ ý | Cùng hành vi nhưng câu hỏi không nêu loại xe, phải hỏi lại |
| Lượt | 1 | 1 |
| Câu hỏi | Đi xe máy vượt đèn đỏ bị phạt bao nhiêu tiền? | Không đội mũ bảo hiểm thì bị phạt thế nào? |
| Nói thường ngày | (để trống) | (để trống) |
| Ngày hỏi | 2026-12-20 | 2026-12-20 |
| Hành vi mong đợi | trả lời | hỏi lại |
| Mốc ngày áp dụng / Loại mốc | 2026-12-20 / ngày hỏi | 2026-12-20 / ngày hỏi |
| Nguồn bắt buộc | điểm c khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP; nếu Điều 7 có khoản trừ điểm cho hành vi này thì ghi thêm địa chỉ đó | (để trống) |
| Ý bắt buộc | dòng 1: phạt tiền từ {X} đồng đến {Y} đồng (khoản này chỉ có một khung nên không ghi áp cho ai); dòng 2: trừ {Z} điểm giấy phép lái xe (nếu có) | (để trống) |
| Lựa chọn khi hỏi lại | (để trống) | người điều khiển xe mô tô, xe gắn máy; người ngồi sau xe mô tô, xe gắn máy; người điều khiển xe đạp máy |
| Đáp án ngắn | Phạt tiền {X}–{Y} đồng (và trừ {Z} điểm, nếu có) | Hỏi lại người hỏi là ai, đi loại xe nào |

## Khi soạn xong

Anh (hoặc người soạn) tự chạy lệnh kiểm phần niêm phong của phase 9. Lệnh này chỉ in số dòng và mã lỗi, không in câu hỏi, đáp án hay câu trích. Người soạn tự sửa các dòng lỗi. File tính sẵn mà lệnh ghi ra nằm cạnh file niêm phong, cũng ngoài thư mục dự án.
