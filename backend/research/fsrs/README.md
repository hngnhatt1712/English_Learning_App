# Bộ tối ưu tham số FSRS

Tài liệu cho bạn cùng nhóm chưa biết FSRS. Đây là công cụ nghiên cứu, chạy riêng bằng Python. App không dùng thư mục này: mọi người dùng vẫn chung bộ tham số mặc định (quyết định F8 trong `docs/api/api-contract.md`).

## Bài toán

FSRS dự đoán khả năng bạn còn nhớ một từ sau một số ngày. Công thức có 21 con số điều chỉnh, gọi là **tham số**. Bộ mặc định được tính sẵn từ dữ liệu của rất nhiều người, nên hợp với người trung bình. Người quên nhanh hơn hoặc chậm hơn mức đó sẽ bị dự đoán lệch.

Bộ tối ưu đọc lịch sử ôn của **một** người và tìm 21 con số dự đoán trí nhớ của người đó tốt nhất.

## Đo dự đoán tốt hay xấu bằng log loss

Mỗi lượt ôn là một lần kiểm tra. Trước khi bạn trả lời, mô hình đưa ra xác suất bạn còn nhớ. Sau đó ta biết bạn nhớ hay quên. **Log loss** là điểm phạt cho lần dự đoán đó, càng thấp càng tốt:

| Mô hình nói | Thực tế | Điểm phạt |
|---|---|---:|
| 90% sẽ nhớ | Nhớ | 0,11 |
| 50% sẽ nhớ | Nhớ hoặc quên | 0,69 |
| 90% sẽ nhớ | Quên | 2,30 |

Tự tin mà sai thì bị phạt nặng. Kết quả báo cáo là điểm phạt trung bình của mọi lượt được chấm.

Hai loại lượt ôn không được chấm:

- **Lượt đầu tiên của một từ:** chưa học thì chưa có gì để nhớ.
- **Lượt ôn lại trong cùng ngày:** mô hình luôn nói 100% nên không có gì để kiểm tra. Lượt này vẫn làm trí nhớ thay đổi trong mô hình.

Log loss không về 0 được, kể cả khi biết chính xác tham số của người học. Một từ có 80% khả năng nhớ thì vẫn có lúc quên.

## Vì sao cần thành phần phạt

Với 100 lượt ôn mà phải chỉnh 21 con số, máy sẽ "học thuộc" cả những lần nhớ quên tình cờ. Bộ tham số khi đó khớp rất đẹp với quá khứ nhưng đoán tương lai tệ hơn cả bộ mặc định.

Cách xử lý là cộng thêm một khoản phạt khi tham số đi xa bộ mặc định:

```text
mục tiêu = (tổng log loss + λ × khoảng cách tới bộ mặc định) / số lượt được chấm
```

Tổng log loss lớn dần theo số lượt ôn, còn khoản phạt thì không. Vì vậy người mới bám sát bộ mặc định, người học lâu thì theo dữ liệu của chính họ. `λ` (lambda, `lam` trong code) là độ mạnh của khoản phạt, mặc định là 4.

## Cài và chạy

Mọi lệnh chạy trong thư mục `backend/`. Phần `ev01/` cần Python 3.12 trở lên, cao hơn mức 3.11 của app. Đã kiểm trên Python 3.14.6, Windows 10. Không cần `.env`, database hay server.

```powershell
python -m venv .venv-research
.venv-research\Scripts\python.exe -m pip install -r requirements-research.txt
```

Dùng môi trường riêng `.venv-research`, **không** cài vào `.venv`. Nếu cài chung, app lỡ dùng NumPy thì trên máy vẫn chạy nhưng lên production sẽ hỏng.

| Việc | Lệnh |
|---|---|
| Kiểm tra nhanh, khoảng 15 giây | `.venv-research\Scripts\python.exe -m research.fsrs.cli study --quick` |
| Chạy toàn bộ nghiên cứu, khoảng 4 phút | `.venv-research\Scripts\python.exe -m research.fsrs.cli study` |
| Chạy test, khoảng 1 phút | `.venv-research\Scripts\python.exe -m pytest research/fsrs/tests` |
| Kiểm tra kiểu | `.venv\Scripts\pyright.exe -p research` |

