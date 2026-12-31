from datetime import datetime

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

SAMPLES = {
    "status": "playing",
    "network_name": "WFS",
    "channel_number": 3,
    "title": "Sample Show",
    "duration": "12:00/30:00",
    "show_title": "Sample Show",
    "season": 1,
    "episode": 2,
    "year": 1985,
    "content_rating": "TV-PG",
    "digits": "3",
    "artist": "Sample Artist",
    "song": "Sample Song",
    "album": "Sample Album",
    "show": "Sample Radio Show",
    "host": "Sample Host",
    "tagline": "Sample tagline",
    "stream_title": "Sample Artist - Sample Song",
}


def with_samples(status: dict) -> dict:
    """Live values where there are any an samples for the rest"""
    live = {key: value for key, value in status.items() if value not in (None, "", -1)}
    return {"timestamp": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), **SAMPLES, **live}


def draw_placeholder(painter: QPainter, x: float, y: float, w: float, h: float, label: str):
    rect = QRectF(x, y, w, h)
    painter.save()
    painter.fillRect(rect, QColor(0, 0, 0, 120))
    painter.setPen(QPen(QColor(255, 255, 255, 220), 2, Qt.DashLine))
    painter.setBrush(Qt.NoBrush)
    painter.drawRect(rect)
    font = painter.font()
    font.setPixelSize(max(8, int(min(h / 3, w / 6))))
    painter.setFont(font)
    painter.drawText(rect, Qt.AlignCenter, label)
    painter.restore()
