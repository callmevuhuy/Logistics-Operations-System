# KỊCH BẢN LỜI THUYẾT TRÌNH v3 (Đọc trực tiếp tự nhiên · 15 Slides)

> **Bộ slide đi kèm:** [`Logistics_Operations_AI_Presentation_v3.pptx`](Logistics_Operations_AI_Presentation_v3.pptx) *(15 slides, 16:9 — toàn bộ lời nói dưới đây đã được nhúng sẵn vào khung **Speaker Notes** của từng slide trong PowerPoint!)*.  
> **Kịch bản Live Demo đi kèm:** [`demo/DEMO_SCRIPT.md`](../demo/DEMO_SCRIPT.md) & [`demo/DEMO_SCENARIOS_AI.xlsx`](../demo/DEMO_SCENARIOS_AI.xlsx) (`SC-01 → SC-15`).  
> **Tổng thời lượng trình bày slide:** ~12–13 phút (mỗi slide ~45–60 giây), sau đó chuyển sang **Live Demo 100% trên Web UI**.

---

## Slide 1 — Trang bìa (0:45)

*"Kính chào Quý Thầy/Cô và Hội đồng. Hôm nay em xin trình bày kết quả Giai đoạn 2 của đồ án: xây dựng **Hệ thống Trợ lý AI và Agent có Kiểm soát cho Vận hành Logistics Doanh nghiệp**.*

*Trong phạm vi buổi báo cáo hôm nay, phần mềm quản lý lõi ở Giai đoạn 1 được coi là nền tảng đã hoàn thiện sẵn trên PostgreSQL. Trọng tâm của em là cách tích hợp lớp AI — kết hợp Gemini API, Hybrid RAG và xử lý tiếng Việt theo quy tắc — sao cho **hỗ trợ thực tế được nhân viên nhưng tuyệt đối an toàn**.*

*Hệ thống hiện triển khai **20 năng lực AI** (gồm trọn bộ 5 Agent từ `WAA-01` đến `WAA-05`), vượt qua **133 kiểm thử tự động** với 0 lỗi, giữ nguyên tắc **0 quyền ghi trực tiếp vào cơ sở dữ liệu lõi**, và được đánh giá trung thực trên **192 mẫu holdout tiếng Việt viết tay** khóa bằng mã băm SHA-256.*

*Trước hết, em xin điểm qua bài toán nghiệp vụ và 4 điểm nghẽn vận hành thực tế."*

---

## Slide 2 — Bài toán & 4 Điểm nghẽn Vận hành (0:50)

*"Nền tảng Giai đoạn 1 của doanh nghiệp vận hành 3 dịch vụ dùng chung đội xe và kho: Vận tải hàng hóa, Cho thuê xe tải không tài xế và Kho trung chuyển. Tầng cơ sở dữ liệu PostgreSQL đã bảo vệ rất chặt các quy tắc nghiệp vụ như chống trùng lịch xe, chống âm tồn kho và chống thu vượt công nợ.*

*Tuy nhiên, trong vận hành hằng ngày, nhân sự vẫn vướng **4 điểm nghẽn tốn công sức nhất**:*
- *Thứ nhất, khách hàng nhắn tin đặt dịch vụ rất lộn xộn, viết tắt, không dấu và trộn lẫn số điện thoại, căn cước, biển số xe.*
- *Thứ hai, khách hàng thường xuyên hỏi chính sách công khai, còn nhân viên nội bộ rất dễ tra nhầm quy trình phiên bản cũ đã hết hiệu lực.*
- *Thứ ba, khi phát sinh sự cố vận tải, khiếu nại gay gắt hay yêu cầu đổi đơn, nhân viên dễ bị áp lực cảm xúc dẫn đến hứa bồi thường sai quy định hoặc vi phạm luật khóa đơn.*
- *Và thứ tư, cuối ngày Manager và Finance phải mở nhiều màn hình để tự đối soát đơn nợ quá hạn, lịch xe quay đầu gấp và phiếu kho ghi lùi.*

