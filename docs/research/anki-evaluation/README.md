# FSRS-EV-01: FSRS và SM-2 dự đoán trí nhớ người thật tốt đến đâu?

Đánh giá trên lịch sử ôn thật của 70 người dùng Anki: 20 người để chọn cấu hình, 50 người khác để báo cáo kết quả.

## Trả lời ngắn

**1. FSRS-6 mặc định có dự đoán tốt hơn SM-2 của app không?** Có, tốt hơn trên mẫu này, nhưng mức chênh nhỏ khi SM-2 được quy đổi theo cách có lợi nhất cho nó. Log loss 0,397 so với 0,418, chênh −0,021 (khoảng tin cậy 95%: −0,041 đến −0,002), tốt hơn ở 66% số người. So với SM-2 đúng như app đang tính, không hiệu chỉnh, chênh lệch lớn hơn nhiều: −0,078 (−0,108 đến −0,051), tốt hơn ở 84% số người.

**2. Tham số riêng có tốt hơn bộ mặc định không, và cần bao nhiêu lượt ôn?** Khi học từ toàn bộ phần học (1.628 đến 62.183 lượt được chấm mỗi người, trung vị khoảng 10.800), có: chênh −0,022 (−0,037 đến −0,006), tốt hơn ở 74% số người. Khi chỉ học từ 100, 500, 2.000 hoặc 10.000 lượt **đầu tiên**, không mức nào tốt hơn rõ ràng, nên **chưa xác định được mức lượt ôn tối thiểu**. Kết quả này ủng hộ việc giữ quyết định F8.

Đây là độ chính xác khi **dự đoán**. Nó chưa chứng minh học bằng FSRS thì nhớ tốt hơn.

## Kết quả

Mỗi người một phiếu, 50 người. Log loss và sai số hiệu chỉnh càng thấp càng tốt, AUC càng cao càng tốt. Trong ngoặc là khoảng tin cậy 95%.

| Phương pháp | Log loss | Sai số hiệu chỉnh | AUC | Log loss theo lượt |
|---|---:|---:|---:|---:|
| `AVG`: luôn đoán tỷ lệ nhớ trung bình | 0,430 (0,358–0,505) | 0,067 | 0,500 | 0,386 |
| `SM2`: SM-2 đã quy đổi | 0,418 (0,357–0,477) | 0,088 | 0,588 | 0,377 |
| `FSRS-D`: FSRS-6 mặc định, như app | 0,397 (0,343–0,449) | 0,088 | 0,663 | 0,339 |
| `FSRS-O`: FSRS-6 tối ưu riêng | 0,375 (0,319–0,429) | 0,063 | 0,682 | 0,327 |

| So sánh (trước − sau, số âm là phương pháp trước tốt hơn) | Chênh lệch | Khoảng 95% | Tỷ lệ người tốt hơn | Kết luận |
|---|---:|---|---:|---|
| 1. `FSRS-D` − `SM2` | −0,0213 | −0,0409 đến −0,0015 | 66% | Tốt hơn trên mẫu này |
| 2. `FSRS-O` − `FSRS-D` | −0,0217 | −0,0370 đến −0,0060 | 74% | Tốt hơn trên mẫu này |
| 3. `FSRS-D` − `AVG` | −0,0336 | −0,0714 đến −0,0001 | 64% | Tốt hơn trên mẫu này, **sát ngưỡng** |

Ba điều cần nói rõ:

- **Phép so sánh 3 không chắc.** Đổi seed của bootstrap thì khoảng tin cậy chứa 0. Không nên dựa vào nó.
- **FSRS mặc định không cho phần trăm đúng hơn SM-2 với từng người.** Sai số hiệu chỉnh của hai bên gần bằng nhau (0,088). FSRS hơn ở chỗ phân biệt thẻ dễ quên với thẻ còn nhớ (AUC 0,663 so với 0,588).
- `calibration.png` gộp chung 50 người, nên sai lệch của người này bù cho người kia. Nó không mâu thuẫn với ý trên.

### Cần bao nhiêu lượt ôn thì tham số riêng có ích

Chênh lệch log loss so với tham số mặc định. **Số dương là tham số riêng kém hơn.**

