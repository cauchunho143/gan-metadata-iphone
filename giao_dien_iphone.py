# -*- coding: utf-8 -*-
"""GIAO DIỆN TOOL GẮN METADATA IPHONE - chạy file chay.bat (Windows) hoặc chay_mac.command (Mac) để mở."""

import datetime
import json
import os
import queue
import random
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import bieu_tuong
import cap_nhat
import xu_ly_meta as xl
from xu_ly_anh import xuat_anh

LOC_ANH = ("Ảnh", " ".join("*" + d for d in xl.DUOI_ANH))
LOC_VIDEO = ("Video", " ".join("*" + d for d in xl.DUOI_VIDEO))
LOC_TAT_CA = ("Ảnh và video", LOC_ANH[1] + " " + LOC_VIDEO[1])

try:  # kéo thả cần thư viện tkinterdnd2 (chay.bat tự cài)
    from tkinterdnd2 import DND_FILES, TkinterDnD
    CO_KEO_THA = True
except ImportError:
    CO_KEO_THA = False

if sys.platform.startswith("win"):  # chữ nét hơn trên màn hình Windows
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

FILE_CAI_DAT = os.path.join(xl.THU_MUC_TOOL, "cai_dat.json")
TU_CHON_IOS = "Tự chọn hợp máy"
THU_MUC_CON = "da_gan_iphone"
MAC_DINH = {
    "iphone_model": "Ngẫu nhiên", "ios": TU_CHON_IOS,
    "ca_lo": False,                 # cả lô dùng chung 1 máy, giờ + số IMG tăng dần
    "lui_min": 0, "lui_max": 2, "gio_min": 8, "gio_max": 22,
    "xoa_dau_vet": True,            # xoá chữ ký x264/x265/Lavc
    "ngay_file": True, "kiem_tra": True, "canh_goc": False,
    "chuyen_jpg": False, "chat_luong_jpg": 85,   # chuyển ảnh sang JPG cho nhẹ
    "tat_tieng": False,             # xuất video không tiếng
    "so_ban": 1, "dinh_dang": "mov", "dat_ten": xl.KIEU_TEN[2],
}
COT = (("ten", "Tên file", 260), ("hinh", "Hình", 170), ("thiet_bi", "Thiết bị / phần mềm", 190),
       ("dau_vet", "Metadata / chữ ký", 155), ("ket_qua", "Kết quả", 110))


