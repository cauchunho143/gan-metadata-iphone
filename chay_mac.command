#!/bin/bash
# Lần đầu, dùng chmod +x chay_mac.command rồi bấm đúp để chạy.
cd "$(dirname "$0")" || exit 1
command -v ffmpeg >/dev/null || echo "Chỉ cần FFmpeg cho video. Cài bằng brew install ffmpeg."
python3 -c "from PIL import Image; assert hasattr(Image.Exif, 'get_ifd')" 2>/dev/null || python3 -m pip install "Pillow>=10"
python3 -c "import pillow_heif" 2>/dev/null || python3 -m pip install pillow-heif -q
python3 -c "import tkinterdnd2" 2>/dev/null || python3 -m pip install tkinterdnd2 -q
python3 giao_dien_iphone.py
