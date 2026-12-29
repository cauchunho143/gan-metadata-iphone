# -*- coding: utf-8 -*-
"""Phần xử lý của tool ĐỔI METADATA (giao diện gọi vào file này). Không cần sửa file này.

Khác tool biến đổi video: KHÔNG mã hoá lại hình -> chạy rất nhanh, giữ nguyên 100% chất lượng.
"""

import datetime
import json
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading

from xu_ly_anh import DUOI_ANH, la_anh, doc_anh, bao_cao_anh, thu_lai

DUOI_VIDEO = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
THU_MUC_TOOL = os.path.dirname(os.path.abspath(__file__))
AN_CUA_SO = 0x08000000 if sys.platform.startswith("win") else 0  # không bật cửa sổ đen

KIEU_TEN = ["Giữ tên gốc", "Tên gốc + _meta", "Kiểu iPhone (IMG_1234)"]

CAI_DAT_MAC_DINH = {
    "xoa_meta": True,        # xoá metadata gốc
    "xoa_sei": True,         # xoá chữ ký bộ mã hoá trong luồng hình (x264, CapCut...)
    "ma_hoa_am": True,       # mã hoá lại âm thanh để xoá chữ ký "Lavc"
    "iphone": True, "iphone_model": "Ngẫu nhiên", "ios": "Tự chọn hợp máy",
    "lui_min": 0, "lui_max": 2,     # ngày quay lùi về trước (ngày)
    "gio_min": 8, "gio_max": 22,    # khung giờ quay
    "ngay_file": True,       # ngày tạo / ngày sửa của file = ngày giờ quay
    "kiem_tra": True,        # tự kiểm tra file sau khi xuất
    "canh_goc": False,       # lưu vào thư mục con 'da_doi_meta' cạnh video gốc
    "so_ban": 1,
    "dinh_dang": "mov",
    "dat_ten": KIEU_TEN[0],
}

# iPhone 11 trở lên và bản iOS thấp nhất mỗi máy chạy được (Apple: iOS 26 và 27 chạy trên iPhone 11 trở lên)
IPHONE = {
    "iPhone 11": "13.0", "iPhone 11 Pro": "13.0", "iPhone 11 Pro Max": "13.0",
    "iPhone SE (2nd generation)": "13.4",
    "iPhone 12 mini": "14.1", "iPhone 12": "14.1", "iPhone 12 Pro": "14.1", "iPhone 12 Pro Max": "14.1",
    "iPhone 13 mini": "15.0", "iPhone 13": "15.0", "iPhone 13 Pro": "15.0", "iPhone 13 Pro Max": "15.0",
    "iPhone SE (3rd generation)": "15.4",
    "iPhone 14": "16.0", "iPhone 14 Plus": "16.0", "iPhone 14 Pro": "16.0", "iPhone 14 Pro Max": "16.0",
    "iPhone 15": "17.0", "iPhone 15 Plus": "17.0", "iPhone 15 Pro": "17.0", "iPhone 15 Pro Max": "17.0",
    "iPhone 16": "18.0", "iPhone 16 Plus": "18.0", "iPhone 16 Pro": "18.0", "iPhone 16 Pro Max": "18.0",
    "iPhone 16e": "18.3",
    "iPhone 17": "26.0", "iPhone Air": "26.0", "iPhone 17 Pro": "26.0", "iPhone 17 Pro Max": "26.0",
    "iPhone 17e": "26.3",
    "iPhone 18 Pro": "27.0", "iPhone 18 Pro Max": "27.0", "iPhone Duo": "27.1",
}
# Bản iOS và ngày Apple phát hành (support.apple.com/100100). Có iOS mới thì thêm một dòng ở đây.
# Chỉ cần từ 26.2 vì tool cho lùi tối đa 365 ngày.
IOS_NGAY = {
    "26.2": (2025, 12, 12), "26.2.1": (2026, 1, 26), "26.3": (2026, 2, 11), "26.3.1": (2026, 3, 4),
    "26.4": (2026, 3, 24), "26.4.1": (2026, 4, 8), "26.4.2": (2026, 4, 22), "26.5": (2026, 5, 11),
    "26.5.1": (2026, 6, 1), "26.5.2": (2026, 6, 29), "26.6": (2026, 7, 27), "26.6.1": (2026, 8, 17),
    "26.6.2": (2026, 9, 8), "26.7": (2026, 9, 14), "26.7.1": (2026, 9, 28), "26.7.2": (2026, 10, 26),
    "26.7.3": (2026, 11, 9),
    "27.0": (2026, 9, 14), "27.0.1": (2026, 9, 28), "27.1": (2026, 10, 23), "27.2": (2026, 10, 26),
    "27.2.1": (2026, 11, 9), "27.3": (2026, 12, 14), "27.3.1": (2026, 12, 21),
}
IOS = list(IOS_NGAY)
# Bản chỉ phát hành cho một số máy
IOS_RIENG = {
    "26.5.1": ("iPhone 17", "iPhone 17 Pro", "iPhone 17 Pro Max", "iPhone 17e", "iPhone Air"),
    "27.1": ("iPhone Duo",),
}