class UngDung:
    def __init__(self, root):
        self.root = root
        bieu_tuong.gan(root)
        root.title(f"Gắn metadata iPhone • Ảnh và video • v{cap_nhat.PHIEN_BAN}")
        root.geometry("1000x1000")
        root.minsize(860, 720)
        self.ds_file = []           # đường dẫn ảnh / video theo thứ tự
        self.file_ra = {}            # đường dẫn gốc -> danh sách file đã xuất
        self.hang_doi = queue.Queue()
        self.can_doc = queue.Queue()
        self.dang_chay = False
        self.yeu_cau_dung = False
        self.bien = {}
        self.ds_loi = []             # các bản chưa xuất được ở lô gần nhất
        self.lo_loi = None           # (nơi lưu, cài đặt) của lô đó
        self.ban_moi = None          # thông tin bản mới trên GitHub
        self.dang_cap_nhat = False
        self.ffmpeg, self.ffprobe = xl.tim_lenh("ffmpeg"), xl.tim_lenh("ffprobe")

        cd = dict(MAC_DINH)
        try:
            with open(FILE_CAI_DAT, encoding="utf-8") as f:
                cd.update(json.load(f))
        except Exception:
            pass

        kieu = ttk.Style()
        kieu.configure("Treeview", rowheight=24)
        kieu.configure("To.TButton", font=("Segoe UI", 11, "bold"), padding=6)

        self._ve_dau_vao()
        self._ve_dau_ra(cd)
        self._ve_tuy_chinh(cd)
        self._ve_chay()
        threading.Thread(target=self._doc_nen, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.dong)
        root.after(100, self._doc_hang_doi)
        if cap_nhat.KHO:
            self.kiem_tra_cap_nhat(tu_dong=True)
        if not self.ffmpeg or not self.ffprobe:
            self.ghi("Có thể xử lý ảnh ngay. Để xử lý video, cần thêm ffmpeg và ffprobe vào thư mục tool hoặc PATH.")

    # ================= 1. ĐẦU VÀO =================
    def _ve_dau_vao(self):
        khung = ttk.LabelFrame(self.root, text=" 1. Ảnh và video đầu vào ", padding=8)
        khung.pack(fill="both", expand=True, padx=10, pady=(10, 5))
        goi_y = ("Kéo thả hoặc thêm" if CO_KEO_THA else "Thêm") + (
            " ảnh (JPG, PNG, WebP, HEIC), video hoặc thư mục. Bấm đúp một dòng để xem metadata.")
        ttk.Label(khung, text=goi_y, foreground="#555").pack(anchor="w")

        o = ttk.Frame(khung)
        o.pack(fill="both", expand=True, pady=4)
        self.bang = ttk.Treeview(o, columns=[c[0] for c in COT], show="headings",
                                 selectmode="extended", height=8)
        for ma, ten, rong in COT:
            self.bang.heading(ma, text=ten)
            self.bang.column(ma, width=rong, anchor="w", stretch=(ma == "ten"))
        self.bang.tag_configure("canh_bao", foreground="#b36b00")
        self.bang.tag_configure("loi", foreground="#c00000")
        self.bang.tag_configure("xong", foreground="#1a7f37")
        thanh = ttk.Scrollbar(o, orient="vertical", command=self.bang.yview)
        self.bang.configure(yscrollcommand=thanh.set)
        self.bang.pack(side="left", fill="both", expand=True)
        thanh.pack(side="right", fill="y")
        self.bang.bind("<Double-1>", lambda e: self.xem_meta())
        self.bang.bind("<Delete>", lambda e: self.xoa_chon())

        nut = ttk.Frame(khung)
        nut.pack(fill="x")
        ttk.Button(nut, text="+ Thêm ảnh", command=self.them_anh).pack(side="left", padx=(0, 5))
        ttk.Button(nut, text="+ Thêm video", command=self.them_video).pack(side="left")
        ttk.Button(nut, text="+ Thêm thư mục", command=self.them_thu_muc).pack(side="left", padx=5)
        ttk.Button(nut, text="Xoá dòng chọn", command=self.xoa_chon).pack(side="left")
        ttk.Button(nut, text="Xoá hết", command=self.xoa_het).pack(side="left", padx=5)
        ttk.Button(nut, text="🔍 Xem metadata", command=self.xem_meta).pack(side="left", padx=(15, 0))
        ttk.Button(nut, text="Kiểm tra file…", command=self.kiem_tra_file).pack(side="left", padx=5)
        self.lbl_dem = ttk.Label(nut, text="0 file")
        self.lbl_dem.pack(side="right")

        if CO_KEO_THA:
            for w in (self.bang, khung):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", lambda e: self.them(self.root.tk.splitlist(e.data)))

    def them(self, duong_dan):
        if self.dang_chay:
            self.ghi("Hãy đợi lô hiện tại hoàn tất trước khi thêm file.")
            return
        moi = 0
        for v in xl.gom_file(duong_dan):
            v = os.path.normpath(v)
            if v in self.ds_file:
                continue
            self.ds_file.append(v)
            self.bang.insert("", "end", iid=v, values=(os.path.basename(v), "đang đọc...", "", "", ""))
            self.can_doc.put(v)
            moi += 1
        self._dem()
        if not moi and duong_dan:
            self.ghi("Không có file mới. Hỗ trợ JPG, PNG, WebP, HEIC và MP4, MOV, MKV, AVI, WebM, M4V.")

    def _dem(self):
        anh = sum(xl.la_anh(p) for p in self.ds_file)
        self.lbl_dem.config(text=f"{anh} ảnh · {len(self.ds_file) - anh} video")

    def _doc_nen(self):
        """Đọc thông tin file ở luồng phụ để giao diện không bị đơ."""
        while True:
            v = self.can_doc.get()
            try:
                self.hang_doi.put(("thong_tin", v, xl.doc_thong_tin(v, self.ffprobe), ""))
            except Exception as e:
                self.hang_doi.put(("thong_tin", v, None, str(e)))

    def _hien_thong_tin(self, v, tt, loi):
        if not self.bang.exists(v):
            return
        if tt is None:
            self.bang.item(v, values=(os.path.basename(v), "không đọc được", loi, "", ""), tags=("loi",))
            return
        if tt.get("anh"):
            hinh = f"{tt['codec']} {tt['rong']}×{tt['cao']}"
            self.bang.item(v, values=(os.path.basename(v), hinh, tt["thiet_bi"], tt["nhan"],
                                      self.bang.set(v, "ket_qua")))
            return
        hinh = f"{tt['codec']} {tt['rong']}x{tt['cao']} {tt['fps']:g}fps"
        if not tt["giong_iphone"]:
            hinh = "⚠ " + hinh
        dau_vet = ", ".join(tt["dau_vet"]) if tt["dau_vet"] else "chưa thấy"
        self.bang.item(v, values=(os.path.basename(v), hinh, tt["thiet_bi"], dau_vet,
                                  self.bang.set(v, "ket_qua")),
                       tags=(() if tt["giong_iphone"] else ("canh_bao",)))

    def them_anh(self):
        self.them(filedialog.askopenfilenames(title="Chọn ảnh", filetypes=[LOC_ANH, LOC_TAT_CA]))

    def them_video(self):
        files = filedialog.askopenfilenames(
            title="Chọn video", filetypes=[LOC_VIDEO, LOC_TAT_CA])
        self.them(files)

    def them_thu_muc(self):
        d = filedialog.askdirectory(title="Chọn thư mục chứa ảnh hoặc video")
        if d:
            self.them([d])

    def xoa_chon(self):
        if self.dang_chay:
            return
        for v in self.bang.selection():
            self.bang.delete(v)
            self.ds_file.remove(v)
            self.file_ra.pop(v, None)
        self._dat_loi([d for d in self.ds_loi if d["vao"] in self.ds_file], self.lo_loi)
        self._dem()

    def xoa_het(self):
        if self.dang_chay:
            return
        self.bang.delete(*self.bang.get_children())
        self.ds_file.clear()
        self.file_ra.clear()
        self._dat_loi([], None)
        self._dem()

    # ---- xem metadata ----
    def xem_meta(self):
        chon = self.bang.selection()
        if not chon:
            messagebox.showinfo("Xem metadata", "Chọn một ảnh hoặc video trong bảng trước.")
            return
        v = chon[0]
        ds = [("File gốc", v)] + [("Bản đã đổi", p) for p in self.file_ra.get(v, []) if os.path.exists(p)]
        self._cua_so_meta(ds)

    def kiem_tra_file(self):
        files = filedialog.askopenfilenames(
            title="Chọn file cần kiểm tra", filetypes=[LOC_TAT_CA, LOC_ANH, LOC_VIDEO])
        if files:
            self._cua_so_meta([("File", f) for f in files])

    def _cua_so_meta(self, ds):
        cs = tk.Toplevel(self.root)
        cs.title("Metadata")
        cs.geometry("760x620")
        so = ttk.Notebook(cs)
        so.pack(fill="both", expand=True, padx=8, pady=8)
        for nhan, p in ds:
            o = ttk.Frame(so)
            so.add(o, text=f"{nhan}: {os.path.basename(p)}"[:45])
            chu = tk.Text(o, wrap="word", font=("Consolas", 10))
            thanh = ttk.Scrollbar(o, command=chu.yview)
            chu.configure(yscrollcommand=thanh.set)
            chu.pack(side="left", fill="both", expand=True)
            thanh.pack(side="right", fill="y")
            try:
                chu.insert("end", xl.bao_cao(p, self.ffprobe))
            except Exception as e:
                chu.insert("end", f"Không đọc được: {e}")
            chu.configure(state="disabled")
        if len(ds) > 1:
            so.select(len(ds) - 1)

    # ================= 2. ĐẦU RA =================
    def _ve_dau_ra(self, cd):
        khung = ttk.LabelFrame(self.root, text=" 2. Nơi lưu kết quả ", padding=8)
        khung.pack(fill="x", padx=10, pady=5)
        dong = ttk.Frame(khung)
        dong.pack(fill="x")
        self.thu_muc_ra = tk.StringVar(value=cd.get("thu_muc_ra") or os.path.join(xl.THU_MUC_TOOL, "ket_qua"))
        self.o_ra = ttk.Entry(dong, textvariable=self.thu_muc_ra)
        self.o_ra.pack(side="left", fill="x", expand=True)
        self.nut_chon_ra = ttk.Button(dong, text="Chọn...", command=self.chon_ra)
        self.nut_chon_ra.pack(side="left", padx=5)
        ttk.Button(dong, text="Mở thư mục", command=self.mo_ra).pack(side="left")
        v = tk.BooleanVar(value=bool(cd["canh_goc"]))
        self.bien["canh_goc"] = v
        ttk.Checkbutton(khung, variable=v, command=self._doi_noi_luu,
                        text="Lưu cạnh file gốc (tự tạo thư mục con '" + THU_MUC_CON + "' trong thư mục của từng file)"
                        ).pack(anchor="w", pady=(6, 0))
        self._doi_noi_luu()
        if CO_KEO_THA:
            self.o_ra.drop_target_register(DND_FILES)
            self.o_ra.dnd_bind("<<Drop>>", self._tha_ra)

    def _doi_noi_luu(self):
        trang_thai = "disabled" if self.bien["canh_goc"].get() else "normal"
        self.o_ra.config(state=trang_thai)
        self.nut_chon_ra.config(state=trang_thai)

    def _tha_ra(self, e):
        p = self.root.tk.splitlist(e.data)[0]
        self.thu_muc_ra.set(p if os.path.isdir(p) else os.path.dirname(p))

    def chon_ra(self):
        d = filedialog.askdirectory(title="Chọn thư mục lưu kết quả")
        if d:
            self.thu_muc_ra.set(os.path.normpath(d))

    def mo_ra(self):
        d = self.thu_muc_ra.get().strip()
        if self.bien["canh_goc"].get():
            chon = self.bang.selection() or self.ds_file[:1]
            if not chon:
                return
            d = os.path.join(os.path.dirname(chon[0]), THU_MUC_CON)
        os.makedirs(d, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(d)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", d])

    # ================= 3. TUỲ CHỈNH =================
    def _o_so(self, cha, ten, cd, tu, den, buoc=1, rong=4):
        v = tk.StringVar(value=str(cd[ten]))
        self.bien[ten] = v
        return ttk.Spinbox(cha, textvariable=v, from_=tu, to=den, increment=buoc, width=rong)

    def _o_tich(self, cha, ten, chu, cd, hang, lenh=None):
        v = tk.BooleanVar(value=bool(cd[ten]))
        self.bien[ten] = v
        ttk.Checkbutton(cha, text=chu, variable=v, command=lenh).grid(
            row=hang, column=0, columnspan=2, sticky="w", pady=2)

    def _ve_tuy_chinh(self, cd):
        k = ttk.LabelFrame(self.root, text=" 3. Thông tin iPhone ", padding=8)
        k.pack(fill="x", padx=10, pady=5)
        k.columnconfigure(1, weight=1)
        h = 0
        f = ttk.Frame(k)
        f.grid(row=h, column=0, columnspan=2, sticky="w", pady=2)
        ttk.Label(f, text="Máy").pack(side="left")
        self.bien["iphone_model"] = tk.StringVar(value=cd["iphone_model"])
        cb_may = ttk.Combobox(f, textvariable=self.bien["iphone_model"], state="readonly", width=18,
                              values=["Ngẫu nhiên"] + list(xl.IPHONE))
        cb_may.pack(side="left", padx=(4, 12))
        cb_may.bind("<<ComboboxSelected>>", lambda e: self._cap_nhat_ios(chon_may=True))
        ttk.Label(f, text="iOS").pack(side="left")
        self.bien["ios"] = tk.StringVar(value=cd["ios"])
        self.cb_ios = ttk.Combobox(f, textvariable=self.bien["ios"], state="readonly", width=16)
        self.cb_ios.pack(side="left", padx=4)
        self._cap_nhat_ios()
        h += 1
        self._o_tich(k, "ca_lo", "Cả lô dùng chung một máy và phiên bản iOS, thời gian và số IMG tăng dần", cd, h)
        h += 1

        f = ttk.Frame(k)
        f.grid(row=h, column=0, columnspan=2, sticky="w", pady=2)
        for p in ("Ngày chụp / quay: lùi", ("lui_min", 0, 365), "→", ("lui_max", 0, 365),
                  "ngày    |    Giờ trong khoảng", ("gio_min", 0, 24), "→", ("gio_max", 0, 24), "giờ"):
            if isinstance(p, str):
                ttk.Label(f, text=p).pack(side="left", padx=2)
            else:
                self._o_so(f, p[0], cd, p[1], p[2]).pack(side="left", padx=2)
        h += 1
        ttk.Label(k, text="(0 → 0 ngày = hôm nay. Thời điểm chụp / quay luôn trước hiện tại.)",
                  foreground="#777").grid(row=h, column=0, columnspan=2, sticky="w", padx=(4, 0))
        h += 1
        self._o_tich(k, "xoa_dau_vet", "Xoá thêm XMP, chú thích trên ảnh và chữ ký x264 / x265 / Lavc trên video", cd, h)
        h += 1
        self._o_tich(k, "ngay_file", "Đặt ngày file theo ngày giờ chụp / quay đã chọn ở trên", cd, h)
        h += 1
        self._o_tich(k, "kiem_tra", "Kiểm tra sau khi xuất (EXIF và kích thước ảnh, quét chữ ký phần mềm trong cả video)", cd, h)
        h += 1
        f = ttk.Frame(k)
        f.grid(row=h, column=0, columnspan=2, sticky="w", pady=2)
        self.bien["chuyen_jpg"] = tk.BooleanVar(value=bool(cd["chuyen_jpg"]))
        ttk.Checkbutton(f, text="Chuyển tất cả ảnh (PNG, WebP, HEIC, JPEG) sang JPG cho nhẹ",
                        variable=self.bien["chuyen_jpg"]).pack(side="left")
        ttk.Label(f, text="Chất lượng:").pack(side="left", padx=(12, 2))
        self._o_so(f, "chat_luong_jpg", cd, 50, 95, 5).pack(side="left")
        h += 1
        self._o_tich(k, "tat_tieng", "Tắt tiếng video khi xuất (bỏ hẳn luồng tiếng)", cd, h)
        h += 1

        ttk.Separator(k).grid(row=h, column=0, columnspan=2, sticky="ew", pady=6)
        h += 1
        f = ttk.Frame(k)
        f.grid(row=h, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text="Bản mỗi file:").pack(side="left")
        self._o_so(f, "so_ban", cd, 1, 20).pack(side="left", padx=(2, 15))
        ttk.Label(f, text="Định dạng video:").pack(side="left")
        self.bien["dinh_dang"] = tk.StringVar(value=cd["dinh_dang"])
        ttk.Combobox(f, textvariable=self.bien["dinh_dang"], values=["mov", "mp4"],
                     state="readonly", width=5).pack(side="left", padx=(2, 15))
        ttk.Label(f, text="Đặt tên:").pack(side="left")
        self.bien["dat_ten"] = tk.StringVar(value=cd["dat_ten"] if cd["dat_ten"] in xl.KIEU_TEN else xl.KIEU_TEN[2])
        ttk.Combobox(f, textvariable=self.bien["dat_ten"], values=xl.KIEU_TEN,
                     state="readonly", width=22).pack(side="left", padx=2)
        ttk.Button(f, text="Về mặc định", command=self.ve_mac_dinh).pack(side="left", padx=15)
        ttk.Label(k, text="Ảnh giữ định dạng và dữ liệu hình nếu không chọn chuyển JPG. EXIF cũ (gồm GPS) được thay trên bản xuất.", foreground="#777").grid(
            row=h + 1, column=0, columnspan=2, sticky="w", pady=(4, 0))

    def _cap_nhat_ios(self, chon_may=False):
        """Danh sách iOS theo máy. Vừa chọn máy -> tự lấy bản mới nhất hợp với máy và ngày quay."""
        may = self.bien["iphone_model"].get()
        ds = xl.ios_hop_may(may) if may in xl.IPHONE else sorted(xl.IOS, key=xl._ver)
        self.cb_ios.config(values=[TU_CHON_IOS] + ds)
        if chon_may and may in xl.IPHONE:
            try:
                lui = max(float(self.bien[k].get()) for k in ("lui_min", "lui_max"))
            except (KeyError, ValueError):
                lui = 0
            som = datetime.datetime.now().astimezone() - datetime.timedelta(days=min(max(lui, 0), 365))
            self.bien["ios"].set(xl.ios_moi_nhat(may, som) or TU_CHON_IOS)
        elif chon_may or self.bien["ios"].get() not in ds:
            self.bien["ios"].set(TU_CHON_IOS)

    def ve_mac_dinh(self):
        for ten, v in self.bien.items():
            v.set(MAC_DINH[ten])
        self._cap_nhat_ios()
        self._doi_noi_luu()

    def lay_cai_dat(self):
        cd = {}
        for ten, v in self.bien.items():
            mac_dinh = MAC_DINH[ten]
            if isinstance(mac_dinh, bool):
                cd[ten] = bool(v.get())
            elif isinstance(mac_dinh, (int, float)):
                try:
                    cd[ten] = type(mac_dinh)(float(str(v.get()).replace(",", ".")))
                except ValueError:
                    raise ValueError(f"Ô số '{ten}' không hợp lệ: {v.get()}")
            else:
                cd[ten] = v.get()
        return cd

    def luu_cai_dat(self):
        try:
            cd = self.lay_cai_dat()
            cd["thu_muc_ra"] = self.thu_muc_ra.get().strip()
            with open(FILE_CAI_DAT, "w", encoding="utf-8") as f:
                json.dump(cd, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    # ================= 4. CHẠY =================
    def _ve_chay(self):
        k = ttk.Frame(self.root, padding=(10, 5))
        k.pack(fill="both", expand=True)
        nut = ttk.Frame(k)
        nut.pack(fill="x")
        self.nut_chay = ttk.Button(nut, text="▶  BẮT ĐẦU", style="To.TButton", command=self.bat_dau)
        self.nut_chay.pack(side="left")
        self.nut_dung = ttk.Button(nut, text="■  DỪNG", style="To.TButton",
                                   command=self.dung, state="disabled")
        self.nut_dung.pack(side="left", padx=8)
        self.nut_lai = ttk.Button(nut, text="Chạy lại file lỗi", command=self.chay_lai_loi, state="disabled")
        self.nut_lai.pack(side="left")
        self.lbl_trang_thai = ttk.Label(nut, text="Sẵn sàng")
        self.lbl_trang_thai.pack(side="left", padx=10)
        self.nut_cap_nhat = ttk.Button(nut, text="Kiểm tra cập nhật", command=self.bam_cap_nhat)
        self.nut_cap_nhat.pack(side="right")

        dem = ttk.Frame(k)
        dem.pack(fill="x", pady=(8, 0))
        self.lbl_dem_lo = {}
        for ma, mau in (("ok", "#1a7f37"), ("loi", "#c00000"), ("con", "#555555")):
            self.lbl_dem_lo[ma] = tk.Label(dem, font=("Segoe UI", 14, "bold"), fg=mau)
            self.lbl_dem_lo[ma].pack(side="left", padx=(0, 28))
        self._hien_dem(0, 0, 0)

        self.tien_do = ttk.Progressbar(k, maximum=100)
        self.tien_do.pack(fill="x", pady=(8, 0))

        o = ttk.Frame(k)
        o.pack(fill="both", expand=True, pady=(8, 0))
        self.nhat_ky = tk.Text(o, height=7, state="disabled", wrap="word", font=("Consolas", 9))
        thanh = ttk.Scrollbar(o, command=self.nhat_ky.yview)
        self.nhat_ky.configure(yscrollcommand=thanh.set)
        self.nhat_ky.pack(side="left", fill="both", expand=True)
        thanh.pack(side="right", fill="y")

    def _hien_dem(self, ok, loi, tong):
        """Bộ đếm lớn: thành công / thất bại / còn lại của cả lô."""
        self.lbl_dem_lo["ok"].config(text=f"✔ Thành công: {ok}/{tong}")
        self.lbl_dem_lo["loi"].config(text=f"✘ Thất bại: {loi}/{tong}", fg="#c00000" if loi else "#999999")
        self.lbl_dem_lo["con"].config(text=f"Còn lại: {tong - ok - loi}")

    def ghi(self, chu):
        self.nhat_ky.configure(state="normal")
        self.nhat_ky.insert("end", chu + "\n")
        self.nhat_ky.see("end")
        self.nhat_ky.configure(state="disabled")

    # ---- cập nhật ----
    def bam_cap_nhat(self):
        if self.ban_moi:
            self.hoi_cap_nhat()
        else:
            self.kiem_tra_cap_nhat()

    def kiem_tra_cap_nhat(self, tu_dong=False):
        self.nut_cap_nhat.config(state="disabled")

        def lam():
            try:
                self.hang_doi.put(("ban_moi", cap_nhat.kiem_tra(), "", tu_dong))
            except Exception as e:   # không có mạng thì vẫn dùng tool bình thường
                self.hang_doi.put(("ban_moi", None, str(e), tu_dong))
        threading.Thread(target=lam, daemon=True).start()

    def _nhan_ban_moi(self, tt, loi, tu_dong):
        self.nut_cap_nhat.config(state="normal")
        if tt:
            self.ban_moi = tt
            self.nut_cap_nhat.config(text=f"⬆ Cập nhật bản {tt['phien_ban']}")
            self.ghi(f"Có bản mới {tt['phien_ban']} (đang dùng {cap_nhat.PHIEN_BAN}).")
            if not self.dang_chay:
                self.hoi_cap_nhat()
        elif loi:
            self.ghi(f"Chưa kiểm tra được bản mới: {loi}")
            if not tu_dong:
                messagebox.showwarning("Cập nhật", f"Chưa kiểm tra được bản mới.\n{loi}")
        elif not tu_dong:
            messagebox.showinfo("Cập nhật", f"Bạn đang dùng bản mới nhất ({cap_nhat.PHIEN_BAN}).")

    def hoi_cap_nhat(self):
        """Trả về True nếu được dùng tiếp bản hiện tại."""
        if self.dang_chay or self.dang_cap_nhat:
            self.ghi("Hãy đợi việc đang chạy hoàn tất rồi cập nhật.")
            return False
        tt = self.ban_moi
        chu = (f"Đã có bản {tt['phien_ban']}, bạn đang dùng bản {cap_nhat.PHIEN_BAN}.\n\n"
               f"{str(tt.get('ghi_chu') or '')[:600]}\n\nCập nhật ngay? Cài đặt được giữ nguyên, tool sẽ tự mở lại.")
        if messagebox.askyesno("Cần cập nhật" if tt.get("bat_buoc") else "Có bản mới", chu):
            self.dang_cap_nhat = True
            self.nut_cap_nhat.config(state="disabled")
            self.nut_chay.config(state="disabled")
            self.lbl_trang_thai.config(text="Đang cập nhật...")

            def lam():
                try:
                    cap_nhat.cai(tt)
                    self.hang_doi.put(("cap_nhat_xong", ""))
                except Exception as e:
                    self.hang_doi.put(("cap_nhat_xong", str(e) or type(e).__name__))
            threading.Thread(target=lam, daemon=True).start()
            return False
        return not tt.get("bat_buoc")

    def _cap_nhat_xong(self, loi):
        self.dang_cap_nhat = False
        self.nut_cap_nhat.config(state="normal")
        self.nut_chay.config(state="normal")
        self.lbl_trang_thai.config(text="Sẵn sàng")
        if loi:
            self.ghi(f"✘ Cập nhật lỗi, vẫn giữ bản cũ: {loi}")
            messagebox.showerror("Cập nhật lỗi", f"Bản cũ vẫn được giữ.\n{loi}")
            return
        self.luu_cai_dat()
        self.root.destroy()
        self.mo_lai()

    @staticmethod
    def mo_lai():
        if sys.platform.startswith("win"):   # qua chay.bat để cài thêm thư viện nếu bản mới cần
            os.startfile(os.path.join(xl.THU_MUC_TOOL, "chay.bat"))
        else:
            subprocess.Popen(["/bin/bash", os.path.join(xl.THU_MUC_TOOL, "chay_mac.command")], start_new_session=True)

    def bat_dau(self):
        if self.dang_chay or self.dang_cap_nhat:
            return
        if self.ban_moi and self.ban_moi.get("bat_buoc") and not self.hoi_cap_nhat():
            return
        if not self.ds_file:
            messagebox.showwarning("Chưa có file", "Hãy thêm ảnh hoặc video trước.")
            return
        if (not self.ffmpeg or not self.ffprobe) and not any(xl.la_anh(v) for v in self.ds_file):
            messagebox.showerror("Thiếu FFmpeg", "Để xử lý video, hãy cài ffmpeg và ffprobe hoặc chép cả hai vào thư mục tool.")
            return
        try:
            cd = self.lay_cai_dat()
            if not 1 <= cd["so_ban"] <= 20:
                raise ValueError("Số bản mỗi file phải từ 1 đến 20.")
            if not all(0 <= cd[k] <= 365 for k in ("lui_min", "lui_max")):
                raise ValueError("Số ngày phải từ 0 đến 365.")
            if not all(0 <= cd[k] <= 24 for k in ("gio_min", "gio_max")):
                raise ValueError("Giờ phải từ 0 đến 24.")
            if not 50 <= cd["chat_luong_jpg"] <= 95:
                raise ValueError("Chất lượng JPG phải từ 50 đến 95.")
            xl.ke_hoach_lo(cd, 1)   # báo ngay nếu ngày giờ và iOS không thể khớp nhau
        except (ValueError, OverflowError) as e:
            messagebox.showerror("Lỗi cài đặt", str(e))
            return
        ra = self.thu_muc_ra.get().strip()
        if not cd["canh_goc"]:
            if not ra:
                messagebox.showwarning("Thiếu thư mục", "Chọn thư mục lưu kết quả.")
                return
            try:
                os.makedirs(ra, exist_ok=True)
            except OSError as e:
                messagebox.showerror("Không tạo được thư mục", str(e))
                return
        self.luu_cai_dat()
        self._dat_loi([], None)
        self._khoi_dong(list(self.ds_file), ra, cd)

    def _dat_loi(self, ds, lo):
        self.ds_loi, self.lo_loi = ds, lo
        self.nut_lai.config(text="Chạy lại file lỗi" + (f" ({len(ds)})" if ds else ""),
                            state="normal" if ds and not self.dang_chay else "disabled")

    def chay_lai_loi(self):
        """Chỉ xuất các bản còn thiếu, đúng cài đặt, ngày giờ và tên của lô trước."""
        if self.dang_chay or self.dang_cap_nhat or not self.ds_loi:
            return
        ra, cd = self.lo_loi[:2]
        self._khoi_dong(list(dict.fromkeys(d["vao"] for d in self.ds_loi)), ra, cd, list(self.ds_loi))

    def _khoi_dong(self, *viec):
        self.dang_chay, self.yeu_cau_dung = True, False
        self.nut_lai.config(state="disabled")
        self.nut_chay.config(state="disabled")
        self.nut_dung.config(state="normal")
        self.tien_do["value"] = 0
        threading.Thread(target=self._lam_viec, daemon=True, args=viec).start()

    def dung(self):
        self.yeu_cau_dung = True
        self.lbl_trang_thai.config(text="Đang dừng...")

    def _lam_viec(self, ds, ra, cd, lai=None):
        try:
            self._xu_ly_lo(ds, ra, cd, lai)
        except Exception as e:
            self.hang_doi.put(("log", f"✘ Lỗi xử lý: {e}"))
            self.hang_doi.put(("xong", "Có lỗi", lai or [], self.lo_loi if lai else None))

    def _xu_ly_lo(self, ds, ra, cd, lai=None):
        """lai = danh sách bản lỗi cần chạy lại (None = chạy cả lô mới)."""
        gui = self.hang_doi.put
        cd = dict(cd, iphone=True, xoa_meta=True, xoa_sei=cd["xoa_dau_vet"], ma_hoa_am=cd["xoa_dau_vet"])
        so_ban = max(1, int(cd["so_ban"]))
        ban = {v: [d for d in lai if d["vao"] == v] if lai else
               [{"vao": v, "k": k, "co_dinh": None, "file_ra": None} for k in range(1, so_ban + 1)] for v in ds}
        tong = sum(map(len, ban.values()))
        ds_loi, da_lam = [], set()
        dung = lambda: self.yeu_cau_dung
        # chạy lại: đếm tiếp trên cả lô cũ, file chưa chạy lại vẫn tính là thất bại
        tong_lo, ok_cu = self.lo_loi[2:] if lai else (tong, 0)

        def bao_dem():
            ok = xong - loi
            gui(("dem", ok_cu + ok, len(lai) - ok if lai else loi, tong_lo))
        xong = loi = sot = 0
        da_dung = set()
        bao_dem()
        gui(("log", f"Chạy lại {tong} file lỗi" if lai else
                    f"Bắt đầu: {len(ds)} file × {so_ban} bản = {tong} file"))
        lo, da_doc = None, {}

        def doc(p):
            tt = xl.doc_thong_tin(p, self.ffprobe)
            return xl.bo_tieng(tt) if cd["tat_tieng"] and not xl.la_anh(p) else tt

        if cd["ca_lo"] and not lai:
            gui(("trang_thai", "Đang đọc độ dài video để xếp giờ quay..."))
            dai = []
            for p in ds:
                if self.yeu_cau_dung:
                    break
                try:
                    da_doc[p] = doc(p)
                    dai += [da_doc[p].get("thoi_luong", 0)] * so_ban
                except Exception:
                    pass   # vòng xử lý bên dưới sẽ báo lỗi file này
            may, ios, moc, bao = xl.ke_hoach_lo(cd, len(dai), dai) if dai else xl.ke_hoach_lo(cd, 1)
            if bao:
                gui(("log", "⚠ " + bao))
            lo = {"may": may, "ios": ios, "moc": moc, "thu_tu": 0, "so_img": random.randint(1000, 9500)}
            cd.update(iphone_model=may, ios=ios)   # chạy lại file lỗi vẫn dùng đúng máy này
            gui(("log", f"Cả lô dùng chung: {may} iOS {ios}"))
        for vao in ds:
            if self.yeu_cau_dung:
                break
            ten = os.path.basename(vao)
            anh = xl.la_anh(vao)
            duoi = cd["dinh_dang"]
            if anh:
                duoi = "jpg" if cd["chuyen_jpg"] else os.path.splitext(vao)[1][1:]
            cd_file = dict(cd, dinh_dang=duoi)
            thu_muc = os.path.join(os.path.dirname(vao), THU_MUC_CON) if cd["canh_goc"] else ra
            try:
                if not anh and (not self.ffmpeg or not self.ffprobe):
                    raise ValueError("Video cần ffmpeg và ffprobe")
                tt = da_doc.get(vao) or xl.thu_lai(doc, vao, dung=dung)
                os.makedirs(thu_muc, exist_ok=True)
            except Exception as e:
                gui(("log", f"✘ {ten}: {self._ly_do(e)}"))
                gui(("ket_qua", vao, "✘ lỗi đọc", "loi"))
                for d in ban[vao]:
                    da_lam.add((vao, d["k"]))
                    ds_loi.append(dict(d, ly_do=self._ly_do(e)))
                loi += len(ban[vao])
                xong += len(ban[vao])
                gui(("tien_do", xong / tong * 100))
                bao_dem()
                continue
            thanh_cong = 0
            for d in ban[vao]:
                if self.yeu_cau_dung:
                    break
                k, bao, co_dinh, file_ra = d["k"], "", d["co_dinh"], d["file_ra"]
                if lo:
                    co_dinh = (lo["may"], lo["ios"], lo["moc"][min(lo["thu_tu"], len(lo["moc"]) - 1)])
                    lo["thu_tu"] += 1
                try:
                    if not co_dinh:
                        *co_dinh, bao = xl.chon_bo(cd, 0 if anh else tt["thoi_luong"])
                    may, ios, luc = co_dinh
                    if bao:
                        gui(("log", f"⚠ {ten}: {bao}"))
                    if d.get("do") and os.path.exists(file_ra):
                        xl.thu_lai(os.remove, file_ra, dung=dung)
                    if file_ra and not os.path.exists(file_ra):
                        da_dung.add(file_ra.lower())   # giữ tên đã dành từ lần trước
                    elif lo and cd["dat_ten"] == xl.KIEU_TEN[2]:
                        file_ra, so = xl.ten_img_lien(thu_muc, lo["so_img"], duoi, da_dung)
                        lo["so_img"] = so + random.randint(1, 4)
                    else:
                        file_ra = xl.ten_file_ra(vao, thu_muc, cd_file, k, so_ban, da_dung)
                    ten_ra = os.path.basename(file_ra)
                    gui(("trang_thai", f"Đang xử lý {xong + 1}/{tong}: {ten} → {ten_ra}"))
                    if anh:
                        xuat_anh(vao, file_ra, tt, may, ios, luc, cd["xoa_dau_vet"], cd["kiem_tra"],
                                 cd["chat_luong_jpg"] if cd["chuyen_jpg"] else None, dung)
                        mo_ta = f"{may} iOS {ios} {luc:%d/%m/%Y %H:%M:%S}"
                        them = "   ✔ EXIF khớp" if cd["kiem_tra"] else ""
                        if cd["chuyen_jpg"]:
                            mo_ta += f"   {os.path.getsize(vao) / 1024:.0f} → {os.path.getsize(file_ra) / 1024:.0f} KB"
                    else:
                        mo_ta, con = self._xuat_video(vao, file_ra, tt, cd, co_dinh, xong, tong)
                        them = ""
                        if con:
                            sot += 1
                            them = "   ⚠ còn: " + ", ".join(con)
                        elif cd["kiem_tra"]:
                            them = "   ✔ đúng metadata, đủ thời lượng, không thấy chữ ký"
                    if cd["ngay_file"] and not xl.dat_ngay_file(file_ra, luc.timestamp()):
                        them += "   ⚠ chưa đặt được ngày file"
                    thanh_cong += 1
                    self.file_ra.setdefault(vao, []).append(file_ra)
                    gui(("log", f"✔ {ten_ra}   {mo_ta}{them}"))
                except Exception as e:
                    if self.yeu_cau_dung:
                        break
                    loi += 1
                    # file bị giữ quá lâu thì bản dở cũng chưa xoá được -> nhớ lại để xoá khi chạy lại
                    do = bool(file_ra) and not isinstance(e, FileExistsError) and os.path.exists(file_ra)
                    if do:
                        gui(("log", f"   ⚠ Chưa xoá được bản dở {os.path.basename(file_ra)}, đừng dùng file này"))
                    ds_loi.append(dict(d, co_dinh=co_dinh, file_ra=file_ra, do=do, ly_do=self._ly_do(e)))
                    gui(("log", f"✘ {ten} (bản {k}): {self._ly_do(e)}"))
                da_lam.add((vao, k))
                xong += 1
                gui(("tien_do", xong / tong * 100))
                bao_dem()
            thieu = sum(d["vao"] == vao for d in ds_loi)
            if thanh_cong:
                du = so_ban - thieu if lai else thanh_cong
                gui(("ket_qua", vao, f"{'⚠' if thieu else '✔'} {du}/{so_ban}", "canh_bao" if thieu else "xong"))
            elif not self.yeu_cau_dung:
                gui(("ket_qua", vao, "✘ lỗi", "loi"))
        kt = "Đã dừng." if self.yeu_cau_dung else "XONG!"
        noi = f"thư mục '{THU_MUC_CON}' cạnh từng file" if cd["canh_goc"] else ra
        if lai:   # dừng giữa chừng: các bản chưa kịp chạy lại vẫn nằm trong danh sách lỗi
            ds_loi += [d for d in lai if (d["vao"], d["k"]) not in da_lam]
        gui(("log", f"{kt} Thành công {xong - loi}/{tong} file"
                    + (f" ({sot} file còn sót chữ ký)" if sot else "") + f". Lưu ở: {noi}"))
        if ds_loi:
            gui(("log", f"CÒN {len(ds_loi)} FILE LỖI, chưa có bản xuất (file gốc vẫn nguyên):"))
            for d in ds_loi:
                gui(("log", f"   • {os.path.basename(d['vao'])}" + (f" (bản {d['k']})" if so_ban > 1 else "")
                            + f": {d['ly_do']}"))
            gui(("log", "Bấm “Chạy lại file lỗi” để chỉ xuất các file này."))
        gui(("log", ""))
        gui(("xong", kt + (f" Còn {len(ds_loi)} file lỗi" if ds_loi else ""), ds_loi,
             (ra, cd, tong_lo, ok_cu + xong - loi)))

    @staticmethod
    def _ly_do(e):
        if isinstance(e, PermissionError):
            return (f"file đang bị chương trình khác giữ hoặc không có quyền: {os.path.basename(e.filename or '')}"
                    " (thử đóng thư mục kết quả, phần mềm xem video)")
        return str(e) or type(e).__name__

    def _xuat_video(self, vao, file_ra, tt, cd, co_dinh, xong, tong):
        gui = self.hang_doi.put
        lenh, mo_ta, luc = xl.tao_lenh(vao, file_ra, tt, cd, self.ffmpeg, co_dinh)
        ok, loi = xl.xuat(lenh, tt["thoi_luong"],
                          lambda r: gui(("tien_do", (xong + r) / tong * 100)),
                          lambda: self.yeu_cau_dung)
        dung = lambda: self.yeu_cau_dung
        try:
            if not ok:
                raise ValueError(loi or "FFmpeg không xuất được video")
            if tt["codec"] == "hevc" and (cd["xoa_sei"] or tt["dolby"]):
                xl.thu_lai(xl.don_hevc, file_ra, cd["xoa_sei"] and not tt["hdr"], tt["dolby"], dung=dung)
            xl.thu_lai(xl.va_file, file_ra, luc, dung=dung)
            may, ios, _ = co_dinh
            con = xl.thu_lai(xl.kiem_tra_video, file_ra, tt, may, ios, luc, self.ffprobe, loi, cd["kiem_tra"], dung=dung)
        except Exception:
            try:
                xl.thu_lai(os.remove, file_ra)   # không để lại file hỏng hoặc sai thông tin
            except OSError:
                pass
            raise
        if loi:
            gui(("log", f"   ⚠ FFmpeg cảnh báo, nên mở xem lại {os.path.basename(file_ra)}: {loi[-200:]}"))
        if tt["hdr"]:
            mo_ta += " | giữ " + ("Dolby Vision" if tt["dolby"] else "HDR")
        if cd["tat_tieng"]:
            mo_ta += " | không tiếng"
        return mo_ta, con

    def _doc_hang_doi(self):
        try:
            while True:
                goi = self.hang_doi.get_nowait()
                loai = goi[0]
                if loai == "log":
                    self.ghi(goi[1])
                elif loai == "trang_thai":
                    self.lbl_trang_thai.config(text=goi[1])
                elif loai == "dem":
                    self._hien_dem(*goi[1:])
                elif loai == "tien_do":
                    self.tien_do["value"] = goi[1]
                elif loai == "ban_moi":
                    self._nhan_ban_moi(*goi[1:])
                elif loai == "cap_nhat_xong":
                    self._cap_nhat_xong(goi[1])
                    if not goi[1]:
                        return   # cửa sổ đã đóng, bản mới đang mở
                elif loai == "thong_tin":
                    self._hien_thong_tin(*goi[1:])
                elif loai == "ket_qua":
                    _, v, chu, the = goi
                    if self.bang.exists(v):
                        self.bang.set(v, "ket_qua", chu)
                        self.bang.item(v, tags=(the,))
                elif loai == "xong":
                    self.dang_chay = False
                    self.nut_chay.config(state="normal")
                    self.nut_dung.config(state="disabled")
                    self.lbl_trang_thai.config(text=goi[1])
                    self._dat_loi(goi[2], goi[3])
        except queue.Empty:
            pass
        self.root.after(100, self._doc_hang_doi)

    def dong(self):
        if self.dang_cap_nhat:
            messagebox.showinfo("Đang cập nhật", "Hãy đợi cập nhật xong.")
            return
        if self.dang_chay and not messagebox.askyesno("Đang chạy", "Tool đang xử lý. Vẫn thoát?"):
            return
        self.yeu_cau_dung = True
        self.luu_cai_dat()
        self.root.destroy()


if __name__ == "__main__":
    bieu_tuong.truoc_khi_mo()
    root = TkinterDnD.Tk() if CO_KEO_THA else tk.Tk()
    UngDung(root)
    root.mainloop()
