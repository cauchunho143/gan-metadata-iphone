@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Gan metadata iPhone - Anh va video
set "PYTHON_EXE=python"
python -c "import sys, tkinter; assert sys.version_info >= (3, 9)" >nul 2>&1
if not errorlevel 1 goto ready
set "PYTHON_EXE=%LocalAppData%\Python\bin\python.exe"
"%PYTHON_EXE%" -c "import sys, tkinter; assert sys.version_info >= (3, 9)" >nul 2>&1
if not errorlevel 1 goto ready
set "PYTHON_EXE=py"
py -c "import sys, tkinter; assert sys.version_info >= (3, 9)" >nul 2>&1
if not errorlevel 1 goto ready
echo Can Python 3.9 tro len co Tkinter. Tai tai https://www.python.org/downloads/
pause
exit /b 1

:ready
"%PYTHON_EXE%" -c "from PIL import Image; assert hasattr(Image.Exif, 'get_ifd')" >nul 2>&1
if errorlevel 1 (
  echo Dang cai Pillow de xu ly anh...
  "%PYTHON_EXE%" -m pip install "Pillow>=10"
  if errorlevel 1 echo Chua cai duoc Pillow. Van co the xu ly video.
)
"%PYTHON_EXE%" -c "import pillow_heif" >nul 2>&1
if errorlevel 1 (
  echo Dang cai thu vien doc anh HEIC...
  "%PYTHON_EXE%" -m pip install pillow-heif -q
)
"%PYTHON_EXE%" -c "import tkinterdnd2" >nul 2>&1
if errorlevel 1 (
  echo Dang cai thu vien keo tha lan dau...
  "%PYTHON_EXE%" -m pip install tkinterdnd2 -q
)
rem Mot dong duy nhat: file nay co the duoc thay khi tool tu cap nhat.
"%PYTHON_EXE%" giao_dien_iphone.py || pause & exit /b
