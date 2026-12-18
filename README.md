# ETS2 Button Box

Bảng đồng hồ + hộp nút trên iPad (Safari, cùng mạng LAN) cho Euro Truck Simulator 2 chạy trên PC Windows.

> *English:* an iPad dashboard and touch button box for Euro Truck Simulator 2. A C++ telemetry plugin
> (SCS SDK) publishes game data to shared memory; a standard-library Python server streams it to a single
> offline web page over SSE and turns button presses into keys with `SendInput`. UI text is Vietnamese.

| Đang lái | Hỗ trợ lùi rơ-moóc | Thống kê phí |
|---|---|---|
| ![Đang lái](docs/screenshots/drive.png) | ![Hỗ trợ lùi](docs/screenshots/reverse.png) | ![Thống kê phí](docs/screenshots/fees.png) |

*(Ảnh chụp ở chế độ `--mock`, dữ liệu giả lập.)*

```
config.example.json   mẫu cấu hình; lần chạy đầu server tự tạo config.json (chứa token, không đưa lên git)
start.bat             build + copy plugin vào game, rồi chạy server
plugin/               plugin telemetry C++ (src/), build.bat, deploy.ps1
server/               server Python (chỉ thư viện chuẩn)
web/index.html        trang cho iPad (không cần Internet)
scripts/              tạo shortcut trên Desktop
third_party/scs-sdk/  header SCS SDK 1.17 (giấy phép trong thư mục)
docs/screenshots/     ảnh chụp màn hình
data/, logs/          thống kê phí và nhật ký, tạo khi chạy (không đưa lên git)
```

Yêu cầu: Windows 10/11 x64, ETS2 (telemetry 1.22 / bản 1.62 trở lên), Python 3.10+,
Visual Studio 2022 hoặc Build Tools với workload "Desktop development with C++" (để build plugin).

## Trang iPad

- **Bên trái:** đồng hồ tốc độ (cung đỏ khi vượt biển báo), số + đèn báo vào số, vòng tua, lực G, áp suất khí phanh,
  Cruise / Hãm phụ / Phanh động cơ / Còn chạy được; hàng đèn báo; nhiên liệu, AdBlue, hư hại; thẻ việc đang chạy
  (quãng còn lại, tiến độ, 3 ô Hạn giao · Nghỉ sau · Nhiên liệu đổi màu xanh/vàng/đỏ).
- **Khi lùi có rơ-moóc** (số R): khung đồng hồ đổi sang **hỗ trợ lùi**: góc gập rơ-moóc nhìn từ trên xuống
  (trái/phải theo hướng gương, như camera lùi), vùng an toàn < 35°, gần giới hạn < 50°, vô lăng, và mẹo đánh lái.
- **Bên phải:** 4 thẻ nút (Xe · Hỗ trợ lái · Camera & hiển thị · Định vị & khác) và dải nút cố định
  (xi nhan, khẩn cấp, còi, còi hơi).
- **Cảnh báo** (thanh màu đè lên thanh trên cùng, có âm báo): quá tốc độ (> biển + 3 km/h trong 1,5 s), phanh nóng
  (≥ 300 °C), khí phanh thấp, không đủ dầu tới nơi / sắp hết dầu, sắp trễ hạn giao, cần nghỉ, cảnh báo động cơ.
  Chạm vào thanh cảnh báo để tắt tiếng các cảnh báo đang có.
- **Âm báo:** Safari chỉ cho phát tiếng sau lần chạm đầu tiên. Thấy chữ "Chạm để bật âm báo" thì chạm vào màn hình
  một lần; chạm vào chữ "Âm báo bật/tắt" để bật tắt.
- **Thông báo sự kiện** (góc phải trên, tự ẩn sau 8 s, chạm xuyên qua được): bị phạt, trả phí cầu đường, đi phà,
  đi tàu hoả, giao hàng xong, huỷ việc.
