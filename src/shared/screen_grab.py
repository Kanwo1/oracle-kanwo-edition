"""Capture on one Windows worker and encode the original colours for classroom video."""
from io import BytesIO
from time import monotonic
import mss
from PIL import Image


class OracleScreenGrabber:
    def __init__(self):
        self.capture = None
        self.refresh_at = 0

    def close(self):
        if self.capture is not None:
            self.capture.close()
            self.capture = None

    def grab(self, monitor):
        if self.capture is None or monotonic() >= self.refresh_at:
            self.close()
            self.capture = mss.MSS()
            self.refresh_at = monotonic() + 2
        monitors = self.capture.monitors
        index = monitor if 0 <= monitor < len(monitors) else min(1, len(monitors) - 1)
        return self.capture.grab(monitors[index])


def _encode_oracle_screen(shot, width, quality):
    w, h = shot.size
    image = Image.frombytes("RGB", shot.size, shot.raw, "raw", "BGRX")
    if 0 < width < w:
        image = image.resize((width, max(1, int(h * width / w))), Image.Resampling.BILINEAR)
    buf = BytesIO()
    q = min(98, max(30, quality))
    image.save(buf, "JPEG", quality=q, subsampling=0 if q >= 80 else 2)
    return buf.getvalue()
