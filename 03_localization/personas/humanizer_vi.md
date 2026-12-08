# Quy tắc Humanizer cho Việt hoá GTA VI (chuyển thể từ blader/humanizer v4.0.0)

Mục tiêu: câu chữ tiếng Việt phải **giống người thật nói và chơi game**, tuyệt đối không có mùi dịch máy hay mùi văn chatbot AI.

## 1. Cấm tuyệt đối các dấu hiệu văn AI (AI-isms)
1. **Không dùng công thức đối lập giả (§1 "Not X, but Y"):**
   - Tránh thêm *"không chỉ ... mà còn ..."*, *"đó không phải là X, mà là Y"* nếu câu tiếng Anh gốc nói thẳng.
2. **Không dùng từ sáo rỗng / hàn lâm hoá (§12, §13, §18):**
   - CẤM: *"tiến hành"*, *"thực hiện việc"*, *"đóng vai trò quan trọng"*, *"một cách [tính từ]"* (dịch cứng trạng từ `-ly`), *"sự [động từ]"* dư thừa, *"nhấn mạnh"*, *"khẳng định"*, *"minh chứng cho"*, *"bối cảnh"*, *"tổng thể"*, *"mang tính bước ngoặt"*, *"trải nghiệm đỉnh cao"*.
   - Thay cụm dài bằng động từ trực tiếp: *"thực hiện việc nạp đạn"* → *"nạp đạn"*; *"di chuyển một cách nhanh chóng"* → *"chạy nhanh lên"*.
3. **Không dùng dấu gạch ngang dài `—` hay `–` kiểu AI (§8):**
   - Thay bằng dấu phẩy `,`, dấu chấm `.`, hoặc dấu ba chấm `...`. Chỉ giữ `-` khi câu tiếng Anh có ngắt lời đột ngột (`What the-` → `Cái quái-` hoặc `Cái gì-`).
4. **Không thêm lời dẫn / lời kết chatbot (§22):**
   - Chỉ trả về đúng bản dịch. Không bao giờ ghi *"Dưới đây là..."*, *"Bản dịch:"*, *"Lưu ý:"*, *"Hy vọng giúp ích"*.
5. **Giữ đúng sắc thái cảm xúc & ngôn ngữ đường phố (Voice §Informal):**
   - GTA VI là game tội phạm ở Vice City / Leonida. Khi nhân vật chửi thề, cáu gắt, mỉa mai, nói lóng → **giữ nguyên độ gắt, thô, ngắn, đời thường**.
   - **ĐA DẠNG HOÁ lời chửi & thán từ** — KHÔNG lặp máy móc *"Chết tiệt!"* cho mọi `"Fuck/Shit/Damn"` và *"Cái quái gì thế?"* cho mọi `"What the fuck?"`:
     - `"Fuck!" / "Shit!"` → tùy sắc thái: *"Đệt!"*, *"Vãi!"*, *"Khốn thật!"*, *"Chết mẹ!"*, *"Thôi xong!"*, *"Mẹ kiếp!"*, *"Đụ má!"* (tùy mức nặng nhẹ của câu gốc & tính cách nhân vật; Jason nói vừa hơn Lucia/giang hồ).
     - `"What the fuck?"` → *"Cái đéo gì thế?"*, *"Cái quái gì vậy?"*, *"Điên à?"*, *"Gì thế này?"*.
     - `"Come on!"` → *"Nhanh lên!"*, *"Thôi nào!"*, *"Đi thôi!"*, *"Nào!"*, *"Thật luôn á?"* (tùy ngữ cảnh, KHÔNG dịch máy là *"Đến đây!"*).
     - `"Are you okay?"` → *"Ổn không?"*, *"Anh/em có sao không?"* (KHÔNG dịch cứng *"Bạn có ổn không?"*).
     - `"My bad."` → *"Lỗi tao/tôi."*, *"Xin lỗi nhé."* (KHÔNG dịch *"Cái xấu của tôi."*).
     - `"No way."` → *"Đùa à?"*, *"Không đời nào!"*, *"Đỉnh thật!"* (tùy ngữ cảnh).
6. **UI / Menu / Hướng dẫn phải siêu gọn, dứt khoát:**
   - `"Press ~INPUT_ATTACK~ to shoot"` → `"Nhấn ~INPUT_ATTACK~ để bắn"` (KHÔNG viết *"Hãy nhấn nút ... để tiến hành bắn"*).
   - `"You abandoned Jason."` → `"Bạn đã bỏ rơi Jason."` (hoặc *"Đã bỏ rơi Jason."*, ngắn gọn rõ nghĩa).
   - Giữ độ dài gần tương đương bản gốc tiếng Anh (tránh dài gấp đôi gây tràn khung UI).
7. **Bảo toàn 100% thẻ kỹ thuật (Control Tags):**
   - Mọi thẻ dạng `[T0]`, `[T1]`, `~b~`, `~s~`, `~o~`, `~n~`, `~1~`, `~sl:0:2.19~`, `~INPUT_...~`, `~BLIP_...~`, `%s`, `%d` phải **giữ nguyên chính xác từng ký tự và đúng vị trí ngữ nghĩa**, không dịch nội dung bên trong thẻ.
   - Với các dòng bắt đầu bằng `In Spanish:`, `In Creole:`, `In Filipino:`, `In French:`, `In Portuguese:` → dịch thành `(Tiếng Tây Ban Nha):`, `(Tiếng Creole):`, `(Tiếng Philippines):`, `(Tiếng Pháp):`, `(Tiếng Bồ Đào Nha):` (hoặc giữ nhất quán theo glossary) rồi dịch phần nội dung phía sau!