# Chữ ký phần mềm hay sót lại trong file
DAU_VET = [b"Lavf", b"Lavc", b"x264", b"x265", b"FFMP", b"CapCut", b"capcut", b"HandBrake"]
# Mẫu chặt hơn để quét cả file: 4 ký tự như "x264" có thể tình cờ xuất hiện trong dữ liệu hình
MAU_DAU_VET = re.compile(rb"Lav[cf]\d+\.\d|x264 - core|x265 \(build|CapCut|capcut|HandBrake")

# Khung hình iPhone hay quay (dọc và ngang)
KHUNG_IPHONE = {(720, 1280), (1080, 1920), (2160, 3840), (1280, 720), (1920, 1080), (3840, 2160)}
FPS_IPHONE = (24, 25, 30, 60)


def _ver(v):
    return tuple(int(x) for x in v.split("."))


def ios_hop_may(model):
    """Các bản iOS chạy được trên máy, cũ -> mới."""
    return sorted((v for v in IOS if _ver(v) >= _ver(IPHONE.get(model, "0"))
                   and model in IOS_RIENG.get(v, (model,))), key=_ver)


def ios_moi_nhat(model, luc):
    """Bản mới nhất máy chạy được đã phát hành vào lúc đó (None nếu chưa có)."""
    return max((v for v in ios_hop_may(model) if ngay_ra_ios(v) <= luc), key=_ver, default=None)


def ngay_ra_ios(ios):
    """Thời điểm phát hành (Apple thường mở lúc 10 giờ sáng California, lấy 18:00 UTC cho chắc)."""
    return datetime.datetime(*IOS_NGAY[ios], 18, tzinfo=datetime.timezone.utc)


def som_nhat_cua_may(model):
    return min(ngay_ra_ios(v) for v in ios_hop_may(model))


def chon_ios(model, ios, luc):
    """Trả về (iOS, lời báo). Bản được chọn chưa phát hành lúc quay -> bản mới nhất đã có lúc đó."""
    hop = ios_hop_may(model)
    ds = [v for v in hop if ngay_ra_ios(v) <= luc]
    if not ds:
        raise ValueError(f"{model} chưa có bản iOS nào trong tool vào ngày {luc:%d/%m/%Y}")
    if ios in ds:
        return ios, ""
    if ios not in hop:         # "Tự chọn hợp máy" hoặc bản không chạy được trên máy này
        moi = ios_moi_nhat(model, luc)
        return moi, (f"iOS {ios} không có trên {model} → đổi sang iOS {moi}" if ios in IOS_NGAY else "")
    moi = ios_moi_nhat(model, luc)
    ra = ngay_ra_ios(ios).astimezone(luc.tzinfo)
    return moi, (f"iOS {ios} phát hành {ra:%d/%m/%Y}, sau ngày quay {luc:%d/%m/%Y}"
                 f" → đổi sang iOS {moi}")


def chon_may(cd, thoi_luong=0.0):
    """Máy cố định, hoặc ngẫu nhiên trong các máy đã có iOS trong khoảng ngày giờ đã chọn."""
    if cd["iphone_model"] in IPHONE:
        return cd["iphone_model"]
    cuoi = max(b for _, b in cac_khoang(cd, thoi_luong))
    ds = [m for m in IPHONE if som_nhat_cua_may(m) < cuoi]
    if not ds:
        raise ValueError("Không máy nào có iOS phù hợp với khoảng ngày đã chọn. Hãy giảm số ngày lùi")
    return random.choice(ds)


def chon_bo(cd, thoi_luong=0.0):
    """Chọn (máy, iOS, thời điểm quay, lời báo) khớp với nhau."""
    model = chon_may(cd, thoi_luong)
    luc = chon_thoi_diem(cd, thoi_luong, som_nhat_cua_may(model))
    ios, bao = chon_ios(model, cd["ios"], luc)
    return model, ios, luc, bao


def tim_lenh(ten):
    """Tìm ffmpeg/ffprobe: cạnh tool -> thư mục cha (tool cũ) -> trong máy."""
    for thu_muc in (THU_MUC_TOOL, os.path.dirname(THU_MUC_TOOL)):
        for duoi in (".exe", ""):
            p = os.path.join(thu_muc, ten + duoi)
            if os.path.isfile(p):
                return p
    return shutil.which(ten)


def chay(lenh):
    return subprocess.run(lenh, capture_output=True, text=True, encoding="utf-8",
                          errors="ignore", creationflags=AN_CUA_SO)


def gom_video(duong_dan_list):
    return gom_file(duong_dan_list, DUOI_VIDEO)


def gom_file(duong_dan_list, duoi=DUOI_VIDEO + DUOI_ANH):
    """Nhận danh sách file/thư mục, trả về danh sách file (thư mục thì lấy cả thư mục con)."""
    kq = []
    for p in duong_dan_list:
        p = os.fspath(p)
        if os.path.isdir(p):
            for goc, thu_muc_con, files in os.walk(p):
                thu_muc_con[:] = [d for d in thu_muc_con if d not in ("da_doi_meta", "da_gan_iphone")]  # bỏ qua file đã đổi
                for f in sorted(files):
                    if f.lower().endswith(duoi):
                        kq.append(os.path.join(goc, f))
        elif os.path.isfile(p) and p.lower().endswith(duoi):
            kq.append(p)
    return kq