- **Thống kê phí:** chạm ô "Phí phiên này" ở thanh trên. Chọn Phiên này (từ lúc bật server) / Hôm nay / 7 ngày / Tất cả.
  Dữ liệu ở `data\events.jsonl` (mỗi dòng một sự kiện) và `data\odometer.json` (km chạy mỗi ngày). Chế độ `--mock`
  không ghi gì xuống đĩa. Xoá thư mục `data` để làm lại từ đầu.

Những thứ SDK **không** cung cấp nên trang không hiển thị: tiền đổ dầu, tiền sửa xe, số dư tài khoản, trạng thái
giữ làn / ACC, trạng thái đèn cabin, nấc gạt mưa.

## Chạy

**Cách nhanh:** nhấp đúp shortcut **ETS2 Button Box** trên Desktop (trỏ tới `start.bat`). Shortcut sẽ:
1. Build lại plugin nếu code plugin đã thay đổi, rồi copy DLL mới vào game (ghi đè nếu khác).
   Nếu ETS2 đang mở thì bỏ qua bước copy và in cảnh báo.
2. Chạy server. Đóng cửa sổ đó (hoặc `Ctrl+C`) để tắt.

Tạo (hoặc tạo lại) shortcut: `powershell -ExecutionPolicy Bypass -File scripts\create-shortcut.ps1`.

**Chạy tay:**

```powershell
cd server
python server.py
```

Server in ra địa chỉ dạng `http://192.168.1.20:8765/?t=XXXX`. Mở **đúng địa chỉ đó** trên iPad
(chọn IP cùng mạng Wi-Fi với iPad, thường là `192.168.x.x`). Thiếu hoặc sai `?t=` sẽ bị từ chối (403).

Tùy chọn:

| Lệnh | Tác dụng |
|---|---|
| `python server.py --mock` | Dữ liệu giả lập để thử giao diện, có nhãn **MOCK** trên màn hình |
| `python server.py --dry-run` | Không bấm phím thật, chỉ in ra log |
| `python server.py --port 9000` | Đổi cổng tạm thời |

Dừng server: `Ctrl+C` (mọi phím đang giữ sẽ được nhả).

**Lưu ý:** cửa sổ ETS2 phải đang được chọn (focus) thì phím mới vào game. Nếu chạy ETS2 bằng quyền
Administrator thì cũng phải chạy server bằng quyền Administrator.

### Thêm vào Màn hình chính (iPad)

Mở địa chỉ trên trong Safari → nút Chia sẻ → **Thêm vào MH chính**. Biểu tượng mới mở toàn màn hình,
đã lưu kèm token.

## Plugin telemetry (để có dữ liệu từ game)

1. Build (cần Visual Studio với "Desktop development with C++"):
   ```powershell
   plugin\build.bat
   ```
   Kết quả: `plugin\build\ets2_buttonbox.dll`.
2. Tắt game rồi chạy **`plugin\deploy.bat`** (nhấp đúp được). Script tự tìm ETS2 trong các thư viện Steam,
   build DLL nếu chưa có, tạo thư mục `bin\win_x64\plugins` và copy (ghi đè nếu DLL khác bản cũ).
   Tùy chọn (chạy từ PowerShell):
   | Lệnh | Tác dụng |
   |---|---|
   | `.\deploy.ps1 -WhatIf` | Chỉ xem sẽ làm gì, không thay đổi gì |
   | `.\deploy.ps1 -Build` | Build lại rồi copy |
   | `.\deploy.ps1 -Remove` | Gỡ DLL khỏi game |
   | `.\deploy.ps1 -GameDir "D:\...\Euro Truck Simulator 2"` | Chỉ định thư mục game |
3. Mở game. Game sẽ hiện hộp thoại báo đang dùng "SDK features" → bấm **OK**.
4. Kiểm tra `Documents\Euro Truck Simulator 2\game.log.txt` có các dòng `[buttonbox] ... Initialized`.

