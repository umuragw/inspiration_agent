"""Open the local app, reusing an existing instance when possible."""
import webbrowser
import threading
import requests
from waitress import serve

url = "http://127.0.0.1:8765/"
try:
    running = "Inspiration Agent" in requests.get(url, timeout=2).text
except requests.RequestException:
    running = False

if running:
    webbrowser.open(url)
else:
    from app import app
    print("Open", url, "in a browser. Press Ctrl+C to stop.", flush=True)
    threading.Timer(1, webbrowser.open, args=(url,)).start()
    serve(app, host="127.0.0.1", port=8765, max_request_body_size=25*1024*1024)