# ---------------------------------------------------------------- ĐỌC THÔNG TIN
def quet_dau_vet(duong_dan, kich_thuoc=4 * 1024 * 1024, ca_file=False):
    """Tìm chữ ký phần mềm ở đầu + cuối file. ca_file=True: quét thêm toàn bộ phần giữa."""
    giua = []
    try:
        with open(duong_dan, "rb") as f:
            dau = f.read(kich_thuoc)
            f.seek(0, 2)
            dai = f.tell()
            f.seek(max(len(dau), dai - kich_thuoc))
            cuoi = f.read()
            if ca_file:
                f.seek(0)
                duoi = b""
                while True:
                    khuc = f.read(kich_thuoc)
                    if not khuc:
                        break
                    giua += [m.group()[:4] if m.group()[:1] in b"Lx" else m.group()
                             for m in MAU_DAU_VET.finditer(duoi + khuc)]
                    duoi = khuc[-32:]  # chữ ký nằm vắt qua hai khúc
    except OSError:
        if ca_file:
            raise
        return []
    du_lieu = dau + cuoi
    tim = []
    for k in DAU_VET:
        if k in du_lieu or k in giua:
            ten = "CapCut" if k.lower() == b"capcut" else k.decode()
            if ten not in tim:
                tim.append(ten)
    return tim


