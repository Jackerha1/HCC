# Đối chiếu ba văn bản thử với bản ký (16/12/2026)

Người đọc: AI (Claude), đọc ảnh cắt từ bản ký, không phải người. OCR (Vision của macOS, chạy trên máy) chỉ để định vị và lọc; chữ ghi ở cột "Bản ký" là chữ đọc từ ảnh. Bản ký không trở thành nguồn chữ: chỗ nào nguồn chữ sai thì thêm một dòng **chờ duyệt** vào `corrections.csv`, người am hiểu pháp luật duyệt ở phase 4.

Giới hạn: ảnh quét mờ có thể làm sót dấu thanh; không có chỗ nào phải ghi "không đọc chắc" trong lần đọc này. Phụ lục của Thông tư 108 không có bản ký (bản PDF ghi "không kèm phụ lục") nên không đối chiếu được.

Công cụ (chỉ đọc, chạy trên máy): `HCC/HCC/scripts/signed-scan/` — `ocr.js` (nhận dạng), `montage.js` (cắt dải ảnh), `digits.py` (so mọi con số của cây với OCR), `locate.py` (định vị các dòng của bảng lệch hai nguồn trên bản ký). Lệnh chạy ghi ở đầu mỗi script.

## 1. Nghị định 238/2026/NĐ-CP (bản ký 14 trang, nguồn chữ là file `.doc` của vbpl)

Đọc toàn văn 14 trên 14 trang (mỗi trang cắt hai nửa, so từng đoạn với chữ của file `.doc`). Máy so thêm 388 con số từ Điều 1 đến hết Điều 21: 2 chỗ OCR đọc sót ("1a" ở trang 2, "8a" ở trang 7), ảnh cho thấy khớp file (`238/so-lieu.json`).

| # | Vị trí | Trang | Nguồn chữ (.doc) | Bản ký đọc từ ảnh | Khớp với | Xử lý |
|---|---|---|---|---|---|---|
| 1 | `D21.P1`/`D21.P2` | 14 | Câu "Trường hợp hành vi… trong lĩnh vực giao thông đường bộ" bị ngắt thành hai đoạn | Một đoạn liền: "…trong lĩnh vực giao thông đường bộ xảy ra và kết thúc trước ngày…" | Bản ký khác file | Dòng `join_next` chờ duyệt, trang 14 |
| 2 | `D19.K6` | 13 | `cụm từ", xe vận tải nội bộ"` (thiếu dấu cách trước ngoặc) | `cụm từ ", xe vận tải nội bộ"` | Bản ký khác file | Dòng `replace` chờ duyệt, trang 13 |
| 3 | `D19.K7` | 13 | `cụm từ", điểm l"` | `cụm từ ", điểm l"` | Bản ký khác file | Dòng `replace` chờ duyệt, trang 13 |
| 4 | `D19.K8` | 13 | `cụm từ"; khoản 9a"` | `cụm từ "; khoản 9a"` | Bản ký khác file | Dòng `replace` chờ duyệt, trang 13 |
| 5 | `D8.K3.Q1` | 4 | Khối "c) Điều khiển xe ô tô kinh doanh vận tải…" không có dấu mở ngoặc | Cũng không có dấu mở ngoặc | File chép đúng bản ký | Không đính chính (hệ thống không tự thêm chữ); giữ cảnh báo kiểm 11 |

Ghi chú: ở dòng 2–4, OCR cũng bỏ mất dấu cách; kết luận dựa trên ảnh phóng to (`238/dau-cach-truoc-ngoac.png`), khoảng hở trước dấu ngoặc ở K6, K7, K8 rộng bằng ở K1 và K5 (nơi file có dấu cách). Bản ký dùng ngoặc thẳng `"…"` như file. Chữ ký: "TM. CHÍNH PHỦ / KT. THỦ TƯỚNG / PHÓ THỦ TƯỚNG / Phạm Gia Túc", khớp file. Ảnh: `238/cho-chinh.png`.

## 2. Nghị định 168/2024/NĐ-CP (bản ký 111 trang, nguồn chữ là file cũ `168_2024_ND-CP_619502.docx`)

### 2a. Con số

`digits.py` so 2.444 con số của cây (từ Điều 1 đến hết Điều 55) với OCR bản ký, sau khi bỏ nhiễu chắc chắn (dấu của ThuVienPhapLuat ở lề, số trang, chữ cái điểm "l" bị đọc thành "1", "vi" bị đọc thành "v1", "cm³"). Còn 30 chỗ lệch; xem ảnh cả 30 (`168/so-lieu-1.png` … `so-lieu-5.png`): **30 trên 30 khớp file**, đều là lỗi nhận dạng (con dấu, nét mờ, "a)" đọc thành "8)", dòng bị nhòe). Kết quả từng chỗ: `168/so-lieu-doc-anh.json`.