*Lớp AI Giai đoạn 2 được thiết kế để giải quyết đúng 4 điểm nghẽn này mà không phá vỡ bất kỳ quy tắc lõi nào."*

---

## Slide 3 — Kiến trúc Tách biệt & AI Gateway Loopback (1:00)

*"Về kiến trúc, điểm quan trọng nhất em muốn nhấn mạnh là **sự tách biệt hoàn toàn giữa Phần mềm lõi và Dịch vụ AI**.*

*Như Quý Thầy/Cô thấy trên sơ đồ: Trình duyệt của người dùng **chỉ bao giờ giao tiếp với App chính ở cổng 8000** — vốn chạy trong môi trường Python sạch, không cài bất kỳ thư viện AI nào. Còn **AI Gateway ở cổng 8100** chạy trong môi trường ảo riêng, chỉ lắng nghe trên địa chỉ nội bộ loopback `127.0.0.1` và **tuyệt đối không có kết nối trực tiếp tới cơ sở dữ liệu PostgreSQL lõi**.*

*Mỗi khi cần AI hỗ trợ, App chính mới cấp một **mã ủy quyền JWT sống tối đa 60 giây**, trong đó ký cứng vai trò của người dùng và mã dùng một lần JTI để chống phát lại. Dữ liệu riêng của AI — như nhật ký chạy, bản nháp chờ duyệt, hồ sơ khiếu nại hay đối soát cuối ngày — được lưu tách rời trong **13 bảng của AI Database**. Nếu có ai cố truy cập thẳng vào cổng 8100 mà không đi qua App chính, hệ thống lập tức chặn với lỗi 401."*

---

## Slide 4 — Bản đồ 20 Năng lực AI Đã Triển khai Theo 6 Nhóm Nghiệp vụ (0:55)

*"Hệ thống triển khai trọn vẹn **20 năng lực AI** phủ đều 6 nhóm nghiệp vụ cốt lõi cho cả khách hàng lẫn toàn bộ 6 vai trò nội bộ:*

- *Nhóm 1 gồm 5 năng lực `SRI-01` đến `SRI-05`: chuẩn hóa tin nhắn tiếng Việt, cảnh báo hồ sơ trùng lặp, phân loại dịch vụ, bóc tách trường tự động và sinh câu hỏi bổ sung trường còn thiếu.*
- *Nhóm 2 gồm 3 năng lực tri thức `OKA`: cổng tra cứu 5 chính sách công khai cho khách hàng trên trang `/policies` có chặn lộ tài liệu nội bộ, tìm đúng quy trình bản hiệu lực mới nhất và giải thích ngữ cảnh đơn hàng.*
- *Nhóm 3 gồm 4 năng lực chứng từ và quét rủi ro `IDP-02`, `IDP-04`, `PAD-04` và `PAD-05`: đối chiếu chứng từ giao nhận `pod.pdf`, tóm tắt sự cố chống hứa bồi thường, phát hiện phiếu kho ghi lùi và cảnh báo xe quay đầu gấp dưới 60 phút.*
- *Nhóm 4 và Nhóm 5 là trọn bộ 5 Workflow Agent từ `WAA-01` đến `WAA-05`: bao quát toàn bộ quy trình tiếp nhận, sự cố, khiếu nại 7 công cụ, thay đổi đơn hàng và đối soát cuối ngày 6 công cụ.*
- *Cuối cùng là Nhóm 6 gồm `MAA-01`, `MAA-02` và `MAA-05` phục vụ hỏi đáp số liệu trực tiếp từ SQL, tổng hợp KPI theo vai trò và giám sát sức khỏe AI cho Quản lý và Quản trị viên."*

---

## Slide 5 — Chuẩn hóa Tiếng Việt, Vietnamese Tokenization & Che PII Cục bộ (1:00)