def doc_thong_tin(duong_dan, ffprobe):
    if la_anh(duong_dan):
        return doc_anh(duong_dan)
    if not ffprobe:
        raise ValueError("Video cần ffprobe")
    kq = chay([ffprobe, "-v", "error", "-print_format", "json",
               "-show_streams", "-show_format", duong_dan])
    data = json.loads(kq.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    if not video:
        raise ValueError("không tìm thấy hình trong file")
    am = next((s for s in streams if s.get("codec_type") == "audio"), None)

    tu, mau = (video.get("avg_frame_rate") or "0/1").split("/")
    fps = float(tu) / float(mau) if float(mau) else 0.0
    rong, cao = int(video.get("width", 0)), int(video.get("height", 0))
    xoay = 0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            xoay = abs(int(sd["rotation"]))
    if (video.get("tags") or {}).get("rotate"):
        xoay = abs(int(video["tags"]["rotate"]))
    if xoay in (90, 270):
        rong, cao = cao, rong
    fmt = data.get("format", {})
    dolby = next((sd for sd in video.get("side_data_list", []) or []
                  if "dv_profile" in sd), None)
    mau_hdr = video.get("color_transfer") or ""
    tong = float(fmt.get("duration") or video.get("duration") or 0)
    dai_hinh = float(video.get("duration") or 0)
    if not dai_hinh:   # MKV / WebM ghi thời lượng từng luồng trong tag
        m = re.match(r"(\d+):(\d+):([\d.]+)", {k.lower(): v for k, v in (video.get("tags") or {}).items()}.get("duration", ""))
        dai_hinh = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else tong
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    tags_v = {k.lower(): v for k, v in (video.get("tags") or {}).items()}
    tags_a = {k.lower(): v for k, v in ((am or {}).get("tags") or {}).items()}

    may = tags.get("com.apple.quicktime.model") or ""
    if may:
        thiet_bi = may + (" iOS " + tags["com.apple.quicktime.software"]
                          if tags.get("com.apple.quicktime.software") else "")
    else:
        thiet_bi = tags.get("encoder") or tags_v.get("encoder") or "—"

    giong_iphone = ((rong, cao) in KHUNG_IPHONE
                    and any(abs(fps - f) < 0.1 for f in FPS_IPHONE)
                    and video.get("codec_name") in ("h264", "hevc"))
    return {
        "thoi_luong": tong, "thoi_luong_hinh": dai_hinh,
        "mau_hdr": mau_hdr, "dolby": dolby,
        "hdr": bool(dolby) or mau_hdr in ("smpte2084", "arib-std-b67"),
        "rong": rong, "cao": cao, "fps": round(fps, 2),
        "codec": video.get("codec_name", "?"),
        "co_am": am is not None,
        "codec_am": (am or {}).get("codec_name", ""),
        "thiet_bi": thiet_bi,
        "ngay_quay": tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time") or "",
        "giong_iphone": giong_iphone,
        "tags": tags, "tags_v": tags_v, "tags_a": tags_a,
        "dinh_dang_goc": fmt.get("format_name", ""),
        "dau_vet": quet_dau_vet(duong_dan),
    }


def bo_tieng(tt):
    """Thông tin video khi xuất không tiếng: thời lượng chỉ còn tính theo hình."""
    return dict(tt, co_am=False, codec_am="", tags_a={}, thoi_luong=tt["thoi_luong_hinh"])


def bao_cao(duong_dan, ffprobe):
    """Chữ mô tả đầy đủ metadata của 1 file (cho cửa sổ 'Xem metadata')."""
    if la_anh(duong_dan):
        return bao_cao_anh(duong_dan)
    tt = doc_thong_tin(duong_dan, ffprobe)
    dong = [os.path.basename(duong_dan), "",
            f"Hình: {tt['codec']}  {tt['rong']}x{tt['cao']}  {tt['fps']} fps  "
            f"{tt['thoi_luong']:.1f} giây" + ("" if tt["giong_iphone"] else "   ⚠ khác thông số iPhone hay quay"),
            f"Màu: {'Dolby Vision' if tt['dolby'] else 'HDR' if tt['hdr'] else 'SDR'}",
            f"Tiếng: {tt['codec_am'] or 'không có'}", ""]
    for ten, d in (("THÔNG TIN CHUNG", tt["tags"]), ("LUỒNG HÌNH", tt["tags_v"]),
                   ("LUỒNG TIẾNG", tt["tags_a"])):
        dong.append(f"[{ten}]")
        dong += [f"  {k} = {v}" for k, v in d.items()] or ["  (trống)"]
        dong.append("")
    dong.append("Chữ ký phần mềm ở đầu / cuối file: " + (", ".join(tt["dau_vet"]) if tt["dau_vet"] else "không thấy"))
    return "\n".join(dong)


# ---------------------------------------------------------------- THỜI ĐIỂM QUAY
def _khoang(a, b):
    a, b = float(a), float(b)
    return (a, b) if a <= b else (b, a)


def cac_khoang(cd, thoi_luong=0.0, tu=None):
    """Các khoảng (đầu, cuối) được phép: đúng số ngày lùi, đúng khung giờ, quay xong trước hiện tại,
    không sớm hơn 'tu'. Không có khoảng nào -> báo lỗi thay vì tự lấy giờ ngoài khung."""
    bay_gio = datetime.datetime.now().astimezone().replace(microsecond=0)
    dmin, dmax = _khoang(max(0, cd["lui_min"]), max(0, cd["lui_max"]))
    gmin, gmax = _khoang(min(max(cd["gio_min"], 0), 24), min(max(cd["gio_max"], 0), 24))
    tran = bay_gio - datetime.timedelta(seconds=60 + thoi_luong)
    kq = []
    for lui in range(int(dmin), int(dmax) + 1):
        ngay = datetime.datetime.combine(bay_gio.date() - datetime.timedelta(days=lui),
                                         datetime.time(0), tzinfo=bay_gio.tzinfo)
        dau = ngay + datetime.timedelta(hours=gmin)
        cuoi = min(ngay + datetime.timedelta(seconds=min(gmax * 3600, 86399)), tran)
        if tu and tu > dau:
            dau = tu.astimezone(bay_gio.tzinfo)
        if dau <= cuoi:
            kq.append((dau, cuoi))
    if not kq:
        if tu and cac_khoang(cd, thoi_luong):
            raise ValueError(f"Khoảng ngày đã chọn sớm hơn bản iOS đầu tiên của máy này trong tool"
                             f" ({tu.astimezone(bay_gio.tzinfo):%d/%m/%Y}). Hãy giảm số ngày lùi hoặc đổi máy")
        raise ValueError("Khung giờ đã chọn hôm nay chưa tới (hoặc video dài hơn khoảng thời gian đã qua)."
                         " Hãy tăng số ngày lùi hoặc đổi khung giờ")
    return kq


def chon_thoi_diem(cd, thoi_luong=0.0, tu=None):
    """Ngẫu nhiên lúc bắt đầu quay trong các khoảng được phép."""
    dau, cuoi = random.choice(cac_khoang(cd, thoi_luong, tu))
    return dau + datetime.timedelta(seconds=random.randint(0, int((cuoi - dau).total_seconds())))


# ---------------------------------------------------------------- LỆNH FFMPEG
def tao_lenh(vao, ra, tt, cd, ffmpeg, co_dinh=None):
    """Trả về (lệnh, mô tả, thời điểm quay hoặc None).
    co_dinh = (máy, iOS, thời điểm) nếu muốn đặt sẵn thay vì chọn ngẫu nhiên."""
    codec = tt["codec"]
    if codec not in ("h264", "hevc"):
        raise ValueError(f"hình mã {codec} không đổi metadata được kiểu giữ nguyên hình "
                         f"(chỉ nhận H.264 / HEVC) — dùng tool biến đổi video cũ")
    co_am = tt["co_am"]
    mo_ta = []
    lenh = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostats",
            "-progress", "pipe:1", "-i", vao, "-map", "0:v:0"]
    if co_am:
        lenh += ["-map", "0:a:0"]
    lenh += ["-c:v", "copy"]
    if codec == "hevc":
        lenh += ["-tag:v", "hvc1"]
    if cd["xoa_sei"] and not tt["hdr"]:   # HDR: khối này chứa thông tin độ sáng, phải giữ
        lenh += ["-bsf:v", "filter_units=remove_types=" + ("6" if codec == "h264" else "39|40")]
    if co_am:
        if cd["ma_hoa_am"] or tt["codec_am"] != "aac":
            lenh += ["-c:a", "aac", "-b:a", "192k", "-flags:a", "+bitexact"]
        else:
            lenh += ["-c:a", "copy"]
    if cd["xoa_meta"] or cd["iphone"]:
        lenh += ["-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact"]
        mo_ta.append("đã xoá meta gốc")

    luc = None
    co_meta = ""
    if cd["iphone"]:
        if co_dinh:
            model, ios, luc = co_dinh
        else:
            model, ios, luc, _ = chon_bo(cd, tt["thoi_luong"])
        # Không ghi creation_time vào đây (ffmpeg sẽ thêm 1 khoá lạ mà iPhone không có);
        # ngày giờ trong file được vá trực tiếp sau khi xuất.
        lenh += ["-metadata", "com.apple.quicktime.make=Apple",
                 "-metadata", f"com.apple.quicktime.model={model}",
                 "-metadata", f"com.apple.quicktime.software={ios}",
                 "-metadata", "com.apple.quicktime.creationdate=" + luc.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 "-metadata:s:v", "handler_name=Core Media Video",
                 "-metadata:s:v", "encoder=" + ("HEVC" if codec == "hevc" else "H.264")]
        if co_am:
            lenh += ["-metadata:s:a", "handler_name=Core Media Audio"]
        co_meta = "+use_metadata_tags"
        mo_ta.append(f"{model} iOS {ios} {luc.strftime('%d/%m %H:%M')}")
    if co_meta:
        lenh += ["-movflags", co_meta]
    lenh += ["-f", "mov" if ra.lower().endswith(".mov") else "mp4", ra]
    return lenh, " | ".join(mo_ta), luc


