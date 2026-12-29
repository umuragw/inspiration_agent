@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto error
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import flask,waitress,cv2,requests,pypdf,rapidocr_onnxruntime,olefile,defusedxml,tokenizers" 2>nul
if errorlevel 1 (
    "%PY%" -m pip install -r requirements.txt || goto error
)
if not exist "models\model_quantized.onnx" "%PY%" model_setup.py
"%PY%" library_tools.py --sync || echo Some images could not be restored. Run library_tools.py --sync again.
"%PY%" launch.py
if errorlevel 1 goto error
exit /b 0
:error
echo Startup failed. Please check the messages above.
pause
exit /b 1
