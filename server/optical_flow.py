"""A small, transient optical-flow measurement for one camera stream."""
from typing import NamedTuple


class FlowSample(NamedTuple):
    # All distances, including vertical ones, use the frame width as one unit.
    x: float
    y: float
    dx: float
    dy: float
    speed: float
    background_dx: float


class MotionTracker:
    """Keep one low-resolution grayscale image. Only six scalars leave capture."""

    WIDTH = 192
    CELLS = (32, 24)
    PEAKS = 32

    def __init__(self):
        self._previous = self._flow = self.sample = None
        self._disabled = False

    def update(self, cv2, bgr, mirror):
        # Keep landmark-only operation available for a minimal OpenCV build.
        if self._disabled or not hasattr(cv2, "DISOpticalFlow_create"):
            return
        try:
            self._measure(cv2, bgr, mirror)
        except cv2.error:
            # This measurement is supplemental. A backend that cannot run
            # DIS must not take down a working landmark tracker.
            self._previous = self._flow = self.sample = None
            self._disabled = True

    def _measure(self, cv2, bgr, mirror):
        if self._flow is None:
            self._flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST)
            self._flow.setUseSpatialPropagation(True)

        height, width = bgr.shape[:2]
        ratio = height / width
        rows = min(512, max(64, round(self.WIDTH * ratio)))
        small = cv2.resize(bgr, (self.WIDTH, rows))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        if mirror:
            gray = cv2.flip(gray, 1)
        previous, self._previous = self._previous, gray
        self.sample = None
        if previous is None or previous.shape != gray.shape:
            return

        # Look backwards so that vectors are located on the *current* hand.
        backward = self._flow.calc(gray, previous, None)
        grid = cv2.resize(backward, self.CELLS, interpolation=cv2.INTER_AREA)
        self.sample = self.summarize(-grid / self.WIDTH, ratio)

    @classmethod
    def summarize(cls, grid, ratio):
        import numpy as np

        # The strongest cells estimate the moving object's center and velocity.
        # Compare their vector mean with their mean speed to reject opposing
        # motions. The median over the full scene catches camera pans.
        height, width = grid.shape[:2]
        vectors = grid.reshape(-1, 2)
        squared = np.square(vectors).sum(axis=1)
        peaks = np.argpartition(squared, -cls.PEAKS)[-cls.PEAKS:]
        dx, dy = vectors[peaks].mean(axis=0)
        return FlowSample(
            (float((peaks % width).mean()) + .5) / width,
            (float((peaks // width).mean()) + .5) / height * ratio,
            float(dx), float(dy), float(np.sqrt(squared[peaks]).mean()),
            float(np.median(vectors[:, 0])),
        )
