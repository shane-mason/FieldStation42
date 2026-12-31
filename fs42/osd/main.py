import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtCore import Qt, QElapsedTimer, QPoint, QTimer

from fs42.osd.osd_config import (
    LogoDisplayConfig,
    RatingDisplayConfig,
    StatusDisplayConfig,
    StreamArtworkDisplayConfig,
    VolumeDisplayConfig,
)
from fs42.osd.osd_files import STATUS_PATH, ConfigFile, PreviewFile, write_json
from fs42.osd.osd_layout import frac_to_margin_px, frac_to_size_px, resolve_top_left
from fs42.osd.logo_display import LogoDisplay
from fs42.osd.preview import with_samples
from fs42.osd.rating_display import RatingDisplay
from fs42.stream_agent import StreamAgent
from fs42.osd.stream_artwork_display import StreamArtworkDisplay

VOLUME_SOCKET_FILE = "runtime/volume.socket"
FILE_CHECK_SECONDS = 0.5
STATUS_WRITE_SECONDS = 10
DEFAULT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

_registered_font_families: dict[str, str] = {}


def resolve_font(font_path: str | None, pixel_size: int) -> QFont:
    """
    StatusDisplayConfig.font is a TTF file path (matching the old Pillow
    ImageFont.truetype(path, size) semantics), but Qt's QFont constructor
    takes a family name, not a path. Load the file into Qt's font database
    once per path and cache the resulting family name.

    font_size is likewise pixels (Pillow semantics), not points, so it's set
    via setPixelSize rather than the QFont point-size constructor argument.
    """
    path = font_path or DEFAULT_FONT
    family = _registered_font_families.get(path)
    if family is None:
        font_id = QFontDatabase.addApplicationFont(path)
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id != -1 else []
        if families:
            family = families[0]
        else:
            print(f"[WARNING] Could not load font {path}, falling back to default")
            family = QFont().defaultFamily()
        _registered_font_families[path] = family

    font = QFont(family)
    font.setPixelSize(pixel_size)
    return font