Tùy chọn của `study`: `--out` (thư mục kết quả), `--seed`, `--lam`, `--jobs` (số người học chạy cùng lúc, chỉ ảnh hưởng thời gian). Lệnh trả mã 1 nếu có ngưỡng chất lượng không đạt.

Kết quả nằm ở `docs/research/simulation/`:

| File | Nội dung |
|---|---|
| `learning_curve.png` | Biểu đồ cho slide |
| `summary.csv` | Trung bình theo kịch bản và số lượt ôn |
| `learners.csv` | Từng người học. Không lưu trong repo, chạy lại để có |
| `results.json` | Toàn bộ, gồm tham số tìm được, cấu hình, seed và ngưỡng. Không lưu trong repo |

## Nghiên cứu giả lập

Ta tạo 10 người học ảo và **biết trước** tham số thật của họ. Máy sinh lịch sử ôn, đưa cho bộ tối ưu, rồi chấm trên 30.000 lượt ôn khác mà bộ tối ưu chưa thấy. Seed cố định, chạy lại cho cùng kết quả.

Log loss trung bình, seed 20261224:

| Kịch bản | Lượt ôn | Mặc định | Không phạt | Có phạt (λ = 4) | Tham số thật |
|---|---:|---:|---:|---:|---:|
| Chính | 100 | 0,4055 | 0,4585 | **0,3913** | 0,3778 |
| | 500 | 0,4055 | 0,4050 | **0,3816** | 0,3778 |
| | 2.000 | 0,4055 | 0,3823 | **0,3801** | 0,3778 |
| | 10.000 | 0,4055 | 0,3786 | **0,3785** | 0,3778 |
| Rất khác mặc định | 100 | 0,6231 | **0,4592** | 0,4766 | 0,3806 |
| | 500 | 0,6231 | 0,4101 | **0,4058** | 0,3806 |
| | 2.000 | 0,6231 | 0,3890 | **0,3881** | 0,3806 |
| | 10.000 | 0,6231 | 0,3851 | **0,3831** | 0,3806 |
| Đúng bằng mặc định | 100 | **0,3714** | 0,4965 | 0,3745 | 0,3714 |
| | 500 | **0,3714** | 0,3986 | 0,3726 | 0,3714 |
| | 2.000 | **0,3714** | 0,3756 | 0,3720 | 0,3714 |
| | 10.000 | **0,3714** | 0,3724 | 0,3717 | 0,3714 |

Số đậm là cách tốt nhất, không tính tham số thật.

### Đọc biểu đồ

Biểu đồ vẽ kịch bản chính. Trục ngang là số lượt ôn dùng để học, trục dọc là log loss, thấp là tốt.

- **Xám, gạch chấm:** bộ mặc định, là mốc cần vượt qua.
- **Xanh lá, chấm:** tham số thật, là mức tốt nhất có thể đạt.
- **Cam, gạch:** tối ưu không phạt. Ở 100 lượt nó nằm **trên** đường xám, tức là tối ưu xong lại tệ hơn không làm gì.
- **Xanh dương, liền:** tối ưu có phạt. Nằm dưới đường xám ngay từ 100 lượt và tiến gần mức tốt nhất.

## Giới hạn

- **Không dùng kết quả này để nói FSRS tốt hơn SM-2, hay để nói tham số riêng giúp ích cho người thật.** Dữ liệu được sinh từ chính công thức FSRS, nên bộ tối ưu chắc chắn có thứ đúng để tìm. Kết quả chỉ cho thấy bộ tối ưu hoạt động đúng. So sánh trên dữ liệu người thật: mục "Dữ liệu Anki thật" bên dưới.
- Kịch bản chính có lợi cho khoản phạt, vì người học được sinh quanh bộ mặc định. Với người rất khác mặc định và chỉ có 100 lượt ôn, khoản phạt làm kết quả kém hơn không phạt.
- Người học đúng bằng mặc định thì tối ưu chỉ có thể làm kém đi. Ở 100 lượt, trung bình kém 0,003, người bị nặng nhất kém 0,018.
- `λ = 4` không phải giá trị tốt nhất trên dữ liệu thật. FSRS-EV-01 cho thấy λ hợp lý giảm dần khi lịch sử dài ra: 8 ở 100 lượt, 2 ở 500 và 2.000 lượt, 0,5 ở 10.000 lượt.
- Bản không phạt có nhiều lời giải gần tương đương khi ít dữ liệu, và đôi khi dừng ở một lời giải chưa tốt nhất. Số của nó có thể lệch trên máy khác hoặc phiên bản thư viện khác.
- Hai chi tiết của bộ sinh dữ liệu là lựa chọn của nhóm, không phải số đo thực tế: lượt đầu chấm Again/Hard/Good/Easy theo tỉ lệ 20/15/50/15%, và lịch ôn không bị giới hạn 365 ngày như trong app.