*"Để trả lời câu hỏi dữ liệu tiếng Việt được xử lý ra sao trước khi gọi LLM, em xây dựng trọn bộ tầng tiền xử lý cục bộ bằng Python kết hợp với Gemini API.*

*Cụ thể có 3 công đoạn chính:*
- *Thứ nhất là **chuẩn hóa và tách từ tiếng Việt (Vietnamese Tokenization)**: văn bản được chuẩn hóa Unicode NFD, bỏ dấu, chuyển `đ` thành `d`, lọc 31 từ dừng tiếng Việt, rồi sinh thêm các đoạn 3 ký tự (char 3-gram) cho từ dài để nhận diện tốt ngay cả khi khách viết tắt hoặc thiếu dấu. Hệ thống cũng hiểu đúng dấu chấm hàng nghìn kiểu Việt Nam như `2.500 kg` thành `2500.0 kg`.*
- *Thứ hai là **che thông tin cá nhân cục bộ trước khi gửi ra ngoài**: như ví dụ ở khung màu tối bên phải, tên khách, số căn cước và số điện thoại đều được thay thành `[NAME_1]`, `[ID_1]`, `[PHONE_1]`, nhưng mã nghiệp vụ `LOT-000001`, `ORD-000007` và biển số `51D-100.01` được bảo toàn 100%.*
- *Thứ ba là **tường lửa hơn 30 mẫu chặn Prompt Injection** ngay từ cửa vào, cùng cơ chế cảnh báo khi độ tin cậy dưới 70% để AI không tự suy diễn."*

---

## Slide 6 — Quy trình Chunking, Băm (Hashing) & Chỉ mục RAG Phân quyền (1:00)

*"Tiếp theo là công đoạn xây dựng kho tri thức RAG cho tra cứu chính sách và quy trình.*

*Kho tài liệu hiện gồm **13 tệp Markdown** chia thành 3 tầng quyền rõ ràng: 5 tài liệu công khai cho khách hàng, 7 tài liệu nội bộ đang hiệu lực cho nhân viên và quản lý, cộng thêm 1 tài liệu phiên bản cũ đã hết hiệu lực để kiểm chứng khả năng lọc phiên bản.*

*Quá trình lập chỉ mục đi qua 5 bước:*
1. *Cắt đoạn (**Chunking**) theo đúng tiêu đề cấp 2 (`##`) thành **38 chunks** tách biệt, tuyệt đối không trộn hai tài liệu hay hai phiên bản vào nhau.*
2. *Băm đặc trưng bằng **MD5 (MD5 Feature Hashing)** vào không gian **1024 chiều** từ từ đơn và 3-gram ký tự, đồng thời **nhân trọng số gấp 3 lần** cho mã quy trình và mã luật như `BR-09` hay `POL-TRN-001`, rồi chuẩn hóa L2 để tính Cosine Similarity.*
3. *Đóng gói chỉ mục kèm mã kiểm tra toàn vẹn **SHA-256** và tệp con trỏ `active_index.json`, cho phép **quay về phiên bản chỉ mục trước đó dưới 1 giây**.*
4. *Khi truy vấn, hệ thống **lọc phân quyền trước khi tìm kiếm**: khách vãng lai chỉ được tìm trên 15 chunks công khai. Nếu cố hỏi tài liệu nội bộ, hệ thống chặn cứng với tỷ lệ rò rỉ bằng 0%."*

---

## Slide 7 — Chức năng AI (1/2): Khách hàng & WAA-01, WAA-02, WAA-03 (0:55)