class StatusDisplay(object):
    def __init__(self, config: StatusDisplayConfig, preview: bool = False):
        self.config = config
        self.preview = preview
        self._font = resolve_font(self.config.font, self.config.font_size)
        self._string = ""
        self._outlined_key = None
        self._outlined_pixmap = None
        self._outlined_offset = QPoint()

        self.time_since_change = 0
        self.last_status = None  # Track the last status to detect changes

        if preview:
            self._string = self._format({})
        self.check_status()

    def _format(self, status: dict) -> str:
        if self.preview:
            status = with_samples(status)
        try:
            return self.config.format_text.format_map(defaultdict(str, status))
        except (ValueError, TypeError, AttributeError, LookupError):
            return ""  # e.g. {season:02d} while there is no season

    def check_status(self, socket_file=None):
        if socket_file is None:
            socket_file = self.config.socket_file
        try:
            with open(socket_file, "r") as f:
                status = f.read()
        except OSError:
            return

        if not status.strip():
            return

        try:
            status = json.loads(status)
        except (json.JSONDecodeError, ValueError):
            print(f"Unable to parse player status, {status}")
            return

        # Check if status field changed (e.g., from "stopped" to "playing")
        status_changed = self.last_status is None or status.get("status") != self.last_status.get("status")
        self.last_status = status

        new_string = self._format(status)
        # Reset timer if text changed OR if status changed (like stopped->playing)
        if new_string != self._string or status_changed:
            self.time_since_change = -self.config.delay
            if new_string:
                self._string = new_string

    def update(self, dt):
        self.time_since_change += dt
        self.check_status()

    def _render_outlined(self, pixel_ratio: float):
        key = (self._string, pixel_ratio)
        if key == self._outlined_key:
            return
        self._outlined_key = key

        path = QPainterPath()
        path.addText(0, 0, self._font, self._string)
        path.setFillRule(Qt.WindingFill)
        scale = self.config.expansion_factor
        path = QTransform.fromScale(scale, scale).map(path)

        width = self.config.text_outline_width
        pad = width + 1
        bounds = path.boundingRect().adjusted(-pad, -pad, pad, pad).toAlignedRect()
        pixmap = QPixmap(bounds.size() * pixel_ratio)
        pixmap.setDevicePixelRatio(pixel_ratio)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(-bounds.topLeft())
        # Half of a stroke falls inside the path, so double it and cut the letters
        # back out; otherwise the outline shows through translucent text.
        pen = QPen(QColor(*self.config.text_outline_color), width * 2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.strokePath(path, pen)
        painter.setCompositionMode(QPainter.CompositionMode_DestinationOut)
        painter.fillPath(path, Qt.black)
        painter.setCompositionMode(QPainter.CompositionMode_Plus)
        painter.fillPath(path, QColor(*self.config.text_color))
        painter.end()

        self._outlined_pixmap = pixmap
        self._outlined_offset = bounds.topLeft()

    def draw(self, painter: QPainter, screen_w: float, screen_h: float):
        if not self.preview and self.time_since_change >= self.config.display_time:
            return
        if not self._string:
            return

        painter.setFont(self._font)
        metrics = painter.fontMetrics()
        text_w = metrics.horizontalAdvance(self._string) * self.config.expansion_factor
        text_h = metrics.height() * self.config.expansion_factor

        x_margin_px = frac_to_margin_px(self.config.x_margin, screen_w)
        y_margin_px = frac_to_margin_px(self.config.y_margin, screen_h)
        x, y = resolve_top_left(
            screen_w, screen_h, text_w, text_h,
            self.config.halign, self.config.valign,
            x_margin_px, y_margin_px,
        )

        if self.config.text_outline_width > 0:
            self._render_outlined(painter.device().devicePixelRatioF())
            baseline = QPoint(int(x), int(y + metrics.ascent() * self.config.expansion_factor))
            painter.drawPixmap(baseline + self._outlined_offset, self._outlined_pixmap)
            return

        painter.setPen(QColor(*self.config.text_color))
        if self.config.expansion_factor != 1.0:
            painter.save()
            painter.translate(x, y + metrics.ascent() * self.config.expansion_factor)
            painter.scale(self.config.expansion_factor, self.config.expansion_factor)
            painter.drawText(0, 0, self._string)
            painter.restore()
        else:
            painter.drawText(int(x), int(y + metrics.ascent()), self._string)


class VolumeDisplay(object):
    def __init__(self, config: VolumeDisplayConfig, preview: bool = False):
        self.config = config
        self.preview = preview
        self.volume = 0.6 if preview else 0.0
        # Start hidden until we actually see a volume message.
        self.time_since_change = float("inf")

    def check_volume(self, socket_file=VOLUME_SOCKET_FILE):
        try:
            with open(socket_file, "r") as f:
                content = f.read()
        except OSError:
            return

        if not content.strip():
            return

        try:
            status = json.loads(content)
        except (json.JSONDecodeError, ValueError):
            print(f"Unable to parse volume status, {content}")
            return

        raw_volume = status.get("volume")
        if raw_volume is None:
            return

        # The volume field can arrive in several shapes depending on the mixer:
        # "75%", "MUTED (75%)", "unknown", "MUTE", etc. Pull the first number
        # out of whatever we get so a decorated string still drives the meter. If
        # there's no number at all (e.g. "unknown"), there's nothing to show.
        match = re.search(r"\d+(?:\.\d+)?", str(raw_volume))
        if not match:
            print(f"No volume level in volume status, {raw_volume}")
            return
        pct = float(match.group())

        self.volume = max(0.0, min(1.0, pct / 100.0))
        self.time_since_change = 0.0

        # Truncate the socket so we only display each change once.
        try:
            with open(socket_file, "w"):
                pass
        except OSError:
            pass

    def update(self, dt):
        self.time_since_change += dt
        self.check_volume()

    def draw(self, painter: QPainter, screen_w: float, screen_h: float):
        if not self.preview and self.time_since_change >= self.config.display_time:
            return

        w = frac_to_size_px(self.config.width, screen_w)
        h = frac_to_size_px(self.config.height, screen_h)
        x_margin_px = frac_to_margin_px(self.config.x_margin, screen_w)
        y_margin_px = frac_to_margin_px(self.config.y_margin, screen_h)
        x, y = resolve_top_left(
            screen_w, screen_h, w, h,
            self.config.halign, self.config.valign,
            x_margin_px, y_margin_px,
        )

        color = QColor(*self.config.color)

        painter.setPen(QPen(color, self.config.border_thickness))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(int(x), int(y), int(w), int(h))

        pad_x = frac_to_margin_px(self.config.padding, screen_w)
        pad_y = frac_to_margin_px(self.config.padding, screen_h)
        inner_h = h - 2.0 * pad_y
        inner_w = (w - 2.0 * pad_x) * self.volume
        if inner_w > 0.0 and inner_h > 0.0:
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawRect(int(x + pad_x), int(y + pad_y), int(inner_w), int(inner_h))


DISPLAYS = {
    StatusDisplayConfig: StatusDisplay,
    LogoDisplayConfig: LogoDisplay,
    RatingDisplayConfig: RatingDisplay,
    StreamArtworkDisplayConfig: StreamArtworkDisplay,
    VolumeDisplayConfig: VolumeDisplay,
}


def build_objects(configs: list, preview: bool = False) -> list:
    return [DISPLAYS[type(config)](config, preview) for config in configs]


class OsdWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.config_file = ConfigFile()
        self.preview_file = PreviewFile()
        self.objects = []
        self.preview_objects = None
        self._since_file_check = 0.0
        self._status_written_at = 0.0
        self._last_status = None

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
            | Qt.X11BypassWindowManagerHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.BlankCursor)
        self.setWindowTitle("FieldStation42 OSD")

        screen = QApplication.primaryScreen()
        geom = screen.geometry() if screen else None
        if geom is not None:
            self.setGeometry(geom)

        self.config_file.poll()
        self.objects = build_objects(self.config_file.configs)
        self._check_files()

        self._elapsed = QElapsedTimer()
        self._elapsed.start()
        self._last_ns = self._elapsed.nsecsElapsed()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(int(1000 / 30))  # ~30 FPS, matching the old glfw.wait_events_timeout cadence

    def _check_files(self):
        if self.config_file.poll():
            self.objects = build_objects(self.config_file.configs)

        if self.preview_file.poll():
            preview = self.preview_file.current
            self.preview_objects = build_objects(preview.configs, preview=True) if preview else None

        self._write_status()

    def _write_status(self):
        preview = self.preview_file.current
        status = {
            "width": self.width(),
            "height": self.height(),
            "pixel_ratio": self.devicePixelRatioF(),
            "config_error": self.config_file.error,
            "preview_id": preview.id if preview else None,
            "preview_error": self.preview_file.error,
        }
        now = time.time()
        if status == self._last_status and now - self._status_written_at < STATUS_WRITE_SECONDS:
            return
        self._last_status = status
        self._status_written_at = now
        try:
            write_json(STATUS_PATH, {"time": now, **status})
        except OSError as e:
            print(f"[WARNING] Could not write {STATUS_PATH}: {e}")

    def _visible_objects(self) -> list:
        return self.objects if self.preview_objects is None else self.preview_objects

    def _tick(self):
        now_ns = self._elapsed.nsecsElapsed()
        dt = (now_ns - self._last_ns) / 1e9
        self._last_ns = now_ns

        self._since_file_check += dt
        if self._since_file_check >= FILE_CHECK_SECONDS:
            self._since_file_check = 0.0
            self._check_files()

        for obj in self._visible_objects():
            obj.update(dt)

        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)  # bilinear-scale logos, matching the old GL_LINEAR filtering

        w, h = self.width(), self.height()
        # Draw objects with StatusDisplay on top, same ordering as before.
        for obj in sorted(self._visible_objects(), key=lambda o: isinstance(o, StatusDisplay)):
            obj.draw(painter, w, h)

        painter.end()


def main():
    app = QApplication(sys.argv)

    stream_agent = StreamAgent()
    stream_agent.start()
    app.aboutToQuit.connect(stream_agent.stop)
    
    window = OsdWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
