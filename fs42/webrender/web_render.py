import json
import signal
from PySide6.QtCore import QUrl, QTimer, Qt
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineSettings, QWebEngineUrlRequestInterceptor
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class ApiKeyInterceptor(QWebEngineUrlRequestInterceptor):
    # only our own server gets the key - web channels can point at any third party site
    def __init__(self, api_key, server_port):
        super().__init__()
        self.api_key = api_key.encode()
        self.server_port = server_port

    def interceptRequest(self, info):
        url = info.requestUrl()
        if url.host() in LOCAL_HOSTS and url.port() == self.server_port:
            info.setHttpHeader(b"X-API-Key", self.api_key)


class WebRender(QMainWindow):
    def __init__(self):
        super().__init__()
        self.browser = QWebEngineView()

        # Configure QWebEngineSettings to enable autoplay
        settings = self.browser.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.AutoLoadImages, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.AllowRunningInsecureContent, True)

        # Set custom user agent for identification
        self.browser.page().profile().setHttpUserAgent("FieldStation42-WebRender/1.0")

        from fs42.station_manager import StationManager
        api_key = StationManager().api_key()
        self.interceptor = None
        if api_key:
            port = int(StationManager().server_conf.get("server_port", 4242))
            self.interceptor = ApiKeyInterceptor(api_key, port)
            self.browser.page().profile().setUrlRequestInterceptor(self.interceptor)

        # Set black background color
        self.browser.page().setBackgroundColor(Qt.black)

        self.setCentralWidget(self.browser)

        # Hide cursor
        self.setCursor(Qt.BlankCursor)

        # Retry logic for handling web server startup races
        self.current_url = None
        self.retry_count = 0
        self.max_retries = 3
        self.retry_delay = 2000  # 2 seconds in milliseconds

    def navigate(self, URL: str):
        # Initialize retry tracking for new URL
        self.current_url = URL
        self.retry_count = 0
        print(f"WebRender navigating to: {URL}")

        self.browser.setUrl(QUrl(URL))
        # Connect to loadFinished to simulate user interaction after page loads
        self.browser.loadFinished.connect(self._on_load_finished)

    def _retry_load(self):
        """Retry loading the current URL"""
        print(f"WebRender retrying URL: {self.current_url} (attempt {self.retry_count + 1}/{self.max_retries})")
        self.browser.setUrl(QUrl(self.current_url))

    def _on_load_finished(self, success):
        if success:
            print(f"WebRender successfully loaded: {self.current_url}")
            # Reset retry count on success
            self.retry_count = 0

            # Inject JavaScript to simulate user interaction and enable autoplay
            js_code = """
            // Simulate user interaction to enable autoplay
            document.body.click();

            // Try to enable wake lock and autoplay for media elements
            if ('wakeLock' in navigator) {
                navigator.wakeLock.request('screen').catch(e => console.log('Wake lock failed:', e));
            }

            // Find and try to play any media elements
            const mediaElements = document.querySelectorAll('video, audio');
            mediaElements.forEach(element => {
                if (element.paused) {
                    element.play().catch(e => console.log('Autoplay failed:', e));
                }
            });
            """
            self.browser.page().runJavaScript(js_code)
        else:
            # Load failed - hide any error content and show black screen
            hide_error_code = """
            document.body.style.backgroundColor = 'black';
            document.body.innerHTML = '';
            """
            self.browser.page().runJavaScript(hide_error_code)

            # Check if we should retry
            if self.retry_count < self.max_retries:
                self.retry_count += 1
                print(f"WebRender load failed for: {self.current_url}, will retry in {self.retry_delay/1000}s...")
                # Schedule retry after delay
                QTimer.singleShot(self.retry_delay, self._retry_load)
            else:
                print(f"WebRender load failed for: {self.current_url} after {self.max_retries} retries, giving up.")