71 chỗ của lần chạy sáng 16/12 (`digit-diffs.json`) đều có kết luận (`168/71-cho-so-cu-ket-luan.json`): 27 chỗ chữ cái "l" đọc thành "1"; 8 chỗ tiêu đề "Mục N" (script cũ không lấy tiêu đề Mục ở phía file); 5 chỗ số trang; 2 chỗ "v1"; 29 chỗ còn lại nằm trong 30 chỗ đã xem ảnh, khớp file.

### 2b. 33 chỗ lệch giữa file cũ và bản vbpl

Đọc ảnh sáng 16/12 (ảnh `evidence-261216-168-doi-chieu-ban-ky/to-1.png` … `to-6.png`); bảng lệch của `apps.legal` hôm nay ra đúng 33 dòng ở 16 điều như lần khảo sát.

| # | Điều | Trang bản ký | Nguồn chữ (file cũ) | Nguồn so (vbpl) | Bản ký đọc từ ảnh | Khớp với |
|---|---|---|---|---|---|---|
| 1 | 6 | 10 | để | đã | để | nguồn chữ |
| 2 | 8 | 25 | tiền | liền | tiền | nguồn chữ |
| 3 | 12 | 32 | hè. | hè, | hè. | nguồn chữ |
| 4 | 12 | 33 | lái | lát | lái | nguồn chữ |
| 5 | 13 | 33 | tự | tư | tự | nguồn chữ |
| 6 | 13 | 33 | đ | d | đ | nguồn chữ |
| 7 | 13 | 34 | lắp | lấp | lắp | nguồn chữ |
| 8 | 13 | 35 | hãm | hàm | hãm | nguồn chữ |
| 9 | 13 | 36 | ngân | ngàn | ngân | nguồn chữ |
| 10 | 13 | 36 | không | không: | không (không có dấu hai chấm) | nguồn chữ |
| 11 | 14 | 38 | tại | lại | tại | nguồn chữ |
| 12 | 16 | 41 | d) | đ) | d) | nguồn chữ |
| 13 | 16 | 41 | ngân | ngán | ngân | nguồn chữ |
| 14 | 18 | 44 | xi-lanh | xi- lanh | xi-lanh (ngắt dòng sau «xi-») | nguồn chữ |
| 15 | 20 | 46 | tự, | trị, | tự, | nguồn chữ |
| 16 | 20 | 49 | doạ, | dọa, | doạ, | nguồn chữ |
| 17 | 21 | 53 | khóa | khoá | khoá | nguồn so (vbpl) |
| 18 | 21 | 53 | khóa | khoá | khoá | nguồn so (vbpl) |
| 19 | 21 | 53 | công-ten-nơ | công-ten- nơ | công-ten-nơ (ngắt dòng sau «ten-») | nguồn chữ |
| 20 | 32 | 73 | có). | có), | có). | nguồn chữ |
| 21 | 34 | 77 | khổ | khép | khổ | nguồn chữ |
| 22 | 39 | 82 | xe; | xe: | xe; | nguồn chữ |
| 23 | 39 | 83 | khoá | khóa | khoá | nguồn chữ |
| 24 | 39 | 84 | hình | tỉnh | hình | nguồn chữ |
| 25 | 39 | 84 | điều | điều, | điều (không có dấu phẩy) | nguồn chữ |
| 26 | 39 | 85 | d) | đ) | d) | nguồn chữ |
| 27 | 40 | 86 | d) | đ) | d) | nguồn chữ |
| 28 | 40 | 86 | e) | c) | e) | nguồn chữ |
| 29 | 47 | 99 | Ứng | ứng | Ứng | nguồn chữ |
| 30 | 47 | 100 | tầng, | tầng | tầng, | nguồn chữ |
| 31 | 47 | 100 | thuật, | thuật | thuật, | nguồn chữ |
| 32 | 48 | 102 | có | cỏ | có | nguồn chữ |
| 33 | 55 | 111 | Trung | trung | trung | nguồn so (vbpl) |