| Lượt để học | Số người | Theo kế hoạch: N lượt đầu, λ = 0,0078 | Bổ sung: N lượt đầu, λ chọn theo mức | Chẩn đoán: N lượt gần nhất, λ chọn theo mức |
|---:|---:|---|---|---|
| 100 | 50 | **+0,083** (+0,041 đến +0,133), kém hơn | +0,001 (−0,002 đến +0,004), chưa rõ (λ = 8) | −0,009 (−0,015 đến −0,003), tốt hơn |
| 500 | 50 | +0,035 (−0,004 đến +0,094), chưa rõ | −0,006 (−0,016 đến +0,006), chưa rõ (λ = 2) | −0,003 (−0,031 đến +0,038), chưa rõ |
| 2.000 | 45 | +0,021 (−0,015 đến +0,069), chưa rõ | −0,001 (−0,018 đến +0,019), chưa rõ (λ = 2) | +0,006 (−0,033 đến +0,068), chưa rõ |
| 10.000 | 25 | +0,034 (+0,004 đến +0,072), kém hơn | +0,023 (−0,004 đến +0,056), chưa rõ (λ = 0,5) | −0,002 (−0,019 đến +0,023), chưa rõ |

- **Cột "theo kế hoạch" là câu trả lời đã đăng ký trước.** λ của nó được chọn khi mỗi người có trung bình khoảng 20.000 lượt để học, nên quá yếu khi chỉ có 100 lượt: bộ tối ưu học vẹt.
- **Cột "bổ sung"** chọn λ riêng cho từng mức trên nhóm chọn. Nó được ghi lại trước khi xem kết quả nhóm báo cáo.
- **Cột "chẩn đoán"** được nghĩ ra sau khi thấy kết quả, nên chỉ để giải thích. Với người dùng lâu năm, những lượt đầu cách phần kiểm tra hàng trăm đến hàng nghìn ngày, và thói quen ôn của họ đã đổi. Dùng 10.000 lượt gần nhất thì phần kém hơn biến mất.
- Trung bình chịu ảnh hưởng mạnh của vài người. Người bị nặng nhất ở mức 10.000 lượt kém đi 0,31, trong khi trung vị chỉ là +0,004.

## Dữ liệu

`open-spaced-repetition/anki-revlogs-10k`, commit `75299740cff05894ef42d7ad990666691efdd2da`. Nguồn cho biết đây là mẫu ngẫu nhiên các bộ thẻ có từ 5.000 lượt ôn trở lên. Chỉ tải 72 file `revlogs` (84,8 MB).

| Bước | Nhóm chọn: người / thẻ / lượt | Nhóm báo cáo: người / thẻ / lượt |
|---|---:|---:|
| Dữ liệu gốc | 20 / 179.300 / 1.395.521 | 50 / 425.444 / 3.236.234 |
| Bỏ thẻ thiếu lịch sử, tách thẻ đặt lại, bỏ rating sai | không có dòng nào | không có dòng nào |
| Giới hạn 100.000 lượt mỗi người (5 và 12 người bị cắt) | 20 / 136.093 / 906.148 | 50 / 328.906 / 2.216.258 |
| Lượt được chấm, phần học | 412.978 | 991.335 |
| Lượt được chấm, phần kiểm tra | 102.102 | 277.547 |

- Nguồn đã làm sạch sẵn: 0 dòng rating sai, 0 thẻ thiếu đầu, 0 thẻ bị đặt lại. `day_offset` khớp `elapsed_days` ở 100% số cặp.
- Hai người bị thay, cùng ở vị trí `U47`: một người chỉ có 111 lượt kiểm tra được chấm, người dự phòng kế tiếp chỉ có 844 lượt học được chấm.

## Cách làm

Toàn bộ quy tắc nằm trong [analysis-plan.md](analysis-plan.md), khóa lúc 14:21:01Z ngày 24/12/2026, trước khi tải dữ liệu. SHA256: `cdcbeed71db7d89dca7fe6512b5424806e321efefc6743e6066b5fa372b1adbf`. Hai phần thêm vào sau đó nằm ở [analysis-plan-changes.md](analysis-plan-changes.md).

- **Chia dữ liệu:** với mỗi người, 80% lượt đầu để học, 20% cuối để kiểm tra, chia theo ngày.
- **Lượt được chấm:** cách lượt trước ít nhất một ngày. Hard, Good, Easy là nhớ; Again là quên.
- **Log loss:** điểm phạt cho dự đoán sai, tự tin mà sai thì phạt nặng. Giải thích có ví dụ ở `backend/research/fsrs/README.md`.
- **Khoảng tin cậy:** bootstrap theo người dùng, 10.000 lần.

### Quy đổi SM-2 và chọn cấu hình

SM-2 chỉ cho khoảng ôn I, không cho xác suất. Ta giả định khả năng nhớ là 90% khi đến hạn, rồi thử 8 cách quy đổi. Cách tốt nhất trên nhóm chọn trở thành `SM2` chính thức.

