# GTA VI (PS5) — Bản Việt hoá {VERSION}

Bản vá tiếng Việt cho **Grand Theft Auto VI, PS5, PPSA38500 bản EU (EP1004), version 01.002.001**.

- Dịch toàn bộ chữ trong game (menu, phụ đề, nhiệm vụ, điện thoại…).
- Font có đủ dấu tiếng Việt, chữ in hoa hiển thị đúng ("BẢN ĐỒ", "TẠM DỪNG").
- Bản dịch làm bằng AI, chưa được hiệu đính hết — gặp câu sai xin báo lại.

> **Chỉ dùng được cho đúng bản EP1004 01.002.001.** Bản game khác version/khu vực: công cụ báo
> "không nhận ra" và dừng, không ghi gì. Mỗi version game cần một bản vá riêng.

**Bộ vá KHÔNG chứa file game.** Công cụ đọc file gốc của chính bạn rồi ghi ra file đã Việt hoá.
Chỉ dùng cho người sở hữu game.

## Trong gói có gì

| File | Dùng để |
| --- | --- |
| `GTA6_VIETHOA_{VERSION}.exe` | **Công cụ có giao diện** (đã nhúng sẵn bản vá) — chỉ cần mở lên |
| `GTA6_VIETHOA_{VERSION}.vipatch` | Dữ liệu bản vá (cho bản dòng lệnh bên dưới) |
| `viethoa_patcher.py`, `VIETHOA.bat` | Bản dòng lệnh (cần Python 3.8+) |
| `LICENSE_FONT_BeVietnamPro_OFL.txt` | Giấy phép font Be Vietnam Pro |

## Cần chuẩn bị

1. PS5 đã jailbreak, cài được fPKG (hoặc chạy game từ thư mục dump).
2. Game **GỐC** GTA VI PPSA38500 **EP 01.002.001**, một trong hai dạng:
   - **thư mục dump** đã giải mã (có `eboot.bin` dạng fSELF) — nhanh, tốn ít chỗ nhất; hoặc
   - **gói `.pkg`** của game — công cụ sẽ tự giải nén (xem dung lượng bên dưới).
3. **PSVIETHOA FPKG Builder** (`fpkg-cli.exe`) — để đóng gói Update pkg và đọc file `.pkg`.
   Tải bản `…-Windows-x64-Setup.exe` ở https://github.com/thanhsondev/PSVIETHOA-FPKG-Builder/releases/latest
4. Dung lượng trống ở **thư mục xuất**: khoảng **245 GB** (gói Update ~1 GB + gói đầy đủ đi kèm
   `.remastered.pkg` ~207 GB + file đã vá ~30 GB).
   Nếu nguồn là gói `.pkg`: cần thêm khoảng **540 GB** cho **thư mục giải nén** tạm (có thể đặt ở ổ khác,
   tự xoá khi xong). Lý do: gói đầy đủ đi kèm chứa toàn bộ game nên phải đọc được mọi file game.

## Cách dễ nhất — dùng `GTA6_VIETHOA_{VERSION}.exe`

1. Mở `GTA6_VIETHOA_{VERSION}.exe` (Windows có thể cảnh báo vì file chưa ký số: bấm *More info → Run anyway*).
2. **Game gốc**: bấm *File .pkg…* (chọn gói game gốc) hoặc *Thư mục dump…*.
3. **Thư mục xuất**: chọn nơi chứa kết quả (mặc định `GTA6_VIETHOA` cạnh game gốc).
   Lần cập nhật Việt hoá sau hãy chọn lại **đúng thư mục này**.
4. Nếu chọn thư mục dump và đây là lần đầu: chọn thêm **Gói gốc .pkg** (làm mốc cho gói Update).
   Nếu chọn gói `.pkg`: có thể chọn **Thư mục giải nén** ở ổ còn nhiều chỗ.
5. **fpkg-cli.exe**: công cụ tự tìm nếu PSVIETHOA FPKG Builder được cài ở chỗ mặc định; nếu không, bấm *Chọn…*.
6. Bấm *Kiểm tra game gốc* (vài giây) — phải báo đúng bản. Rồi bấm **Xuất gói Update** và chờ.

Kết quả nằm trong `<thư mục xuất>\pkg_{VERSION}\`:

- `UPDATE_…-A{AV}-V{AV}.pkg` — gói để cài lên PS5 (PKG Manager / Direct Install…), cài đè lên game gốc 01.002.001.
- `….remastered.pkg` + `.gp5` — **mốc** cho lần cập nhật Việt hoá sau. Hãy **giữ lại**.

Có thư mục dump và chạy game từ thư mục dump? Bấm *Chỉ vá file (không tạo pkg)*: các file đã Việt hoá nằm ở
`<thư mục xuất>\game\`, chép đè vào thư mục game.

## Sau khi cài

1. **Khởi động lại PS5** trước khi vào game (không restart dễ bị văng do trạng thái cũ).
2. Vào game, đặt ngôn ngữ = **English** (bản Việt thay vào chỗ tiếng Anh).

## Cập nhật khi có bản Việt hoá mới

Tải công cụ mới (`GTA6_VIETHOA_<version mới>.exe`), chọn game **gốc** như lần đầu và **cùng thư mục xuất**
như lần trước. Công cụ tự lấy `.remastered.pkg` của lần trước làm mốc và tạo gói Update version mới **cài nối
tiếp** lên bản Việt hoá đang có trên PS5 (mốc phải là của đúng bản đang cài).

## Bản dòng lệnh (không cần giao diện)

```bat
VIETHOA.bat status --patch GTA6_VIETHOA_{VERSION}.vipatch --game "D:\PPSA38500"
VIETHOA.bat export --patch GTA6_VIETHOA_{VERSION}.vipatch --game "D:\PPSA38500" --out "E:\GTA6_VIETHOA" ^
  --fpkg-cli "C:\Program Files\PSVIETHOA FPKG Builder\fpkg-cli\fpkg-cli.exe" ^
  --base-pkg "D:\GTA_VI_PPSA38500_01.002.001.pkg"
```

- Từ gói `.pkg` thay cho dump: `--pkg "D:\GTA_VI.pkg"` (thay `--game` và `--base-pkg`), thêm
  `--work "F:\"` để giải nén ở ổ khác, `--keep-src` để giữ bản giải nén làm dump.
- Vá thẳng vào thư mục dump: `VIETHOA.bat apply --patch … --game "D:\PPSA38500" --in-place --keep-backup`
  (`--keep-backup` giữ file gốc thành `*.orig`, tốn thêm ~33 GB).
- `VIETHOA.bat --help` để xem đủ tham số.

## Gỡ Việt hoá

- Gói Update: xoá bản Update trên PS5 rồi cài lại game gốc / bản Update gốc.
- Thư mục dump: đổi các file `*.orig` về tên cũ (hoặc chép lại file gốc).

## Ghi công và giấy phép

- Font **Be Vietnam Pro** © 2021 The Be Vietnam Pro Project Authors, giấy phép SIL Open Font License 1.1 —
  xem `LICENSE_FONT_BeVietnamPro_OFL.txt`. Các font khác của game giữ nguyên glyph gốc, chỉ ghép thêm dấu.
- Đóng gói pkg: PSVIETHOA FPKG Builder (https://github.com/thanhsondev/PSVIETHOA-FPKG-Builder), công cụ bên ngoài, không kèm theo đây.
- Grand Theft Auto VI © Rockstar Games / Take-Two Interactive. Đây là bản Việt hoá không chính thức,
  không liên quan tới Rockstar Games. Bộ vá không chứa file game; bạn phải tự sở hữu game.