def xuat(lenh, du_kien, bao_tien_do=None, dung=None):
    """Chạy ffmpeg, báo tiến độ 0..1. Trả về (thành công, thông báo lỗi).
    stdout và stderr được đọc ở luồng riêng: ffmpeg in nhiều lỗi không bị kẹt, nút DỪNG luôn có tác dụng."""
    p = subprocess.Popen(lenh, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="ignore", creationflags=AN_CUA_SO)
    hang, loi = queue.Queue(), [""]

    def doc_ra():
        for dong in p.stdout:
            hang.put(dong)
        hang.put(None)

    def doc_loi():
        for khuc in iter(lambda: p.stderr.read(4096), ""):
            loi[0] = (loi[0] + khuc)[-4000:]

    luong = [threading.Thread(target=f, daemon=True) for f in (doc_ra, doc_loi)]
    for t in luong:
        t.start()
    while True:
        if dung and dung():
            p.kill()
            p.wait()
            return False, "Đã dừng"
        try:
            dong = hang.get(timeout=0.2)
        except queue.Empty:
            continue
        if dong is None:
            break
        if dong.startswith("out_time_us=") and bao_tien_do and du_kien > 0:
            try:
                bao_tien_do(min(1.0, int(dong.split("=")[1]) / 1e6 / du_kien))
            except ValueError:
                pass
    p.wait()
    for t in luong:
        t.join(5)
    p.stdout.close()
    p.stderr.close()
    return p.returncode == 0, loi[0].strip()[-400:]


def kiem_tra_video(duong_dan, tt_goc, model, ios, luc, ffprobe, loi_ffmpeg="", ca_file=True):
    """Đọc lại file vừa xuất. Sai thông tin hoặc thiếu hình/tiếng -> ValueError.
    Trả về danh sách chữ ký phần mềm còn sót (quét cả file nếu ca_file)."""
    tt = doc_thong_tin(duong_dan, ffprobe)
    lech = tt_goc["thoi_luong"] - tt["thoi_luong"]
    cho_phep = 0.1 if loi_ffmpeg else min(0.5, max(0.15, tt_goc["thoi_luong"] * 0.05))
    if lech > cho_phep:
        raise ValueError(f"file xuất bị thiếu: gốc {tt_goc['thoi_luong']:.2f} giây, chỉ xuất được"
                         f" {tt['thoi_luong']:.2f} giây (file gốc có thể bị hỏng)")
    if (tt["rong"], tt["cao"], tt["codec"], tt["co_am"]) != tuple(tt_goc[k] for k in ("rong", "cao", "codec", "co_am")):
        raise ValueError("hình hoặc tiếng của file xuất không khớp file gốc")
    if tt["mau_hdr"] != tt_goc["mau_hdr"] or bool(tt["dolby"]) != bool(tt_goc["dolby"]):
        raise ValueError("file xuất bị mất thông tin HDR / Dolby Vision")
    can = {"com.apple.quicktime.make": "Apple", "com.apple.quicktime.model": model,
           "com.apple.quicktime.software": ios,
           "com.apple.quicktime.creationdate": luc.strftime("%Y-%m-%dT%H:%M:%S%z")}
    sai = [k.rsplit(".", 1)[1] for k, v in can.items() if tt["tags"].get(k) != v]
    utc = luc.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    if any(not t.get("creation_time", "").startswith(utc)
           for t in [tt["tags"], tt["tags_v"]] + ([tt["tags_a"]] if tt["co_am"] else [])):
        sai.append("ngày giờ trong file")
    if sai:
        raise ValueError("metadata ghi chưa đúng: " + ", ".join(sai))
    return quet_dau_vet(duong_dan, ca_file=True) if ca_file else []