| Dạng đường quên / lượt cùng ngày / hiệu chỉnh | Nhóm chọn | Nhóm báo cáo | `FSRS-D` trừ cách này |
|---|---:|---:|---|
| `power/all/raw`, **đúng như app** | 0,450 | 0,474 | −0,078 (−0,108 đến −0,051) |
| `exp/all/raw` | 0,661 | 0,959 | −0,563 (−0,781 đến −0,365) |
| `power/daily/raw` | 0,448 | 0,460 | −0,064 (−0,084 đến −0,045) |
| `exp/daily/raw` | 0,883 | 1,204 | −0,807 (−1,130 đến −0,526) |
| `power/all/scaled`, **được chọn** | **0,360** | 0,418 | −0,021 (−0,041 đến −0,002) |
| `exp/all/scaled` | 0,464 | 0,636 | −0,239 (−0,344 đến −0,147) |
| `power/daily/scaled` | 0,369 | 0,420 | −0,024 (−0,048 đến −0,001) |
| `exp/daily/scaled` | 0,445 | 0,637 | −0,240 (−0,347 đến −0,148) |

- Cách được chọn cũng là cách tốt nhất trên nhóm báo cáo. FSRS mặc định tốt hơn cả 8 cách.
- Cách này dùng một hệ số học riêng cho từng người, trong khi `FSRS-D` không học gì từ người đó. Phép so sánh vì thế nghiêng về phía SM-2. Hệ số chạm biên ở 4 trong 50 người.
- 890 trong 277.547 lượt kiểm tra có khoảng ôn SM-2 bị chặn ở 36.500 ngày.

λ (`lam`) trên nhóm chọn, log loss trung bình:

| λ | 16 | 8 | 4 | 2 | 1 | 0,5 | 0,25 | 0,125 | 0,0625 | 0,0313 | 0,0156 | **0,0078** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Log loss | 0,3284 | 0,3253 | 0,3254 | 0,3211 | 0,3196 | 0,3182 | 0,3167 | 0,3159 | 0,3155 | 0,3152 | 0,3150 | **0,3148** |

Dãy đã mở rộng đủ ba lần mà giá trị tốt nhất vẫn ở biên. Theo kế hoạch, dùng giá trị đó. Từ 0,25 trở xuống log loss chỉ giảm 0,002, tức là với lịch sử dài thì gần như không cần khoản phạt.

Ở λ = 4, bộ tối ưu không hội tụ với C01 (SciPy báo `ABNORMAL`) và trả về tham số mặc định. Vì thế λ = 4 trông kém hơn λ = 8. Nếu C01 hội tụ như ở λ = 8 thì số này khoảng 0,323, vẫn không phải thấp nhất, nên lựa chọn không đổi.

## Kiểm tra độ hợp lý

