from unittest.mock import patch

import pytest

from fs42.media_processor import MediaProcessor


@pytest.mark.parametrize(
    "stderr",
    [b"", b"[blackdetect] black_start:2 black_end:4 black_duration:2\n"],
    ids=["no-detections", "near-start"],
)
def test_black_detect_without_interior_breaks(stderr):
    with patch("fs42.media_processor.ffmpeg.input") as mock_input:
        output = mock_input.return_value.filter.return_value.output.return_value
        output.run.return_value = (b"", stderr)

        assert MediaProcessor.black_detect("video.mp4", 300) == []