# ---------------------------------------------------------------- VÁ FILE SAU KHI XUẤT
_HOP_CHUA = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}
_GOC_1904 = 2082844800   # số giây từ 1904 (mốc giờ của file QuickTime) tới 1970


def _duyet_hop(f, dau, cuoi, kq):
    pos = dau
    while pos + 8 <= cuoi:
        f.seek(pos)
        h = f.read(16)
        if len(h) < 8:
            break
        size, loai, dau_hop = int.from_bytes(h[:4], "big"), h[4:8], 8
        if size == 1 and len(h) >= 16:
            size, dau_hop = int.from_bytes(h[8:16], "big"), 16
        elif size == 0:
            size = cuoi - pos
        if size < dau_hop or pos + size > cuoi:
            break
        kq.append((loai, pos, dau_hop, size))
        if loai in _HOP_CHUA:
            _duyet_hop(f, pos + dau_hop, pos + size, kq)
        pos += size


def va_file(duong_dan, luc=None):
    """Xoá các dấu vết ffmpeg còn lại trong phần đầu file và đặt ngày giờ quay.
    - ftyp: số phiên bản 512 (kiểu ffmpeg) -> 0 (kiểu iPhone)
    - mã hãng 'FFMP' của luồng hình -> [0][0][0][0] (kiểu iPhone)
    - ngày tạo trong file (mvhd/tkhd/mdhd) -> lúc quay
    """
    giay = int(luc.timestamp()) + _GOC_1904 if luc else None
    with open(duong_dan, "r+b") as f:
        f.seek(0, 2)
        hop = []
        _duyet_hop(f, 0, f.tell(), hop)
        for loai, pos, dh, size in hop:
            noi_dung = pos + dh
            if loai == b"ftyp":
                f.seek(noi_dung)
                if f.read(4) == b"qt  ":
                    f.write(b"\x00\x00\x00\x00")
            elif loai == b"stsd":
                f.seek(noi_dung + 4)
                so = int.from_bytes(f.read(4), "big")
                vt = noi_dung + 8
                for _ in range(min(so, 8)):
                    f.seek(vt)
                    dong = f.read(24)
                    if len(dong) < 24:
                        break
                    if dong[20:24] == b"FFMP":
                        f.seek(vt + 20)
                        f.write(b"\x00\x00\x00\x00")
                    vt += max(int.from_bytes(dong[:4], "big"), 8)
            elif loai in (b"mvhd", b"tkhd", b"mdhd") and giay:
                f.seek(noi_dung)
                phien_ban = f.read(1)[0]
                f.seek(noi_dung + 4)
                if phien_ban == 1:
                    f.write(giay.to_bytes(8, "big") * 2)
                else:
                    f.write((giay & 0xFFFFFFFF).to_bytes(4, "big") * 2)


def _cac_hop(b, dau, cuoi):
    pos = dau
    while pos + 8 <= cuoi:
        size, loai, dh = int.from_bytes(b[pos:pos + 4], "big"), bytes(b[pos + 4:pos + 8]), 8
        if size == 1:
            size, dh = int.from_bytes(b[pos + 8:pos + 16], "big"), 16
        elif size == 0:
            size = cuoi - pos
        if size < dh or pos + size > cuoi:
            break
        yield loai, pos, dh, size
        pos += size


def _goi(loai, noi_dung):
    return (8 + len(noi_dung)).to_bytes(4, "big") + loai + noi_dung


def _hvcc_bo_sei(nd):
    """Bỏ các nhóm SEI (loại 39/40) trong cấu hình HEVC, nơi x265 ghi tên và cài đặt."""
    if len(nd) < 23:
        return nd
    kq, pos = bytearray(nd[:22]), 23
    giu = []
    for _ in range(nd[22]):
        if pos + 3 > len(nd):
            return nd
        loai = nd[pos] & 0x3F
        so = int.from_bytes(nd[pos + 1:pos + 3], "big")
        p = pos + 3
        for _ in range(so):
            p += 2 + int.from_bytes(nd[p:p + 2], "big")
        if loai not in (39, 40):
            giu.append(nd[pos:p])
        pos = p
    kq.append(len(giu))
    for g in giu:
        kq += g
    return bytes(kq) + nd[pos:]


def _hop_dolby(d):
    """Hộp cấu hình Dolby Vision, dựng từ thông số đọc được ở video gốc."""
    so = lambda k: int(d.get(k) or 0)
    bit = (so("dv_profile") << 9 | so("dv_level") << 3 | so("rpu_present_flag") << 2
           | so("el_present_flag") << 1 | so("bl_present_flag"))
    nen = {"none": 0, "limited": 1, "extended": 3}.get(d.get("dv_md_compression"), 0)
    nd = (bytes((so("dv_version_major"), so("dv_version_minor"))) + bit.to_bytes(2, "big")
          + bytes((so("dv_bl_signal_compatibility_id") << 4 | nen << 2,)) + bytes(19))
    return _goi(b"dvvC" if so("dv_profile") > 7 else b"dvcC", nd)


