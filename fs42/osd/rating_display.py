import json
from pathlib import Path

from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtCore import QRectF

from fs42.osd.content_classifier import ContentType, classify_current_content
from fs42.osd.osd_config import RatingDisplayConfig
from fs42.osd.preview import SAMPLES, draw_placeholder
from fs42.osd.osd_layout import (
    frac_to_margin_px,
    frac_to_size_px,
    resolve_top_left,
)

project_root = Path(__file__).parent.parent.parent
SOCKET_FILE = "runtime/play_status.socket"


class RatingDisplay:
    def __init__(self, config: RatingDisplayConfig, preview: bool = False):
        self.config = config
        self.preview = preview
        self.rating = None
        self.title = None
        self.network_name = None
        self.pixmap = QPixmap()
        self.time_since_change = float("inf")
        self.current_content_type = ContentType.UNKNOWN
        self.check_status()

    def normalize_rating(self, value):
        # The player already normalizes the rating; uppercase to match image filenames.
        if not value:
            return None
        return str(value).strip().upper() or None

    def load_rating_image(self, rating):
        self.pixmap = QPixmap()

        if not rating:
            return

        directory = Path(self.config.directory)
        if not directory.is_absolute():
            directory = project_root / directory

        # Match the filename case-insensitively, allowing .jpg/.jpeg/.png.
        if not directory.is_dir():
            return

        for path in directory.iterdir():
            if (
                path.is_file()
                and path.suffix.lower() in (".jpg", ".jpeg", ".png")
                and path.stem.upper() == rating
            ):
                pixmap = QPixmap(str(path))
                if not pixmap.isNull():
                    self.pixmap = pixmap
                    return

    def check_status(self):
        try:
            with open(SOCKET_FILE, "r") as f:
                status = json.load(f)
        except (OSError, json.JSONDecodeError, ValueError):
            self.rating = None
            self.pixmap = QPixmap()
            self.current_content_type = ContentType.UNKNOWN
            return

        new_rating = self.normalize_rating(status.get("content_rating"))
        new_title = status.get("title")
        new_network = status.get("network_name")

        if self.preview:
            new_rating = new_rating or SAMPLES["content_rating"]

        new_type = classify_current_content()

        # Restart the display timer for a new program, channel, or rating.
        if (
            new_rating != self.rating
            or new_title != self.title
            or new_network != self.network_name
        ):
            self.time_since_change = 0.0
            self.load_rating_image(new_rating)

        self.rating = new_rating
        self.title = new_title
        self.network_name = new_network
        self.current_content_type = new_type

        # Never carry a rating bug into interstitials or other non-feature content.
        if new_type != ContentType.FEATURE and not self.preview:
            self.pixmap = QPixmap()

        # A missing rating or missing image means there is nothing to display.
        if not new_rating:
            self.pixmap = QPixmap()

    def update(self, dt):
        self.time_since_change += dt
        self.check_status()

    def draw(self, painter: QPainter, screen_w: float, screen_h: float):
        if not self.preview:
            if self.pixmap.isNull():
                return

            if self.current_content_type not in (
                ContentType.FEATURE,
                ContentType.STREAM,
            ):
                return

            if (
                not self.config.always_show
                and self.time_since_change >= self.config.display_time
            ):
                return

        w = frac_to_size_px(self.config.width, screen_w)
        h = frac_to_size_px(self.config.height, screen_h)
        x_margin_px = frac_to_margin_px(self.config.x_margin, screen_w)
        y_margin_px = frac_to_margin_px(self.config.y_margin, screen_h)

        x, y = resolve_top_left(
            screen_w,
            screen_h,
            w,
            h,
            self.config.halign,
            self.config.valign,
            x_margin_px,
            y_margin_px,
        )

        if self.pixmap.isNull():
            draw_placeholder(painter, x, y, w, h, self.rating or "RATING")
            return

        painter.save()
        painter.setOpacity(self.config.alpha)
        painter.drawPixmap(
            QRectF(x, y, w, h),
            self.pixmap,
            QRectF(self.pixmap.rect()),
        )
        painter.restore()