1. **So với bảng công khai:** [srs-benchmark](https://github.com/open-spaced-repetition/srs-benchmark) có 0,346 cho FSRS-6 tối ưu và 0,3945 cho `AVG`. Ở đây là 0,375 và 0,430, lệch 0,029 và 0,036, dưới ngưỡng 0,05. Cả hai cùng cao hơn, có thể vì mẫu chỉ 50 người (khoảng tin cậy chứa cả hai số công khai) và vì benchmark có thêm bước lọc ngoại lệ, còn ở đây thì không.
2. **Kiểm bằng code của app:** 3 thẻ của 3 người (81 lượt, 25 lượt được chấm) tính lại bằng `fsrs_core` và `calculate_review`. R và log loss lệch tối đa 4,4e-16, khoảng ôn khớp tuyệt đối.
3. **Xáo nhãn:** mọi phương pháp đều kém `AVG` ở cả 50 người: SM-2 +0,101, `FSRS-D` +0,114, `FSRS-O` +0,033. Không có dấu hiệu rò rỉ.
4. **Người bất thường** (không ai bị loại):

| Người | `FSRS-D` − `SM2` | Đặc điểm |
|---|---:|---|
| U22 | −0,240 | Tỷ lệ nhớ rơi từ 92% ở phần học xuống 42% ở phần kiểm tra |
| U08 | −0,150 | Ngược lại: từ 32% lên 72%. 78% số lượt là ôn lại trong ngày |
| U47 | −0,139 | Tỷ lệ nhớ giảm từ 95% xuống 87% |
| U26 | +0,184 | Gần như không quên: 99,8% ở phần kiểm tra. FSRS mặc định đoán thấp hơn thực tế |
| U14 | +0,129 | Cũng 99,8%, và 84% số lượt bấm Easy |
| U38 | +0,097 | Lịch sử ngắn nhất trong sáu người, 27% số lượt bấm Hard |

Hệ số riêng của SM-2 giải thích phần lớn các trường hợp này:

- U08 và U47: hệ số học từ quá khứ không còn đúng. SM-2 đoán trung bình 47% và 96%, thực tế 72% và 87%; FSRS mặc định đoán 67% và 88%.
- U26, U14 và U38: hệ số kéo dự đoán của SM-2 về gần mức thật của người đó. FSRS mặc định không có gì để tự chỉnh, nên đoán 81%, 85% và 85% trong khi thực tế là 99,8%, 99,8% và 73%. Đây là loại người mà tham số riêng có ích.
- U22: cả hai đều đoán quá cao (79% và 76%, thực tế 42%).

Bộ tối ưu không hội tụ ở 1 trong 50 người (U22). Người này dùng tham số mặc định, đúng như kế hoạch.

## Giới hạn

- Người dùng Anki phần lớn không phải trẻ em Việt Nam học tiếng Anh. Mẫu chỉ gồm người có từ 5.000 lượt ôn, tức là người học bền bỉ.
- Tham số mặc định của FSRS nhiều khả năng được rút ra từ dữ liệu Anki, có thể gồm cả người trong mẫu, nên `FSRS-D` có thể được lợi.
- Kết quả đo **độ chính xác khi dự đoán**, chưa chứng minh học bằng FSRS thì nhớ tốt hơn. Muốn biết phải thử nghiệm trên người học.
- Kết quả của SM-2 phụ thuộc cách quy đổi: từ 0,418 tới 1,204 trên cùng dữ liệu.
- Lịch sử ôn được tạo ra bởi lịch của Anki, không phải lịch của app.
- 50 người là mẫu nhỏ. Khoảng tin cậy của phép so sánh chính kết thúc ở −0,0015, rất gần 0.
- Thời điểm khóa kế hoạch do máy cục bộ ghi, lúc đó thư mục `docs/` chưa nằm trong Git nên không có bên thứ ba xác nhận. Kết quả chỉ được đưa vào Git ở FSRS-BE-08, sau khi đã có số liệu.

## Chạy lại

Trong thư mục `backend/`, sau khi cài `requirements-research.txt` vào `.venv-research`:

```powershell
.venv-research\Scripts\hf.exe auth login          # một lần, sau khi chấp nhận điều khoản trên trang bộ dữ liệu
.venv-research\Scripts\python.exe -m research.fsrs.ev01 run --jobs 3
.venv-research\Scripts\python.exe -m research.fsrs.ev01 run --fixture   # dữ liệu giả, khoảng một phút
```

Chạy đầy đủ mất khoảng 95 phút trên máy 4 nhân. Từng bước chạy riêng được: `download`, `prepare`, `tune`, `report`, `supplement`, `diagnose`, `charts`. `tune` không ghi đè cấu hình đã khóa nếu kết quả khác đi.

| File | Nội dung |
|---|---|
| `config.json` | Cấu hình đã khóa từ nhóm chọn |
| `summary.json`, `per-user.csv` | Kết quả tổng hợp và theo từng người, chỉ dùng mã `U01`… |
| `supplement.json`, `diagnosis.json` | Hai phần thêm vào sau kế hoạch |
| `calibration.png`, `logloss.png`, `reviews-needed.png` | Biểu đồ cho slide |

**Cách gộp trong `calibration.png`:** mỗi lượt có trọng số 1/(số lượt kiểm tra của người đó), nên 50 người góp như nhau. Các lượt được xếp theo dự đoán rồi chia thành 10 nhóm có tổng trọng số bằng nhau.

## Nguồn dữ liệu và giấy phép

Dữ liệu do Anki cung cấp cho dự án FSRS, đăng tại [Hugging Face](https://huggingface.co/datasets/open-spaced-repetition/anki-revlogs-10k). Sinh viên được dùng để tự nghiên cứu và **không được phát tán lại**. Vì vậy repo này không chứa dòng dữ liệu, ID thẻ hay ID người dùng nào.

Dữ liệu tải về nằm ở `%LOCALAPPDATA%\OwlaResearch\fsrs-ev-01`, đổi được bằng biến `FSRS_DATA_DIR`. Chương trình từ chối chạy nếu thư mục này nằm trong repo. Xóa cả thư mục khi không cần nữa.