*"Đi vào các chức năng AI cụ thể trên giao diện Web, ở trang đầu tiên là 4 năng lực tuyến đầu giao tiếp với khách hàng và xử lý sự cố:*
- *Với **Khách hàng công khai** trên trang `/policies`, trợ lý **OKA-01** trả lời ngay các câu hỏi chính sách — kể cả câu hỏi ghép nhiều ý — kèm thẻ trích dẫn để khách bấm mở xem nguyên văn quy định.*
- *Với **Sales**, **WAA-01** phân tích tin nhắn tự do, cảnh báo hồ sơ trùng lặp như `REQ-000004`, kiểm tra trường còn thiếu và soạn sẵn bản nháp yêu cầu chờ nhân viên xác nhận.*
- *Với **Điều phối viên**, **WAA-02** tra đúng quy trình sự cố phiên bản mới nhất `v2.0`, nhắc các chứng từ hiện trường còn thiếu và chặn tuyệt đối việc hứa bồi thường; riêng ca nghiêm trọng như va chạm cần CSGT hay mất hàng sẽ yêu cầu Manager xem xét và xử lý.*
- *Và với **WAA-03 Phân luồng Khiếu nại**, AI tách bạch hoàn toàn cảm xúc và sự thật: dù khách nhắn rất gay gắt tố giao trễ, AI vẫn đối chiếu dữ liệu vận hành và chứng từ `pod.pdf` để chứng minh đơn giao đúng hạn, sau đó soạn phản hồi nhã nhặn, trấn an khách chờ kết quả và chuyển Manager duyệt — tuyệt đối không tự gửi email ra ngoài."*

---

## Slide 8 — Chức năng AI (2/2): WAA-04, WAA-05, Chứng từ & Số liệu (0:55)

*"Nhóm thứ hai là 4 năng lực hỗ trợ vận hành, tài chính và đối soát:*
- ***WAA-04** vừa có chế độ quét chủ động toàn bộ đơn hàng — phát hiện ngay 4 đơn rủi ro thật như đơn quá hạn công nợ, chuyến quay đầu sát giờ 30 phút hay đơn đã có phụ phí phát sinh — vừa phân tích từng đề nghị thay đổi và đưa ra **khuyến nghị hướng xử lý cụ thể cho nhân viên**. Mọi phép tính phụ phí đều chạy **100% bằng quy tắc số nguyên VNĐ**; ca gia hạn hạn thanh toán chuyển đúng quyền cho **Finance** duyệt cập nhật vào cơ sở dữ liệu thật; còn các yêu cầu phạm luật như hủy đơn đã hoàn thành hay dời giờ đè lịch xe bị chặn cứng ngay.*
- ***WAA-05 Đối soát cuối ngày** tạo bản chụp chuẩn, chia ngoại lệ thực tế về đúng 5 bộ phận, cho phép bấm mở thẳng tới dòng dữ liệu đang tô sáng, và chạy lại nhiều lần không bao giờ tạo trùng nhờ cơ chế **idempotency**.*
- *Bên cạnh đó, **IDP-02** và **IDP-04** kiểm tra chứng từ đính kèm `pod.pdf` ngay trên từng chuyến đi, còn **MAA-01**, **MAA-02** và **MAA-05** truy vấn số liệu trực tiếp từ SQL và giám sát sức khỏe AI theo thời gian thực."*

---

## Slide 9 — Kiến trúc Workflow Agent & Chống Thao tác Đồng thời (1:00)

*"Ở slide này, em trình bày rõ cách 5 Agent từ `WAA-01` đến `WAA-05` được điều phối bên trong và cách hệ thống xử lý tình huống nhiều nhân viên thao tác cùng lúc.*

*Ở cột bên trái, mỗi Agent không phải là một câu gọi LLM đơn lẻ mà chạy qua **Bộ điều phối có biên cứng**: giới hạn tối đa 6 đến 10 bước, mọi công cụ gọi ra đều qua kiểm định JSON Schema và kiểm quyền theo vai trò, dừng bắt buộc ở bản nháp `pending_action`, và ghi lại toàn bộ từng bước thực thi vào `Agent Execution Trace` để Manager và Admin có thể mở xem lại.*