def _xay_lai(b, dau, cuoi, loai_cha=b"", bo_sei=True, dolby=b""):
    """Dựng lại phần nội dung của 1 hộp (đệ quy), chỉ sửa hvcC và thêm cấu hình Dolby Vision."""
    ra = bytearray()
    for loai, pos, dh, size in _cac_hop(b, dau, cuoi):
        nd_dau, nd_cuoi = pos + dh, pos + size
        if loai in _HOP_CHUA:
            ra += _goi(loai, _xay_lai(b, nd_dau, nd_cuoi, loai, bo_sei, dolby))
        elif loai == b"stsd":
            ra += _goi(loai, b[nd_dau:nd_dau + 8] + _xay_lai(b, nd_dau + 8, nd_cuoi, loai, bo_sei, dolby))
        elif loai_cha == b"stsd" and loai in (b"hvc1", b"hev1"):
            con = _xay_lai(b, nd_dau + 78, nd_cuoi, loai, bo_sei, dolby)
            co_san = any(h[0] in (b"dvcC", b"dvvC") for h in _cac_hop(b, nd_dau + 78, nd_cuoi))
            ra += _goi(loai, b[nd_dau:nd_dau + 78] + con + (b"" if co_san else dolby))
        elif loai == b"hvcC" and bo_sei:
            ra += _goi(loai, _hvcc_bo_sei(b[nd_dau:nd_cuoi]))
        else:
            ra += b[pos:nd_cuoi]
    return bytes(ra)


def don_hevc(duong_dan, bo_sei=True, dolby=None):
    """HEVC: xoá chữ ký x265 trong phần cấu hình (ffmpeg không tự xoá chỗ này)
    và ghi lại cấu hình Dolby Vision (ffmpeg bỏ mất khi xuất MOV)."""
    with open(duong_dan, "rb") as f:
        f.seek(0, 2)
        hop = []
        _duyet_hop(f, 0, f.tell(), hop)
        moov = next((h for h in hop if h[0] == b"moov"), None)
        if not moov:
            return
        _, m_pos, m_dh, m_size = moov
        f.seek(m_pos)
        cu = f.read(m_size)
    moi = bytearray(_goi(b"moov", _xay_lai(cu, m_dh, m_size, b"", bo_sei,
                                             _hop_dolby(dolby) if dolby else b"")))
    lech = len(moi) - m_size
    if lech == 0:
        return
    # moov đứng trước dữ liệu hình -> dời vị trí các khối dữ liệu theo độ lệch
    def doi(dau, cuoi):
        for loai, pos, dh, size in _cac_hop(moi, dau, cuoi):
            if loai in _HOP_CHUA:
                doi(pos + dh, pos + size)
            elif loai in (b"stco", b"co64"):
                rong = 4 if loai == b"stco" else 8
                so = int.from_bytes(moi[pos + dh + 4:pos + dh + 8], "big")
                for i in range(so):
                    vt = pos + dh + 8 + i * rong
                    gt = int.from_bytes(moi[vt:vt + rong], "big")
                    if gt > m_pos:
                        moi[vt:vt + rong] = (gt + lech).to_bytes(rong, "big")
    doi(8, len(moi))
    tam = duong_dan + ".tmp"
    try:
        with open(duong_dan, "rb") as f, open(tam, "wb") as g:
            con = m_pos
            while con > 0:  # chép từng khúc, không nạp cả video vào RAM
                khuc = f.read(min(con, 4 * 1024 * 1024))
                if not khuc:
                    raise OSError("đọc file bị thiếu")
                g.write(khuc)
                con -= len(khuc)
            g.write(moi)
            f.seek(m_pos + m_size)
            shutil.copyfileobj(f, g, 4 * 1024 * 1024)
        os.replace(tam, duong_dan)
    except BaseException:
        if os.path.exists(tam):
            os.remove(tam)
        raise


def _ngay_tao_windows(duong_dan, ts):
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    h = k32.CreateFileW(duong_dan, 0x100, 0x7, None, 3, 0x80, None)  # mở để sửa ngày
    if not h or h == wintypes.HANDLE(-1).value:
        return
    try:
        so = int((ts + 11644473600) * 10 ** 7)
        ft = wintypes.FILETIME(so & 0xFFFFFFFF, so >> 32)
        k32.SetFileTime(h, ctypes.byref(ft), ctypes.byref(ft), ctypes.byref(ft))
    finally:
        k32.CloseHandle(h)


