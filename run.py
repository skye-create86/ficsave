import threading
import webbrowser
import os

from app import app

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"\nFicSave is running at http://localhost:{port}")
    print("Press Ctrl+C to stop.\n")
    threading.Timer(1.5, lambda: webbrowser.open(f'http://localhost:{port}')).start()
    app.run(debug=False, port=port, threaded=True)