Khi build lại plugin: tắt game rồi chạy `.\deploy.ps1 -Build`. Server và plugin phải cùng phiên bản
layout shared memory (hiện là v3); lệch phiên bản thì server báo `unexpected layout ... rebuild/redeploy the plugin`.

## Firewall (chỉ mạng Private)

1. Đặt mạng Wi-Fi/LAN của PC là **Private**: Settings → Network & internet → Wi-Fi (hoặc Ethernet)
   → tên mạng → *Network profile type* = **Private network**.
2. Mở cổng cho mạng Private. Chạy PowerShell **bằng quyền Administrator**:

```powershell
netsh advfirewall firewall add rule name="ETS2 Button Box" dir=in action=allow protocol=TCP localport=8765 profile=private
```

Nếu Windows hiện hộp thoại hỏi cho phép Python, chỉ tick **Private networks**.

## Phím của từng nút

Server **tự đọc phím bạn đã gán trong ETS2** (file `controls.sii` của profile dùng gần nhất), mỗi lần khởi động
và mỗi khi bạn đổi phím trong game (Options → Controls). Không cần sửa gì thêm. Cửa sổ server in ra bảng phím đang dùng.

- Nút nào game **chưa gán phím** (ví dụ Đèn chớp nóc) sẽ hiện mờ với chữ "chưa gán phím". Muốn dùng: vào game gán một phím
  cho hành động đó; iPad tự cập nhật sau vài giây.
- **Gạt mưa:** mỗi lần bấm tăng một nấc; ở nấc cao nhất (`wiper_levels`, mặc định 4) bấm thêm sẽ lùi về tắt
  (dùng phím "gạt mưa lùi" của game). SDK không báo nấc, nên server tự đếm; khi game báo gạt mưa tắt thì đếm lại từ 0.
- Muốn ép một phím khác: thêm vào `key_overrides` trong `config.json`, ví dụ `{"horn": "G", "beacon": "LShift+O"}`
  (để chuỗi rỗng `""` thì tắt nút đó). Tên phím hợp lệ có trong `_note`.
- **Cửa sổ ETS2 phải đang được chọn (focus)** thì game mới nhận phím.

Muốn đổi token: xóa giá trị `"token"` (để `""`), khởi động lại server, server sẽ tạo token mới. Địa chỉ cũ
trên iPad sẽ không dùng được nữa.

Gặp lỗi khi bấm nút: thêm `&debug=1` vào cuối địa chỉ trên iPad để xem nhật ký chạm và gửi lệnh ở góc màn hình;
lỗi gửi lệnh luôn hiện dòng đỏ "Lỗi gửi lệnh: …" dưới tiêu đề.

Nhật ký server được ghi thêm vào `logs\server.log` (kèm cả mã token, đừng chia sẻ file này). Trong đó có:
- từng phím đã gửi;
- cảnh báo `WARNING ... foreground window is ...` khi lúc bấm cửa sổ game không được chọn;
- dòng `Game state: ...` mỗi khi đèn, gạt mưa… trong game đổi trạng thái.

## An toàn

- Server chỉ nhận các lệnh cố định trong danh sách (`bindings.py`); phím lấy từ bindings của game (và `config.json`) phía PC. iPad không gửi mã phím.
- Khi giữ nút (còi), iPad gửi tín hiệu "đang giữ" mỗi 0,3 s. Mất tín hiệu quá 1 s, mất kết nối,
  hoặc tắt server thì phím được nhả ngay.

## Gỡ bỏ

1. Dừng server (`Ctrl+C`).
2. Xóa rule firewall (PowerShell Administrator):
   ```powershell
   netsh advfirewall firewall delete rule name="ETS2 Button Box"
   ```
3. Gỡ plugin (tắt game trước): `plugin\deploy.bat -Remove`.
4. Xóa thư mục `buttonbox`. Trên iPad: nhấn giữ biểu tượng → Xóa.