## Dùng với dữ liệu khác

```python
from research.fsrs.dataset import build_dataset
from research.fsrs.optimizer import optimize, result_document, save_json

# Mỗi thẻ: (số ngày lịch từ lượt trước, rating 1-4) theo thứ tự. Lượt đầu luôn là 0 ngày.
cards = [[(0, 3), (2, 3), (11, 1)], [(0, 1), (0, 3), (1, 3)]]
# Thời điểm từng lượt, cùng cấu trúc, ví dụ Unix timestamp. Dùng để chia 80% đầu / 20% cuối.
reviewed_at = [[1, 5, 20], [2, 3, 6]]

data = build_dataset(cards, reviewed_at)
result = optimize(data, lam=4)
save_json(result_document(result, source="mô tả nguồn dữ liệu"), path)
```

- Mỗi người học là một dataset riêng.
- Chỉ 80% lượt đầu ảnh hưởng tới tham số. Các lượt trùng thời điểm ở điểm chia đều vào phần chấm.
- `result.fallback_reason` khác `None` nghĩa là không tối ưu được và `result.params` là bộ mặc định.
- `result.test_loss_default` và `result.test_loss` là log loss trên phần chấm, trước và sau khi tối ưu.
- Muốn lấy từng xác suất dự đoán, ví dụ để vẽ dự đoán so với thực tế: `Predictor(data, data.scored_test).predict(params)` trong `batch_model.py`.

## Dữ liệu Anki thật (FSRS-EV-01)

Thư mục `ev01/` so sánh SM-2, FSRS mặc định và FSRS tối ưu riêng trên lịch sử ôn của 70 người dùng Anki.

```powershell
.venv-research\Scripts\python.exe -m research.fsrs.ev01 run --fixture   # dữ liệu giả, khoảng một phút
.venv-research\Scripts\python.exe -m research.fsrs.ev01 run             # dữ liệu thật, khoảng 95 phút
```

Dữ liệu thật cần tài khoản Hugging Face đã chấp nhận điều khoản. Nó được lưu ngoài repo và **không được phát tán lại**. Kết quả, cách làm và giới hạn: `docs/research/anki-evaluation/README.md`.

| File trong `ev01/` | Việc |
|---|---|
| `settings.py` | Cỡ mẫu, seed, thư mục, khóa kế hoạch phân tích |
| `source.py` | Chọn người dùng, tải đúng những file đó |
| `history.py` | Lọc, chia theo ngày |
| `sm2.py` | SM-2 theo lô, quy đổi sang xác suất |
| `metrics.py`, `analysis.py`, `study.py` | Chỉ số, tính cho từng người, các bước và tổng hợp |
| `charts.py`, `fixture.py`, `__main__.py` | Biểu đồ, dữ liệu giả, lệnh chạy |

## Cấu trúc code

| File | Việc |
|---|---|
| `dataset.py` | Định dạng dữ liệu, chia theo thời gian |
| `batch_model.py` | Công thức FSRS-6 cho nhiều thẻ cùng lúc, đối chiếu với `app/services/fsrs_core.py` |
| `objective.py` | Log loss, khoản phạt, giới hạn tham số, đạo hàm |
| `optimizer.py` | Tìm tham số bằng L-BFGS-B của SciPy, xuất JSON |
| `synthetic.py` | Người học giả lập |
| `study.py`, `chart.py`, `cli.py` | Nghiên cứu, biểu đồ, lệnh chạy |
