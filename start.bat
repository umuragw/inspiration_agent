@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto error
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import flask,waitress,cv2,requests,pypdf,rapidocr_onnxruntime,olefile,defusedxml,tokenizers,pptx,pypdfium2" 2>nul
if errorlevel 1 (
    "%PY%" -m pip install -r requirements.txt || goto error
)
if not exist "library\images\*.*" (
    "%PY%" library_tools.py || echo Some files could not be restored. Retry with library_tools.py
)
if not exist "library\images\tpl-ml-23.webp" (
    "%PY%" library_tools.py --templates || goto error
    "%PY%" vision.py
    if exist "models\model_quantized.onnx" "%PY%" semantic.py
)
if not exist "library\vision.npz" "%PY%" vision.py
if not exist "models\model_quantized.onnx" "%PY%" model_setup.py
if not exist "library\semantic.npz" if exist "models\model_quantized.onnx" "%PY%" semantic.py
"%PY%" launch.py
if errorlevel 1 goto error
exit /b 0
:error
echo Startup failed. Please check the messages above.
pause
exit /b 1