def dat_ngay_file(duong_dan, ts):
    """Ngày sửa (và ngày tạo trên Windows) của file = ts. Trả về True nếu đã đặt đúng."""
    try:
        os.utime(duong_dan, (ts, ts))
    except OSError:
        pass
    if sys.platform.startswith("win"):
        try:
            _ngay_tao_windows(duong_dan, ts)
        except Exception:
            pass
    try:
        st = os.stat(duong_dan)
        tao = getattr(st, "st_birthtime", st.st_ctime) if sys.platform.startswith("win") else ts
        return abs(st.st_mtime - ts) < 2 and abs(tao - ts) < 2  # USB FAT chỉ lưu chẵn 2 giây
    except OSError:
        return False


# ---------------------------------------------------------------- CẢ LÔ DÙNG 1 MÁY
def _xep_gio(khoang, dai, nghi, tran):
    """Xếp các lượt quay nối tiếp, ngẫu nhiên, không chồng nhau. Trả về None nếu không đủ chỗ.
    khoang = khung được phép bắt đầu; dai / nghi = độ dài và quãng nghỉ sau từng lượt (giây)."""
    s = lambda x: datetime.timedelta(seconds=x)
    n = len(dai)
    # muộn nhất từng lượt có thể bắt đầu mà các lượt sau vẫn đủ chỗ
    muon, gioi_han = [None] * n, tran - s(dai[-1])
    for i in range(n - 1, -1, -1):
        vua = [min(b, gioi_han) for a, b in khoang if a <= gioi_han]
        if not vua:
            return None
        muon[i] = max(vua)
        if i:
            gioi_han = muon[i] - s(dai[i - 1] + nghi[i - 1])
    chon = []
    for _ in range(n):
        a, b = random.choice(khoang)
        chon.append(a + s(random.randint(0, int((b - a).total_seconds()))))
    kq = []
    for i, x in enumerate(sorted(chon)):
        x = min(x, muon[i])
        if kq:
            x = max(x, kq[-1] + s(dai[i - 1] + nghi[i - 1]))
        # rơi vào giữa hai khung giờ -> đầu khung kế tiếp
        kq.append(min(max(a, x) for a, b in khoang if x <= b))
    return kq


def ke_hoach_lo(cd, so_file, thoi_luong=None):
    """Cả lô 1 máy: chọn máy/iOS 1 lần, giờ quay tăng dần và không chồng nhau.
    thoi_luong = độ dài (giây) từng file theo thứ tự xuất, ảnh = 0.
    iOS phải có sẵn từ lúc quay file sớm nhất. Trả về (máy, iOS, các mốc, lời báo)."""
    dai = [math.ceil(x) for x in (thoi_luong or [0] * so_file)]
    model = chon_may(cd)
    khoang = sorted(cac_khoang(cd, 0, som_nhat_cua_may(model)))
    tran = datetime.datetime.now().astimezone().replace(microsecond=0) - datetime.timedelta(seconds=60)
    for nho, lon in ((60, 300), (60, 60), (5, 5)):   # lô quá đông thì rút ngắn quãng nghỉ
        moc = _xep_gio(khoang, dai, [random.randint(nho, lon) for _ in dai], tran)
        if moc:
            break
    else:
        raise ValueError("Không đủ thời gian để xếp cả lô mà không chồng giờ."
                         " Hãy tăng số ngày lùi, nới khung giờ hoặc chia nhỏ lô")
    ios, bao = chon_ios(model, cd["ios"], moc[0])
    return model, ios, moc, bao


def ten_img_lien(thu_muc_ra, so, duoi, da_dung):
    """Tên IMG_xxxx tăng dần. Trả về (đường dẫn, số đã dùng)."""
    for _ in range(9000):
        so = 1000 + (so - 1000) % 9000
        p = os.path.join(thu_muc_ra, f"IMG_{so:04d}.{duoi.upper()}")
        if p.lower() not in da_dung and not os.path.exists(p):
            da_dung.add(p.lower())
            return p, so
        so += 1
    raise ValueError("Đã hết tên IMG trong thư mục đích")


# ---------------------------------------------------------------- ĐẶT TÊN FILE RA
def ten_file_ra(vao, thu_muc_ra, cd, so_thu_tu, so_ban, da_dung):
    goc = os.path.splitext(os.path.basename(vao))[0]
    duoi = cd["dinh_dang"]
    kieu = cd["dat_ten"]
    if kieu == KIEU_TEN[2]:
        duoi = duoi.upper()
        for _ in range(1000):
            ten = f"IMG_{random.randint(1000, 9999)}.{duoi}"
            p = os.path.join(thu_muc_ra, ten)
            if p.lower() not in da_dung and not os.path.exists(p):
                da_dung.add(p.lower())
                return p
    them = "_meta" if kieu == KIEU_TEN[1] else ""
    if so_ban > 1:
        them += f"_{so_thu_tu}"
    p = os.path.join(thu_muc_ra, f"{goc}{them}.{duoi}")
    # không bao giờ ghi đè file gốc hay file đã có
    i = 2
    while (os.path.abspath(p).lower() == os.path.abspath(vao).lower()
           or p.lower() in da_dung or os.path.exists(p)):
        p = os.path.join(thu_muc_ra, f"{goc}{them}_{i}.{duoi}")
        i += 1
    da_dung.add(p.lower())
    return p
