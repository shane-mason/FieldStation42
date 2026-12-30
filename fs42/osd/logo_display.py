import json
import sys
from pathlib import Path

from pydantic import BaseModel

from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtCore import QRectF

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from fs42 import osd_image_selector
from fs42.station_manager import StationManager
from fs42.osd.content_classifier import ContentType, classify_current_content
from fs42.osd.osd_layout import HAlignment, VAlignment, frac_to_margin_px, frac_to_size_px, resolve_top_left

SOCKET_FILE = "runtime/play_status.socket"


class LogoDisplayConfig(BaseModel):
    halign: HAlignment = HAlignment.RIGHT
    valign: VAlignment = VAlignment.TOP
    width: float = 0.112
    height: float = 0.15
    x_margin: float = 0.05
    y_margin: float = 0.05
    logo_mapping: dict[str, str] = {}
    logo_dir: str | None = None
    default_logo: str | None = None
    multi_logo: str = "single"
    always_show: bool = False
    display_time: float = 5.0
    default_show_logo: bool = True
    default_logo_permanent: bool = False
    default_logo_alpha: float = 1.0


class LogoDisplay(object):
    def __init__(self, config: LogoDisplayConfig):
        self.config = config
        self.station_manager = StationManager()

        self.current_logo_frames: list[QPixmap] = []
        self.current_logo_size: tuple[int, int] = (0, 0)
        self.current_frame_durations: list[float] = []
        self.current_frame_index: int = 0
        self.frame_timer: float = 0.0
        self.is_animated: bool = False

        self.current_channel_info: dict = {}
        self.channel_config: dict = {}
        self.time_since_change: float = float("inf")
        self.current_content_type: ContentType = ContentType.UNKNOWN
        self.current_logo_path: str | None = None
        self.is_displaying_osd_default_logo: bool = False

        self.check_status()

    # -------------------------------------------------------------------------
    # Status reading and content tracking
    # -------------------------------------------------------------------------

    def check_status(self, socket_file: str = SOCKET_FILE) -> None:
        """
        Poll the play_status socket and keep track of:
          - current channel info (network_name, title, etc.)
          - current content type (FEATURE vs bump/commercial/etc.)
          - when we last changed channel/program or returned to FEATURE.

        Behavior:
          - On network change: reset timer, reload logo, reclassify content.
          - On title change:   update content type, reset timer on first FEATURE
                               frame, reload multi-logo stations.
          - On no net/title change: still detect transitions from non-FEATURE
                                    to FEATURE (e.g., coming back from break)
                                    and reset timer / reload multi-logo logos.
        """
        try:
            with open(socket_file, "r") as f:
                status = json.loads(f.read())
        except Exception as e:
            print(f"Unable to parse player status for logo: {e}")
            return

        prev_net = self.current_channel_info.get("network_name")
        prev_title = self.current_channel_info.get("title")
        prev_type = self.current_content_type

        new_net = status.get("network_name")
        new_title = status.get("title")

        # Always update current_channel_info to what we just read
        self.current_channel_info = status

        # Always classify the current content so our draw() logic is up to date
        new_type = classify_current_content()
        self.current_content_type = new_type

        # 1) Network change: new station or channel
        if new_net != prev_net:
            self.time_since_change = 0.0
            self.load_logo_for_channel(status)
            return

        # 2) Same network, but title changed (likely program change or interstitial)
        if new_title != prev_title:
            # If we just entered FEATURE content, reset the timer
            if prev_type != ContentType.FEATURE and new_type == ContentType.FEATURE:
                self.time_since_change = 0.0

            # Reload logo on any title change — show-specific (tag-based) logos
            # may differ between shows, and multi-logo stations should reshuffle
            self.load_logo_for_channel(status)

            return

        # 3) Same network and same title, but content type may have changed
        #    (e.g., we returned from a bump/commercial to FEATURE, but title
        #    stayed the same).
        if prev_type != ContentType.FEATURE and new_type == ContentType.FEATURE:
            self.time_since_change = 0.0
            if self._is_multi_logo():
                self.load_logo_for_channel(status)

    # -------------------------------------------------------------------------
    # Logo loading
    # -------------------------------------------------------------------------

    def _is_multi_logo(self) -> bool:
        if self.is_displaying_osd_default_logo:
            return osd_image_selector.is_multi(self.config.multi_logo)
        return osd_image_selector.is_multi(self.channel_config.get("multi_logo"))

    def load_animated_gif(self, path: str) -> bool:
        try:
            from PIL import Image

            self.clear_logo_frames()
            with Image.open(path) as img:
                frames: list[QPixmap] = []
                durations: list[float] = []
                width, height = img.size

                for i in range(img.n_frames):
                    img.seek(i)
                    frame = img.convert("RGBA")
                    duration = max(img.info.get("duration", 100) / 1000.0, 0.01)
                    fw, fh = frame.size

                    qimg = QImage(frame.tobytes(), fw, fh, QImage.Format.Format_RGBA8888).copy()
                    frames.append(QPixmap.fromImage(qimg))
                    durations.append(duration)

                self.current_logo_frames = frames
                self.current_frame_durations = durations
                self.current_logo_size = (width, height)
                self.current_frame_index = 0
                self.frame_timer = 0.0
                self.is_animated = len(frames) > 1

                print(f"[INFO] Loaded animated logo: {path}")
                return True

        except Exception as e:
            print(f"[ERROR] Error loading animated logo {path}: {e}")
            self.clear_logo_frames()
            return False

    def clear_logo_frames(self) -> None:
        self.current_logo_frames = []
        self.current_logo_path = None
        self.current_frame_durations = []
        self.current_frame_index = 0
        self.frame_timer = 0.0
        self.is_animated = False

    def load_static_logo(self, path: str) -> None:
        self.clear_logo_frames()
        try:
            pixmap = QPixmap(path)
            if pixmap.isNull():
                raise ValueError(f"Could not decode image: {path}")
            self.current_logo_frames = [pixmap]
            self.current_frame_durations = [0.0]
            self.current_logo_size = (pixmap.width(), pixmap.height())
            self.current_frame_index = 0
            self.frame_timer = 0.0
            self.is_animated = False
            print(f"[INFO] Loaded static logo: {path}")
        except Exception as e:
            print(f"[ERROR] Error loading static logo {path}: {e}")
            self.clear_logo_frames()

    def load_logo_for_channel(self, info: dict) -> None:
        logo_path: Path | None = None
        self.channel_config = {}
        self.is_displaying_osd_default_logo = False

        net = info.get("network_name")
        show_logo = True

        if net:
            try:
                station = self.station_manager.station_by_name(net)
                if isinstance(station, dict):
                    self.channel_config = station

                    if station.get("show_logo", True) is False:
                        show_logo = False
                        self.clear_logo_frames()
                        return

                    choice = osd_image_selector.select_station_logo(station, info.get("file_path"))
                    if choice:
                        logo_path = choice.path
                else:
                    print(f"[WARNING] No station data for {net}")
            except Exception as e:
                print(f"[ERROR] Failed to get station data for {net}: {e}")

        if not logo_path and show_logo:
            if self.config.default_show_logo:
                choice = osd_image_selector.select_global_logo(
                    self.config.logo_dir,
                    self.config.default_logo,
                    self.config.multi_logo,
                    self.channel_config,
                    info.get("file_path"),
                )
                if choice:
                    logo_path = choice.path
                    self.is_displaying_osd_default_logo = True
                elif self.config.logo_dir or self.config.default_logo:
                    print(
                        f"[WARNING] OSD default logo not found: {self.config.logo_dir or self.config.default_logo}"
                    )

        if logo_path and logo_path.exists():
            if self.current_logo_path == str(logo_path) and not self._is_multi_logo():
                return

            self.current_logo_path = str(logo_path)
            if str(logo_path).lower().endswith(".gif"):
                if not self.load_animated_gif(str(logo_path)):
                    self.load_static_logo(str(logo_path))
            else:
                self.load_static_logo(str(logo_path))
        else:
            self.clear_logo_frames()
            self.is_displaying_osd_default_logo = False

    # -------------------------------------------------------------------------
    # Update & Draw
    # -------------------------------------------------------------------------

    def update(self, dt: float) -> None:
        self.time_since_change += dt
        self.check_status()

        if self.is_animated and self.current_logo_frames:
            self.frame_timer += dt
            dur = self.current_frame_durations[self.current_frame_index]
            if dur <= 0.0:
                dur = 0.1
            if self.frame_timer >= dur:
                self.frame_timer -= dur
                self.current_frame_index = (
                    self.current_frame_index + 1
                ) % len(self.current_logo_frames)

    def draw(self, painter: QPainter, screen_w: float, screen_h: float) -> None:
        if (
            not self.current_logo_frames
            or self.current_frame_index >= len(self.current_logo_frames)
        ):
            return

        if self.current_content_type != ContentType.FEATURE:
            return

        if self.is_displaying_osd_default_logo:
            permanent = self.config.default_logo_permanent
        else:
            permanent = self.channel_config.get("logo_permanent", False)

        display_time = (
            float(self.channel_config.get("logo_display_time"))
            if not self.is_displaying_osd_default_logo
            and self.channel_config.get("logo_display_time") is not None
            else self.config.display_time
        )

        if (
            not permanent
            and not self.config.always_show
            and self.time_since_change >= display_time
        ):
            return

        width = float(self.channel_config.get("logo_width", self.config.width))
        height = float(self.channel_config.get("logo_height", self.config.height))

        x_margin = float(self.channel_config.get("logo_x_margin", self.config.x_margin))
        y_margin = float(self.channel_config.get("logo_y_margin", self.config.y_margin))

        halign_str = self.channel_config.get("logo_halign", self.config.halign.value)
        valign_str = self.channel_config.get("logo_valign", self.config.valign.value)

        try:
            halign = HAlignment[halign_str.upper()]
        except Exception:
            halign = self.config.halign

        try:
            valign = VAlignment[valign_str.upper()]
        except Exception:
            valign = self.config.valign

        w = frac_to_size_px(width, screen_w)
        h = frac_to_size_px(height, screen_h)
        x_margin_px = frac_to_margin_px(x_margin, screen_w)
        y_margin_px = frac_to_margin_px(y_margin, screen_h)
        x, y = resolve_top_left(screen_w, screen_h, w, h, halign, valign, x_margin_px, y_margin_px)

        pixmap = self.current_logo_frames[self.current_frame_index]

        alpha = (
            self.config.default_logo_alpha
            if self.is_displaying_osd_default_logo
            else float(
                self.channel_config.get("logo_alpha", self.config.default_logo_alpha)
            )
        )

        painter.setOpacity(alpha)
        painter.drawPixmap(QRectF(x, y, w, h), pixmap, QRectF(pixmap.rect()))
        painter.setOpacity(1.0)