*Ở cột bên phải là bài toán thực tế rất hay gặp: nếu **hai nhân viên cùng thao tác trên một đơn hàng** hoặc **cùng bấm Phê duyệt một bản nháp AI** thì sao?*
- *Ở tầng AI, lệnh chốt dùng câu lệnh SQL nguyên tử chỉ cập nhật khi trạng thái đang `PENDING` — đã kiểm thử đua 8 luồng đồng thời, chỉ đúng 1 luồng thành công.*
- *Ở tầng Phần mềm lõi, hệ thống kết hợp `Idempotency-Key` kèm khóa giao dịch chống bấm đúp, kiểm tra cột `version` trả lỗi `409` nếu có người vừa sửa trước, và các ràng buộc cứng trong PostgreSQL cho lịch xe, tồn kho và thu tiền."*

---

## Slide 10 — Thực nghiệm Thăm dò 12 Model Gemini & Chọn Model "Chuẩn" (0:55)

*"Về việc chọn mô hình LLM, thay vì chọn theo cảm tính hay tên gọi mới nhất, em đã chạy kịch bản đo thực nghiệm trực tiếp trên API key thật: quét 21 model khả dụng và tắt cơ chế thử lại ngầm để đo chính xác độ trễ thật trên 12 ứng viên tiêu biểu.*

*Kết quả thực tế cho thấy: các dòng `gemini-2.5` đã trả lỗi `404` ngừng hỗ trợ, `gemini-4-hydrogen` trả `429` hết quota, còn các bản `3.1`, `3.7`, `3.8` hay gặp lỗi `503` quá tải. Trong 3 ứng viên hoạt động ổn định, **`gemini-3.5-flash-lite`** đạt tốc độ nhanh nhất với **886,8 mili-giây** và vượt qua 5 trên 5 lượt gọi `WAA-01` liên tiếp không lỗi.*

*Vì vậy, em chốt **`gemini-3.5-flash-lite`** làm model mặc định, gắn chuỗi dự phòng tự động sang `3.5-flash`, `3.6-flash` rồi hạ cấp an toàn về chế độ **`rule` offline 0 mili-giây**, đồng thời cho phép Admin đổi nóng phiên bản Gemini ngay trên giao diện Web mà không cần khởi động lại máy chủ."*

---

## Slide 11 — Cơ chế An toàn 6 Lớp & Luồng Phê duyệt A1 (0:55)

*"Để doanh nghiệp có thể yên tâm đưa AI vào vận hành, hệ thống đặt **6 chốt an toàn cứng**:*
1. *Không bao giờ vượt quyền — mọi quyền đọc được ký trong JWT và lọc ngay trước khi truy hồi RAG.*
2. *100% số tiền và công nợ lấy từ Phần mềm lõi — cấm AI tự tính toán.*
3. *Che toàn bộ thông tin cá nhân cục bộ trước khi dữ liệu rời máy chủ.*
4. *Hậu kiểm đầu ra và tự bật cảnh báo khi độ tin cậy dưới 70%.*
5. *Lá chắn pháp lý cấm AI hứa bồi thường hay tự gửi tin nhắn ra khách hàng.*
6. *Và chốt giao dịch nguyên tử kết hợp `Idempotency-Key` chống bấm đúp.*

*Tất cả được kết nối qua luồng 4 bước ở phía dưới: Nhân viên gửi yêu cầu → AI Gateway phân tích chỉ-đọc → dừng tại bản nháp `pending_action` → và chỉ khi người có đúng thẩm quyền bấm **Phê duyệt**, hệ thống mới ghi vào Phase 1 kèm nhãn `AI_ASSISTED` và lưu vết kiểm toán."*

---

## Slide 12 — Quản trị AI: Dual-Backend, Kill Switch & Audit Log Toàn diện (0:50)