class WebRenderApp(QApplication):
    def __init__(self, user_conf, queue=None):
        super().__init__([])

        self.queue = queue

        self.window = WebRender()

        # Set window properties
        if "width" in user_conf and "height" in user_conf:
            # Use specified dimensions
            width = user_conf["width"]
            height = user_conf["height"]

            # Always use frameless window (no decorations)
            self.window.setWindowFlags(Qt.FramelessWindowHint)
            self.window.resize(width, height)

            # Calculate position
            if "x" in user_conf and "y" in user_conf:
                # Use specified position
                x = user_conf["x"]
                y = user_conf["y"]
            else:
                # Center on screen
                screen = self.primaryScreen().availableGeometry()
                x = screen.center().x() - width // 2
                y = screen.center().y() - height // 2

            # Show window and position it (delay needed for X11 window managers)
            self.window.show()

            # Store position for delayed move
            def delayed_move():
                if self.window and not self.window.isHidden():
                    self.window.move(x, y)

            QTimer.singleShot(100, delayed_move)
        else:
            # Go fullscreen by default (no decorations)
            self.window.showFullScreen()
        
        # Set up timer for queue processing
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(250)  # Check every 250ms

        # Set up page refresh timer if configured
        if user_conf.get("refresh_interval", 0) > 0:
            self.refresh_timer = QTimer()
            self.refresh_timer.timeout.connect(self.window.browser.reload)
            self.refresh_timer.start(int(user_conf["refresh_interval"] * 1000))

    def tick(self):
        if self.queue and self.queue.qsize() > 0:
            msg = self.queue.get_nowait()
            print(f"WebRender received message: {msg}")
            # Handle queue messages similar to GuideApp
            if hasattr(msg, 'hide_window') or msg == "hide_window":
                print("WebRender window is shutting down now.")
                print("Stopping timer...")
                self.timer.stop()
                if hasattr(self, 'refresh_timer'):
                    self.refresh_timer.stop()
                print("Closing window...")
                self.window.close()
                print("Quitting application...")
                self.quit()
                print("WebRender shutdown complete")
                return
            # Handle key injection commands
            if isinstance(msg, str) and msg.startswith("key:"):
                key_name = msg[4:]
                if key_name not in {
                    "PageUp", "PageDown", "Enter", "Escape", "NavLeft", "NavRight",
                    "Space", "Backspace", "Clear", *"ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                    *"0123456789",
                    "Apostrophe", "Comma", "Hyphen", "Period", "Slash",
                    "Colon", "Semicolon", "Question", "Exclamation",
                }:
                    print(f"WebRender: rejected disallowed key '{key_name}'")
                    return
                event_key = {
                    "Space": " ", "Apostrophe": "'", "Comma": ",", "Hyphen": "-",
                    "Period": ".", "Slash": "/", "Colon": ":", "Semicolon": ";",
                    "Question": "?", "Exclamation": "!",
                }.get(key_name, key_name)
                event_code = f"Key{key_name}" if len(key_name) == 1 and key_name.isalpha() else key_name
                js = f"""
                document.dispatchEvent(new KeyboardEvent('keydown', {{
                    key: {json.dumps(event_key)},
                    code: {json.dumps(event_code)},
                    bubbles: true,
                    cancelable: true
                }}));
                """
                self.window.browser.page().runJavaScript(js)
                return

def web_render_runner(user_conf, queue):
    # Set up signal handler for web process - just exit cleanly
    def web_sigint_handler(sig, frame):
        print("WebRender process received SIGINT, exiting...")
        import sys
        sys.exit(0)

    signal.signal(signal.SIGINT, web_sigint_handler)

    # Set environment variables to enable autoplay
    import os
    os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = '--autoplay-policy=no-user-gesture-required --disable-web-security --allow-running-insecure-content --disable-features=VizDisplayCompositor'

    # Set graphics API before creating QApplication
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)

    app = WebRenderApp(user_conf, queue)

    # Navigate to URL after a short delay to ensure Qt is fully initialized
    def delayed_navigate():
        from fs42.station_manager import StationManager
        url = user_conf.get("web_url") or f"{StationManager().local_server_url()}/static/diagnostics.html"
        if "url" in user_conf:
            app.window.navigate(user_conf["url"])
        else:
            app.window.navigate(url)

    QTimer.singleShot(100, delayed_navigate)

    app.exec()

if __name__ == "__main__":
    import sys
    import os
    sys.path.append(os.getcwd())
    from fs42.station_manager import StationManager

    # Simple test config - customize as needed
    test_conf = {
        "url": f"{StationManager().local_server_url()}/static/diagnostics.html",
        "width": 800,
        "height": 600,
        # Uncomment to test specific positioning:
        # "x": 100,
        # "y": 100,
    }

    # Or load a station config by name
    # Uncomment and modify to use a station config:
    # from fs42.station_manager import StationManager
    # test_conf = StationManager().station_by_name("diagnostic")

    web_render_runner(test_conf, None)