Ba chỗ bản ký theo vbpl (#17, #18 "khoá" ở điểm b khoản 10 Điều 21; #33 "trung ương" ở Điều 55) đã có ba dòng chờ duyệt trong `HCC-BE/tests/data/legal/168_2024_ND-CP/corrections.csv`.

## 3. Thông tư 108/2026/TT-BCA, phần thân (bản ký 38 trang, nguồn chữ là bản vbpl)

### 3a. 16 dòng lệch ở 11 điều giữa bản vbpl và bản xuất cũ

| # | Vị trí | Trang | Nguồn chữ (vbpl) | Nguồn so (bản cũ) | Bản ký đọc từ ảnh | Khớp với |
|---|---|---|---|---|---|---|
| 1 | `D10.K3.P1` | 9 | này. | này; | "…ban hành kèm theo Thông tư này." (dấu chấm) | nguồn chữ |
| 2 | `D18.K3` | 15 | các | ∅ | "tại các Điều 21, 22, 23, 24" | nguồn chữ |
| 3 | `D19.K2.a.P2` | 16 | ∅ | các | "tại khoản 1, 2, 3 Điều 4" (không có "các") | nguồn chữ |
| 4 | `D19.K3` | 16 | pháp luật về | ∅ | "vi phạm pháp luật về trật tự" | nguồn chữ |
| 5 | `D20.K1` | 17 | ∅ | các | "tại khoản 2, 3, 4 Điều 21" (không có "các") | nguồn chữ |
| 6 | `D20.K2` | 17 | pháp luật về | ∅ | "người vi phạm pháp luật về trật tự" | nguồn chữ |
| 7 | `D21.K1.đ` | 17 | trong | ∅ | "không có trong bảng kê" | nguồn chữ |
| 8 | `D21.K1.đ` | 17 | pháp luật về | ∅ | "người vi phạm pháp luật về trật tự" | nguồn chữ |
| 9 | `D22.K1.c` | 19 | pháp luật về | ∅ | "vi phạm pháp luật về trật tự" | nguồn chữ |
| 10 | `D25.K2.a` | 24 | ∅ | các | "tại khoản 2, 3, 4 Điều 21" (không có "các") | nguồn chữ |
| 11 | `D29.K1.b.P1` | 26 | trắng | trang | "nền trắng" | nguồn chữ |
| 12 | `D32.K1.b` | 30 | ∅ | của | "tại Điều 36, Điều 37 Thông tư này" (không có "của") | nguồn chữ |
| 13 | `D37.K1.đ` | 34 | hằng | hàng | "Định kỳ hằng tháng" | nguồn chữ |
| 14 | `D41.K6` | 37 | C, mẫu số 01, 02, 03 mục D | C | "mục A, C, mẫu số 01, 02, 03 mục D Phụ lục IV" | nguồn chữ |
| 15 | `D41.K6` | 37 | C, mẫu số 01, 02, 03 mục D | C | "mục A, C, mẫu số 01, 02, 03 mục D Phụ lục V" | nguồn chữ |
| 16 | `D41.K6` | 37 | C, mẫu số 01, 02, 03 mục D | C | "mục A, C, mẫu số 01, 02, 03 mục D Phụ lục VI" | nguồn chữ |

11 trên 11 điều có ảnh (`108/16-cho-1.png` … `16-cho-3.png`; dòng #1 cắt lại ở `16-cho-1-cat-lai.png`). Bản ký theo nguồn chữ ở cả 16 dòng: không cần dòng đính chính nào.

### 3b. Con số

`digits.py` so 573 con số của phần thân với OCR: 7 chỗ lệch, xem ảnh cả 7 (`108/so-lieu-1.png`, `so-lieu-2.png`): khớp file; lệch do OCR đọc "C1E", "D1E" thành "CIE", "DIE", "Phụ lục I" thành "1", và gộp "1, 2" thành "1,2".

## Tổng kết

| Văn bản | Đã đọc | Nguồn chữ sai so với bản ký | Dòng chờ duyệt |
|---|---|---|---|
| Nghị định 238 | 14/14 trang; 388 con số | 4 chỗ (ngắt đoạn Điều 21; thiếu dấu cách trước ngoặc ở D19.K6, K7, K8) | 4 (`238_2026_ND-CP/corrections.csv`) |
| Nghị định 168 | 30/30 chỗ con số (71/71 chỗ cũ có kết luận); 33/33 chỗ lệch hai nguồn | 3 chỗ | 3 (`168_2024_ND-CP/corrections.csv`) |
| Thông tư 108, phần thân | 16 dòng ở 11/11 điều; 7/7 chỗ con số | 0 | 0 |
