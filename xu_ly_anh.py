# -*- coding: utf-8 -*-
"""Đọc và thay EXIF ảnh tĩnh. Sao chép nguyên dữ liệu hình đã nén (trừ khi chọn chuyển sang JPG)."""

import io
import os
import struct
import time
import zlib
from pathlib import Path

try:
    from PIL import Image, ExifTags
except ImportError:
    Image = None  # Video vẫn chạy khi chưa cài Pillow.

try:  # đọc ảnh HEIC của iPhone
    import pillow_heif
    pillow_heif.register_heif_opener()
    CO_HEIC = True
except ImportError:
    CO_HEIC = False

DINH_DANG = {".heic": "HEIF", ".heif": "HEIF", ".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
DUOI_ANH = tuple(DINH_DANG)
DUOI_HEIC = (".heic", ".heif")
IFD_EXIF = 0x8769


CHO_THU_LAI = (0.3, 0.7, 1.5, 3, 5)   # giây chờ trước mỗi lần thử lại


def thu_lai(viec, *a, dung=None, **k):
    """Chạy viec(*a, **k). File đang bị chương trình khác giữ (diệt virus, File Explorer...)
    -> chờ rồi thử lại, tổng cộng khoảng 10 giây. Lỗi khác thì báo ngay."""
    for cho in CHO_THU_LAI:
        try:
            return viec(*a, **k)
        except PermissionError:
            het = time.monotonic() + cho
            while time.monotonic() < het:
                if dung and dung():
                    raise
                time.sleep(0.1)
    return viec(*a, **k)


def la_anh(p):
    return os.fspath(p).lower().endswith(DUOI_ANH)


def doc_anh(p, kiem_tra=False):
    if Image is None:
        raise ValueError("Thiếu Pillow. Chạy lại trình khởi động hoặc cài bằng python -m pip install Pillow")
    if os.fspath(p).lower().endswith(DUOI_HEIC) and not CO_HEIC:
        raise ValueError("Thiếu pillow-heif để đọc HEIC. Chạy lại trình khởi động hoặc cài bằng"
                         " python -m pip install pillow-heif")
    with Image.open(p) as im:
        if getattr(im, "n_frames", 1) != 1 or im.format == "MPO":
            raise ValueError("Chỉ hỗ trợ ảnh tĩnh một khung hình")
        if im.format != DINH_DANG.get(Path(p).suffix.lower()):
            raise ValueError("Đuôi file không khớp định dạng ảnh")
        if kiem_tra or im.format == "PNG":
            im.load()  # PNG có thể chứa eXIf sau IDAT.
        ex = im.getexif()
        phu = ex.get_ifd(IFD_EXIF) if IFD_EXIF in ex else {}
        may, pm = ex.get(272, ""), ex.get(305, "") or im.info.get("Software", "")
        huong = ex.get(274, 1)
        if huong not in range(1, 9):
            raise ValueError("Hướng xoay EXIF không hợp lệ")
        nhan = []
        if ex:
            nhan.append("EXIF")
        if 34853 in ex:
            nhan.append("GPS")
        if "xmp" in im.info or "XML:com.adobe.xmp" in im.info:
            nhan.append("XMP")
        if "comment" in im.info:
            nhan.append("Ghi chú")
        return dict(anh=True, codec=im.format, rong=im.width, cao=im.height,
                    huong=huong, alpha="A" in im.getbands(), tags=dict(ex), exif=dict(phu),
                    thiet_bi=" · ".join(str(v) for v in (may, pm) if v) or "-",
                    nhan=", ".join(nhan) or "—", ngay_quay=phu.get(36867) or ex.get(306, ""))


def bao_cao_anh(p):
    tt = doc_anh(p)
    dong = [os.path.basename(p), f"{tt['codec']}  {tt['rong']} × {tt['cao']} px",
            f"Thiết bị / phần mềm: {tt['thiet_bi']}", f"Ngày chụp: {tt['ngay_quay'] or '—'}",
            f"Metadata phát hiện: {tt['nhan']}"]
    for nhom, tags in (("EXIF • IFD0", tt["tags"]), ("EXIF • Thông tin chụp", tt["exif"])):
        dong += ["", f"[{nhom}]"]
        for ma, gt in sorted(tags.items()):
            if ma in (IFD_EXIF, 34853):
                continue
            if isinstance(gt, bytes):
                gt = f"({len(gt)} byte)" if len(gt) > 64 else gt.decode("ascii", "replace")
            dong.append(f"  {ExifTags.TAGS.get(ma, hex(ma))} = {str(gt)[:500]}")
        if not tags:
            dong.append("  (trống)")
    return "\n".join(dong)


def _exif(tt, may, ios, luc):
    ngay = luc.strftime("%Y:%m:%d %H:%M:%S")
    mui = luc.strftime("%z")
    mui = mui[:3] + ":" + mui[3:]
    ex = Image.Exif()
    ex[271], ex[272], ex[305] = "Apple", may, ios
    ex[274], ex[306] = tt["huong"], ngay
    ex[282], ex[283], ex[296] = 72.0, 72.0, 2  # 72 dpi
    ex[316] = may  # HostComputer luôn trùng máy được chọn
    ex[IFD_EXIF] = {
        36864: b"0232", 36867: ngay, 36868: ngay,  # Original / Digitized
        36880: mui, 36881: mui, 36882: mui,
        40962: tt["rong"], 40963: tt["cao"],
    }
    return ex


def _jpeg(b, ex, don):
    # Chỉ thay các đoạn APP/COM trước SOS. Giữ JFIF, ICC, Adobe và các scan JPEG.
    if not b.startswith(b"\xff\xd8") or b.rfind(b"\xff\xd9") < 2:
        raise ValueError("Thiếu đầu hoặc cuối JPEG")
    moi = b"\xff\xe1" + struct.pack(">H", len(ex) + 2) + ex
    ra = bytearray(b[:2])
    i = 2
    while i < len(b) and b[i] == 255:
        dau = i
        while i < len(b) and b[i] == 255:
            i += 1
        if i + 3 > len(b):
            break
        ma = b[i]
        n = int.from_bytes(b[i+1:i+3], "big")
        cuoi = i + 1 + n
        if n < 2 or cuoi > len(b):
            break
        if ma != 0xe0 and moi:
            ra.extend(moi)
            moi = None
        if ma == 0xda:
            ra.extend(memoryview(b)[dau:])
            return ra
        nd = b[i+3:cuoi]
        if ma == 0xe2 and nd.startswith(b"MPF\0"):
            raise ValueError("Chưa hỗ trợ JPEG nhiều hình (MPF)")
        thay = ma == 0xe1 and nd.startswith(b"Exif\0\0")
        if not thay and not (don and ma in (0xe1, 0xed, 0xfe)):
            ra.extend(b[dau:cuoi])
        i = cuoi
    raise ValueError("Cấu trúc JPEG không hợp lệ")


def _png(b, ex, don):
    if not b.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Sai đầu PNG")
    i, ra = 8, bytearray(b[:8])
    while i + 12 <= len(b):
        n, ma = struct.unpack_from(">I4s", b, i)
        cuoi = i + n + 12
        if cuoi > len(b):
            break
        if ma == b"acTL":
            raise ValueError("Chưa hỗ trợ PNG động")
        if ma != b"eXIf" and not (don and ma in (b"iTXt", b"tEXt", b"zTXt", b"tIME")):
            ra.extend(memoryview(b)[i:cuoi])
        if ma == b"IHDR":
            data = b"eXIf" + ex[6:]  # eXIf bắt đầu bằng TIFF, không có tiền tố JPEG.
            ra.extend(struct.pack(">I", len(data) - 4) + data + struct.pack(">I", zlib.crc32(data)))
        if ma == b"IEND":
            return ra
        i = cuoi
    raise ValueError("Cấu trúc PNG không hợp lệ")


def _khoi(ma, nd):
    return ma + struct.pack("<I", len(nd)) + nd + (b"\0" if len(nd) % 2 else b"")


def _webp(b, ex, don, tt):
    if b[:4] != b"RIFF" or b[8:12] != b"WEBP" or int.from_bytes(b[4:8], "little") + 8 != len(b):
        raise ValueError("Sai đầu WebP")
    i, khoi, xmp = 12, bytearray(), b""
    co = 0x08 | (0x10 if tt["alpha"] else 0)
    while i < len(b):
        ma, n = struct.unpack_from("<4sI", b, i)
        cuoi = i + 8 + n + n % 2
        if cuoi > len(b) or ma in (b"ANIM", b"ANMF"):
            raise ValueError("WebP không hợp lệ hoặc là ảnh động")
        if ma == b"ICCP":
            co |= 0x20
        if ma == b"XMP " and not don:
            co |= 0x04
            xmp = b[i:cuoi]
        if ma not in (b"VP8X", b"EXIF", b"XMP "):
            khoi.extend(memoryview(b)[i:cuoi])
        i = cuoi
    size = b"".join((tt[k] - 1).to_bytes(3, "little") for k in ("rong", "cao"))
    dau = b"WEBP" + _khoi(b"VP8X", struct.pack("<I", co) + size)
    duoi = _khoi(b"EXIF", ex[6:]) + xmp
    return b"RIFF" + struct.pack("<I", len(dau) + len(khoi) + len(duoi)) + dau + khoi + duoi


def _hop_heic(b, dau, cuoi):
    """Các hộp trong đoạn [dau, cuoi): loại -> (đầu nội dung, cuối)."""
    kq = {}
    while dau + 8 <= cuoi:
        n, loai, d = int.from_bytes(b[dau:dau+4], "big"), bytes(b[dau+4:dau+8]), 8
        if n == 1:
            n, d = int.from_bytes(b[dau+8:dau+16], "big"), 16
        elif n == 0:
            n = cuoi - dau
        if n < d or dau + n > cuoi:
            raise ValueError("Cấu trúc HEIC không hợp lệ")
        kq.setdefault(loai, []).append((dau + d, dau + n))
        dau += n
    return kq


def _heic(b, ex, don):
    """Ghi EXIF mới đè lên chỗ EXIF cũ. Hình, ảnh HDR phụ, ảnh thu nhỏ không bị đụng tới."""
    ra = bytearray(b)
    so = lambda vt, n: int.from_bytes(b[vt:vt+n], "big")
    try:
        meta = _hop_heic(b, 0, len(b))[b"meta"][0]
        hop = _hop_heic(b, meta[0] + 4, meta[1])
        chinh = hop[b"pitm"][0][0]
        chinh = so(chinh + 4, 4 if b[chinh] else 2)
        # iinf: mã và loại từng phần tử
        loai, dau = {}, hop[b"iinf"][0]
        for i, _ in _hop_heic(b, dau[0] + (8 if b[dau[0]] else 6), dau[1]).get(b"infe", []):
            n = 4 if b[i] == 3 else 2
            loai[so(i + 4, n)] = bytes(b[i+6+n:i+10+n])
        # iref: chú thích (cdsc) nào mô tả ảnh chính
        mo_ta = set()
        for dau, cuoi in hop.get(b"iref", []):
            n = 4 if b[dau] else 2
            for i, _ in _hop_heic(b, dau + 4, cuoi).get(b"cdsc", []):
                if chinh in [so(i + n + 2 + k * n, n) for k in range(so(i + n, 2))]:
                    mo_ta.add(so(i, n))
        # iloc: vị trí từng phần tử -> (đầu, dài, chỗ ghi độ dài, số byte độ dài)
        vi_tri, i = {}, hop[b"iloc"][0][0]
        pb, co1, co2 = b[i], b[i+4], b[i+5]
        n_vt, n_dai, n_goc, n_chi = co1 >> 4, co1 & 15, co2 >> 4, (co2 & 15) if pb else 0
        n = 4 if pb == 2 else 2
        tong, i = so(i + 6, n), i + 6 + n
        for _ in range(tong):
            ma, i = so(i, n), i + n
            cach = 0
            if pb:
                cach, i = so(i, 2) & 15, i + 2
            goc, i = so(i + 2, n_goc), i + 2 + n_goc
            doan, i = so(i, 2), i + 2
            if cach == 1:
                goc += hop[b"idat"][0][0]
            for _ in range(doan):
                i += n_chi
                vi_tri.setdefault(ma, []).append((goc + so(i, n_vt), so(i + n_vt, n_dai), i + n_vt, n_dai, cach))
                i += n_vt + n_dai
    except (KeyError, IndexError):
        raise ValueError("Cấu trúc HEIC không hợp lệ") from None
    ghi = False
    moi = b"\0\0\0\x06" + ex   # 4 byte đầu: khoảng cách tới phần TIFF
    for ma in mo_ta:
        cho = vi_tri.get(ma, [])
        if loai.get(ma) == b"Exif":
            if len(cho) != 1 or ghi or cho[0][4] > 1 or not cho[0][3] or cho[0][1] < len(moi):
                raise ValueError("Phần EXIF trong ảnh HEIC này không thay trực tiếp được. Hãy tích ô chuyển sang JPG")
            vt, dai, o_dai, n, _ = cho[0]
            if vt + dai > len(b):
                raise ValueError("Ảnh HEIC bị thiếu dữ liệu")
            ra[vt:vt+dai] = moi + bytes(dai - len(moi))
            ra[o_dai:o_dai+n] = len(moi).to_bytes(n, "big")
            ghi = True
        elif loai.get(ma) == b"mime" and don:   # XMP của ảnh chính; XMP của ảnh HDR phụ được giữ
            for vt, dai, _, _, cach in cho:
                if cach > 1 or vt + dai > len(b):
                    raise ValueError("Không xoá được XMP trong ảnh HEIC này. Hãy tích ô chuyển sang JPG")
                rong = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"/>'
                ra[vt:vt+dai] = (rong if dai >= len(rong) else b"").ljust(dai)
    if not ghi:
        raise ValueError("Ảnh HEIC này không có sẵn phần EXIF để thay. Hãy tích ô chuyển sang JPG")
    return ra


def _nen_jpg(b, chat_luong):
    """Nén ảnh thành JPG. Vùng trong suốt thành nền trắng, giữ hồ sơ màu ICC và hướng xoay."""
    with Image.open(io.BytesIO(b)) as im:
        im.load()
        icc = im.info.get("icc_profile")
        if im.mode.startswith("I"):  # ảnh xám 16 bit
            im = im.convert("I").point(lambda v: v * (1 / 256)).convert("L")
        elif "A" in im.getbands() or "transparency" in im.info:
            im = im.convert("RGBA")
            nen = Image.new("RGB", im.size, "white")
            nen.paste(im, mask=im.getchannel("A"))
            im = nen
        elif im.mode not in ("RGB", "L", "CMYK"):
            im = im.convert("RGB")
        ra = io.BytesIO()
        im.save(ra, "JPEG", quality=chat_luong, optimize=True, icc_profile=icc)
        return ra.getvalue()


def xuat_anh(vao, ra, tt, may, ios, luc, don=True, kiem_tra=True, jpg=None, dung=None):
    """Tạo bản mới, không ghi đè. Chỉ xoá file do chính lần gọi này tạo khi lỗi.
    jpg = chất lượng (1-95) nếu muốn chuyển sang JPG, None = giữ nguyên định dạng."""
    b = thu_lai(Path(vao).read_bytes, dung=dung)
    if jpg:
        nen = _nen_jpg(b, jpg)
        # Ảnh vốn là JPG mà nén lại không nhẹ hơn thì giữ nguyên dữ liệu hình gốc.
        if tt["codec"] != "JPEG" or len(nen) < len(b):
            b = nen
        tt = dict(tt, codec="JPEG", alpha=False)
    ex = _exif(tt, may, ios, luc)
    if tt["codec"] == "WEBP":
        moi = _webp(b, ex.tobytes(), don, tt)
    elif tt["codec"] == "HEIF":
        moi = _heic(b, ex.tobytes(), don)
    else:
        viet = {"JPEG": _jpeg, "PNG": _png}[tt["codec"]]
        moi = viet(b, ex.tobytes(), don)
    del b
    f = open(ra, "xb")
    try:
        with f:
            f.write(moi)
        if kiem_tra:
            doc = thu_lai(doc_anh, ra, kiem_tra=True, dung=dung)
            if (any(doc[k] != tt[k] for k in ("codec", "rong", "cao", "huong", "alpha"))
                    or any(doc["tags"].get(k) != v for k, v in ex.items() if k != IFD_EXIF)
                    or any(doc["exif"].get(k) != v for k, v in ex[IFD_EXIF].items())):
                raise ValueError("Ảnh xuất không khớp thông tin EXIF hoặc kích thước dự kiến")
    except BaseException:
        thu_lai(os.remove, ra)
        raise
