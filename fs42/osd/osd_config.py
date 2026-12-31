import string
from pathlib import Path

from pydantic import BaseModel, ValidationError, field_validator

from fs42.osd.osd_layout import HAlignment, VAlignment

STATUS_SOCKET = "runtime/play_status.socket"
STREAM_SOCKET = "runtime/stream_metadata.socket"
PRESS_SOCKET = "runtime/press.socket"

MOMENTS = ("channel_change", "during_show", "commercial", "typing", "volume", "streaming")

PERSISTENT_SECONDS = 60


class OsdConfigError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


class StatusDisplayConfig(BaseModel):
    socket_file: str = STATUS_SOCKET
    display_time: float = 2.0
    halign: HAlignment = HAlignment.LEFT
    valign: VAlignment = VAlignment.TOP
    format_text: str = "{channel_number} - {network_name}"
    text_color: tuple[int, int, int, int] = (0, 255, 0, 200)
    text_outline_width: float = 0.0
    text_outline_color: tuple[int, int, int, int] = (0, 0, 0, 255)
    font_size: int = 40
    expansion_factor: float = 1.0
    font: str | None = None
    x_margin: float = 0.1
    y_margin: float = 0.1
    delay: float = 0.0

    @field_validator("format_text")
    @classmethod
    def _check_format_text(cls, value):
        try:
            names = [name for _, name, _, _ in string.Formatter().parse(value) if name is not None]
        except ValueError as e:
            raise ValueError(f"isn't a valid template ({e})")
        if any(not name or name[0].isdigit() for name in names):
            raise ValueError("needs a name inside every {}")
        return value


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


class RatingDisplayConfig(BaseModel):
    directory: str = "runtime/ratings"
    halign: HAlignment = HAlignment.RIGHT
    valign: VAlignment = VAlignment.TOP
    width: float = 0.08
    height: float = 0.10
    x_margin: float = 0.02
    y_margin: float = 0.22
    alpha: float = 1.0
    display_time: float = 12.0
    always_show: bool = False


class StreamArtworkDisplayConfig(BaseModel):
    halign: HAlignment = HAlignment.CENTER
    valign: VAlignment = VAlignment.CENTER
    width: float = 0.28125
    height: float = 0.5
    x_margin: float = 0.0
    y_margin: float = 0.0
    alpha: float = 1.0


class VolumeDisplayConfig(BaseModel):
    display_time: float = 5.0
    halign: HAlignment = HAlignment.CENTER
    valign: VAlignment = VAlignment.BOTTOM
    color: tuple[int, int, int, int] = (0, 255, 0, 200)
    width: float = 0.4
    height: float = 0.04
    x_margin: float = 0.1
    y_margin: float = 0.375
    border_thickness: float = 2.0
    padding: float = 0.008


ITEM_CONFIGS = {
    "StatusDisplay": [StatusDisplayConfig],
    "LogoDisplay": [LogoDisplayConfig],
    "RatingDisplay": [RatingDisplayConfig],
    "StreamArtworkDisplay": [StreamArtworkDisplayConfig],
    "HybridDisplay": [LogoDisplayConfig, StatusDisplayConfig],
    "VolumeDisplay": [VolumeDisplayConfig],
}


def parse_osd_config(data) -> list[BaseModel]:
    """Turn the contents of osd.json into config models, or raise OsdConfigError listing issues"""
    if not isinstance(data, list):
        raise OsdConfigError(["the OSD config must be a list of items"])

    configs, errors = [], []
    for number, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            errors.append(f"item {number}: must be an object")
            continue

        item_type = item.get("type", "StatusDisplay")
        if not isinstance(item_type, str) or item_type not in ITEM_CONFIGS:
            print(f"[WARNING] Unrecognized osd object type: {item_type}")
            continue

        settings = {key: value for key, value in item.items() if key != "type"}
        for model in ITEM_CONFIGS[item_type]:
            try:
                configs.append(model.model_validate(settings))
            except ValidationError as e:
                for error in e.errors():
                    field = ".".join(str(part) for part in error["loc"])
                    message = f"item {number} ({item_type}): {field}: {error['msg']}"
                    if message not in errors:
                        errors.append(message)

    if errors:
        raise OsdConfigError(errors)
    return configs


def with_default_volume(configs: list[BaseModel]) -> list[BaseModel]:
    """A volume meter is always shown; unless configured, it matches the first color"""
    if any(isinstance(config, VolumeDisplayConfig) for config in configs):
        return configs
    text = next((config for config in configs if isinstance(config, StatusDisplayConfig)), None)
    return configs + [VolumeDisplayConfig(color=text.text_color) if text else VolumeDisplayConfig()]


def moments_for(config: BaseModel) -> set[str]:
    """The moments a preview should show this item in"""
    if isinstance(config, StatusDisplayConfig):
        socket = Path(config.socket_file).name
        if socket == Path(PRESS_SOCKET).name:
            return {"typing"}
        if socket == Path(STREAM_SOCKET).name:
            return {"streaming"}
        if config.display_time >= PERSISTENT_SECONDS:
            return set(MOMENTS)
        names = {name for _, name, _, _ in string.Formatter().parse(config.format_text) if name}
        # Text that only names the channel doesn't change when a commercial starts.
        if names <= {"channel_number", "network_name"}:
            return {"channel_change", "streaming"}
        return {"channel_change", "commercial", "streaming"}

    if isinstance(config, LogoDisplayConfig):
        if config.always_show or config.default_logo_permanent:
            return {"channel_change", "during_show", "typing", "volume"}
        return {"channel_change"}

    if isinstance(config, RatingDisplayConfig):
        if config.always_show:
            return {"channel_change", "during_show", "typing", "volume", "streaming"}
        return {"channel_change", "streaming"}

    if isinstance(config, StreamArtworkDisplayConfig):
        return {"streaming"}

    if isinstance(config, VolumeDisplayConfig):
        return {"volume"}

    return set(MOMENTS)