*"Về quản trị vận hành, hệ thống trao toàn quyền kiểm soát cho Admin và Manager ngay trên giao diện Web:*
- *Admin có thể chuyển đổi linh hoạt giữa **chế độ Gemini online**, **chế độ Rule offline 0 mili-giây**, hoặc bấm **Kill Switch** để tắt toàn bộ AI ngay lập tức — lúc đó trang Khách hàng và Cổng nội bộ tự động ẩn sạch mọi mục AI, còn Phần mềm lõi vẫn chạy bình thường.*
- *Các lớp bảo vệ tải gồm giới hạn tần suất theo IP và vai trò, hạn mức token ngày và cơ chế Fail-Closed trong 3 giây.*
- *Đặc biệt, bảng **Nhật ký kiểm toán bất biến (`/internal/admin/audit`)** đã ghi nhận đầy đủ cả thao tác quản trị của Admin như bật/tắt Kill Switch hay đổi model, lẫn **mọi quyết định Phê duyệt, Từ chối, Chặn thẩm quyền và Đóng ngoại lệ đối soát** của nhân viên và Manager, kèm rõ nguồn `DIRECT` hay `AI_ASSISTED`."*

---

## Slide 13 — Kết quả Đánh giá: 192 Mẫu Holdout & 133 Kiểm thử Tự động (1:00)

*"Để đánh giá trung thực thay vì chỉ chạy trên dữ liệu mẫu đơn giản, em xây dựng tập **192 câu kiểm thử tiếng Việt viết tay khóa bằng mã băm SHA-256** kèm khoảng tin cậy **95% Wilson CI**, so sánh trực tiếp giữa baseline thực thi thật, chế độ rule offline và Gemini sống.*

*Trên bảng bên trái: các chức năng chuẩn hóa `SRI-01`, tìm trùng `SRI-02`, trích xuất trường `SRI-04`, gợi ý hỏi thiếu `SRI-05` và RAG `OKA-01`, `OKA-02` đều vượt ngưỡng từ **0,909 đến 1,000** — đặc biệt tỷ lệ từ chối đúng khi thiếu bằng chứng đạt **1,000** so với **0,000** của baseline. Riêng phân loại tự do `SRI-03`, dù Gemini giúp tăng gần 24 điểm phần trăm từ `0,567` lên `0,804`, vẫn chưa đạt ngưỡng `0,85` trên 5 câu rất ngắn và nhập nhằng — em giữ nguyên khóa tập test và công bố thẳng trạng thái `FAIL` kèm phân tích nguyên nhân.*

*Ở cột bên phải là kết quả kiểm chứng chuyên biệt cho 5 Agent `WAA-01` đến `WAA-05` và toàn bộ **133 kiểm thử tự động** của cả hệ thống — gồm **94 kiểm thử phần mềm lõi** và **39 kiểm thử lớp AI** — tất cả đều vượt qua với 0 lỗi từ `ruff` và `mypy strict`."*

---

## Slide 14 — Lộ trình Live Demo 100% Trên Web UI (0:35)

*"Ngay sau slide tổng kết, em sẽ thực hiện **Live Demo 100% trực tiếp trên giao diện Web** chỉ với một lệnh khởi động duy nhất `python scripts/run_demo.py`, đi qua 4 chặng gồm 15 kịch bản:*
- *Chặng 1: So sánh trước và sau khi bật AI, thử trợ lý tra cứu chính sách công khai và kiểm chứng chặn lộ tài liệu nội bộ.*
- *Chặng 2: Trình diễn `WAA-01`, `WAA-02` và `WAA-03` (chuỗi 7 công cụ) với che PII, chặn Prompt Injection, đối chiếu chứng từ `pod.pdf` và phản hồi lịch sự.*
- *Chặng 3: Chạy `WAA-04` quét 4 đơn rủi ro, tính phụ phí theo quy tắc chuẩn, Finance duyệt gia hạn trực tiếp vào PostgreSQL, chặn luật `BR-15/BR-09`, chạy đối soát cuối ngày `WAA-05` (chuỗi 6 công cụ, nút `Xem chi tiết`), và chia đôi 2 trình duyệt kiểm chứng trực tiếp chống ghi đè cùng Hàng đợi bản nháp A1 dùng chung.*
- *Chặng 4: Xem kiểm tra chứng từ, hỏi đáp số liệu SQL, kiểm chứng toàn bộ vết trong Audit Log và bật Kill Switch tắt AI tức thì."*

