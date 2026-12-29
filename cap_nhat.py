# -*- coding: utf-8 -*-
"""Kiểm tra và tải bản mới của tool từ GitHub.

Trên GitHub có file phien_ban.json ghi số phiên bản và mã SHA-256 của từng file (dong_goi.py tạo ra).
Tool chỉ thay file khi mọi file tải về đều đúng mã; lỗi giữa chừng thì trả lại bản cũ.
"""

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import urllib.parse
import urllib.request

PHIEN_BAN = "1.0.1"
KHO = "cauchunho143/gan-metadata-iphone"            # "ten_tai_khoan/ten_kho" trên GitHub
NHANH = "main"
THU_MUC = os.path.dirname(os.path.abspath(__file__))
TEP_MO_TA = "phien_ban.json"
THU_MUC_CU = "ban_cu"          # bản trước khi cập nhật được giữ ở đây
TOI_DA = 5 * 1024 * 1024       # không file nào của tool lớn hơn mức này
TEN_HOP_LE = re.compile(r"[A-Za-z0-9_]+\.(py|bat|command|txt|md)")


def dia_chi():
    return f"https://raw.githubusercontent.com/{KHO}/{NHANH}/"


def so_phien_ban(v):
    if not re.fullmatch(r"\d+(\.\d+){1,3}", str(v)):
        raise ValueError(f"Số phiên bản không hợp lệ: {v}")
    so = [int(x) for x in v.split(".")]
    return tuple(so + [0] * (4 - len(so)))


def _tai(ten):
    url = dia_chi() + urllib.parse.quote(ten) + f"?t={int(time.time())}"   # tránh bản lưu tạm cũ
    yc = urllib.request.Request(url, headers={"User-Agent": "gan-iphone-updater", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(yc, timeout=15) as r:
        b = r.read(TOI_DA + 1)
    if len(b) > TOI_DA:
        raise ValueError(f"File {ten} lớn bất thường")
    return b


def kiem_tra():
    """Trả về thông tin bản mới (dict) hoặc None nếu đang dùng bản mới nhất."""
    if not KHO:
        raise ValueError("Tool chưa được gắn với kho GitHub nào")
    tt = json.loads(_tai(TEP_MO_TA).decode("utf-8"))
    if so_phien_ban(tt["phien_ban"]) <= so_phien_ban(PHIEN_BAN):
        return None
    tep = tt["tep"]
    if not isinstance(tep, dict) or not tep:
        raise ValueError("Thông tin bản mới không hợp lệ")
    for ten, ma in tep.items():
        if not TEN_HOP_LE.fullmatch(ten) or not re.fullmatch(r"[0-9a-f]{64}", str(ma)):
            raise ValueError(f"Thông tin bản mới không hợp lệ: {ten}")
    return tt


def cai(tt, thu_muc=None):
    """Tải đủ và kiểm tra mọi file trước, rồi mới thay. Lỗi khi thay -> trả lại bản cũ."""
    dich = thu_muc or THU_MUC
    tam = tempfile.mkdtemp(prefix=".cap_nhat_", dir=dich)
    try:
        for ten, ma in tt["tep"].items():
            b = _tai(ten)
            if hashlib.sha256(b).hexdigest() != ma:
                raise ValueError(f"File {ten} tải về chưa đúng. GitHub có thể đang cập nhật, hãy thử lại sau ít phút")
            with open(os.path.join(tam, ten), "wb") as f:
                f.write(b)
        cu = os.path.join(dich, THU_MUC_CU)
        shutil.rmtree(cu, ignore_errors=True)
        os.makedirs(cu, exist_ok=True)
        co_san = [t for t in tt["tep"] if os.path.exists(os.path.join(dich, t))]
        for ten in co_san:
            shutil.copy2(os.path.join(dich, ten), os.path.join(cu, ten))
        da_thay = []
        try:
            for ten in tt["tep"]:
                da_thay.append(ten)
                os.replace(os.path.join(tam, ten), os.path.join(dich, ten))
                if ten.endswith(".command"):
                    os.chmod(os.path.join(dich, ten), 0o755)
        except OSError:
            for ten in da_thay:
                p = os.path.join(dich, ten)
                if ten in co_san:
                    shutil.copy2(os.path.join(cu, ten), p)
                elif os.path.exists(p):
                    os.remove(p)
            raise
    finally:
        shutil.rmtree(tam, ignore_errors=True)
