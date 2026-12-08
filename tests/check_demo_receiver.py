"""Loopback demo benchmark. This mode is only packaged into QA executables."""
if "--demo-fps-client" in sys.argv:
    import json
    import os
    import time
    import zlib
    from student_app.ui.demo_overlay import DemoViewerOverlay
    from PySide6.QtCore import QEvent, QObject, QTimer

    class _PaintCounter(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Paint and self.frame != self.previous:
                self.stamps.append((time.monotonic(), self.frame))
                self.previous = self.frame
            return False

    original_frame = DemoViewerOverlay.update_frame
    original_stop = DemoViewerOverlay.stop_demo

    def qa_frame(view, jpeg):
        if not hasattr(view, "counter"):
            view.counter = _PaintCounter(view)
            view.counter.previous = view.counter.frame = 0
            view.counter.stamps = []
            view.screen_lbl.installEventFilter(view.counter)
            QTimer.singleShot(18000, QCoreApplication.quit)
        view.counter.frame = zlib.crc32(jpeg)
        original_frame(view, jpeg)

    def qa_stop(view, *args):
        if hasattr(view, "counter"):
            data = view.counter.stamps
            path = Path(os.environ["CLASSROOM_DATA_DIR"]) / "paints.json"
            pm = view._last_pixmap
            path.write_text(json.dumps({"size":[pm.width(),pm.height()], "paints":data}))
            QTimer.singleShot(25, QCoreApplication.quit)
        return original_stop(view, *args)

    DemoViewerOverlay.update_frame = qa_frame
    DemoViewerOverlay.stop_demo = qa_stop