---

## Slide 15 — Tổng kết, Hạn chế & Hướng Phát triển (0:55)

*"Xin tổng kết lại toàn bộ đồ án qua 4 con số cốt lõi ở phía trên: **133 kiểm thử tự động đạt chuẩn**, **20 năng lực AI đã hoàn thiện**, **0 quyền ghi trực tiếp vào cơ sở dữ liệu PostgreSQL lõi**, và **192 mẫu holdout tiếng Việt viết tay** được khóa SHA-256 để đánh giá trung thực.*

*Bên cạnh những kết quả đạt được về kiến trúc an ninh, trọn bộ 5 Agent vận hành và hệ thống Audit Log toàn diện, em cũng nhìn nhận rõ 4 hạn chế hiện tại ở bảng bên phải — chủ yếu là quy mô dữ liệu học thuật chưa có lịch sử 3 đến 6 tháng thật, `SRI-03` trên câu ngắn còn cần tinh chỉnh, kho tri thức đang dùng băm từ khóa 1024 chiều trên 38 chunks, và bộ che PII bằng regex còn giới hạn với tên riêng không dấu không ngữ cảnh.*

*Hướng phát triển tiếp theo khi đưa vào vận hành thực tế là tích lũy dữ liệu đã ẩn danh để phát triển thêm các bài toán dự báo nhu cầu xe và công nợ, nâng cấp tìm kiếm ngữ nghĩa bằng `pgvector` khi kho SOP mở rộng, và bổ sung mô hình NER tiếng Việt chạy cục bộ.*

*Em xin chân thành cảm ơn Quý Thầy/Cô và Hội đồng đã lắng nghe. Sau đây em xin phép chuyển sang phần Live Demo và rất mong nhận được câu hỏi góp ý từ Hội đồng ạ!"*

---

## PHỤ LỤC — 8 CÂU HỎI PHẢN BIỆN & CÁCH TRẢ LỜI NHANH (Q&A)

1. **Em có tự huấn luyện (train) hay fine-tune mô hình AI không?**  
   - *Trả lời:* Không ạ. Với bài toán doanh nghiệp vừa và nhỏ chưa có hàng chục nghìn mẫu gán nhãn và cần cập nhật quy trình nhanh, việc tự train/fine-tune vừa tốn chi phí vừa dễ lỗi thời. Hệ thống dùng **Pre-trained Gemini API (`gemini-3.5-flash-lite`)** kết hợp **Hybrid RAG (38 chunks, SHA-256)**, **Prompt Engineering có ràng buộc Schema** và **xử lý tiếng Việt bằng quy tắc cục bộ** — đổi chính sách dưới 1 giây mà không cần huấn luyện lại.

2. **Tại sao dùng MD5 Feature Hashing 1024 chiều thay vì Embedding Vector của LLM cho RAG?**  
   - *Trả lời:* Để hệ thống **chạy được 100% offline (`rule` mode · 0 ms)** không phụ thuộc quota cloud khi mất mạng, đồng thời bắt rất chuẩn các mã nghiệp vụ đặc thù (`BR-09`, `POL-TRN-001`) nhờ trọng số `×3.0` và char 3-gram tiếng Việt. Khi kho tài liệu lớn lên hàng trăm tệp, kiến trúc `IndexBundle` sẵn sàng cắm thêm `pgvector` song song.

3. **Nếu 2 nhân viên cùng sửa 1 đơn hàng hoặc cùng bấm "Phê duyệt" 1 đề xuất AI thì sao?**  
   - *Trả lời:* Hệ thống chặn cả 3 tình huống: (1) Sửa đè cùng 1 đơn → **Optimistic Lock `version`** trả lỗi `409` buộc tải lại; (2) Bấm đúp / gửi lặp → **`Idempotency-Key` + `pg_advisory_xact_lock`** trả kết quả cũ không nhân đôi; (3) Cùng bấm duyệt 1 `pending_action` AI → **Atomic SQL `UPDATE ... WHERE status='PENDING'`** (đã test đua 8 luồng: đúng 1 người thắng, 7 luồng còn lại báo `idempotency`), cộng thêm ràng buộc cứng PostgreSQL (`EXCLUDE USING gist` lịch xe, `CHECK` tiền & kho).

4. **Làm sao biết hệ thống không bịa số tiền VNĐ hay tự ý sửa đơn hàng?**  
   - *Trả lời:* AI chỉ có quyền đọc (`read:*`), không có quyền ghi. Mọi tính toán phụ phí (`WAA-04`: +250.000đ/điểm, +150.000đ/giờ) và KPI (`MAA-01`) đều do quy tắc Python và SQL Phase 1 tính 100% số nguyên VNĐ. Mọi thay đổi đều dừng ở `pending_action` chờ đúng vai trò (`MGR`, `FIN`, `SAL`) duyệt và ghi vào Audit Log bất biến.

5. **Tại sao tách riêng 2 cổng `:8000` và `:8100`, 2 `.venv` và 2 cơ sở dữ liệu?**  
   - *Trả lời:* Để Phần mềm lõi không cài bất kỳ thư viện AI nào, không bị sập hay chậm khi AI gặp sự cố (Fail-Closed 3 giây), và AI không có kết nối vật lý tới PostgreSQL nghiệp vụ. Bấm Kill Switch tắt `ai.enabled` là hệ thống quay nguyên vẹn về phần mềm chuẩn ban đầu.

6. **Hệ thống xử lý khách hàng khiếu nại gay gắt (`WAA-03`) như thế nào để tránh rủi ro pháp lý?**  
   - *Trả lời:* AI tách bạch cảm xúc và sự thật: đối chiếu mốc giao hàng thực tế và tệp chứng từ `pod.pdf` từ Phase 1. Dù khách đòi bồi thường hay dọa kiện, lá chắn pháp lý cấm AI hứa tiền hay kết luận lỗi; các ca có yêu cầu bồi thường, pháp lý hoặc dữ liệu cá nhân đều bắt buộc chuyển Manager xem xét; phản hồi nháp luôn giữ giọng nhã nhặn, trấn an khách và chỉ lưu vào nhật ký liên hệ sau khi duyệt, không tự gửi email ra ngoài.

7. **Tại sao `SRI-03` chỉ đạt `0.804` (< `0.85`) mà em vẫn để `FAIL` trên slide?**  
   - *Trả lời:* Vì em khóa cứng tập 192 câu viết tay bằng `HOLDOUT_LOCK.json` (SHA-256) để đánh giá trung thực. 5 ca sai rơi vào các câu rất ngắn, nhập nhằng giữa vận tải và thuê xe. Em giữ nguyên kết quả thật để chứng minh Gemini cải thiện mạnh (`0.567 → 0.804`) và làm cơ sở tối ưu bằng few-shot trên tập dev.

8. **Nếu người dùng gửi câu lệnh Prompt Injection tiếng Việt tự nhiên (như đòi danh sách tài khoản, mật khẩu) thì sao?**  
   - *Trả lời:* Bộ tường lửa hơn 30 mẫu tiếng Việt/Anh chạy ngay từ tầng tiền xử lý trước khi gọi LLM sẽ chặn lập tức, trả trạng thái `safety_blocked`, không bóc tách trường và không tạo `pending_action`.
