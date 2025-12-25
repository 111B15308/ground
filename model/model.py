from PyQt5.QtCore import QObject, pyqtSignal
from drone.drone import Drone

class MapModel(QObject):
    # === Signals ===
    state_changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._center = {"lat": 25.033964, "lng": 121.564468}  # 預設中心（台北101）
        self._zoom = 14
        self._markers = []

        # 模擬無人機設定
        self.drone_count = 0
        self.formation = "Line"
        self.drone_configs = []
        self.drones = []

    # === Map 狀態 ===
    @property
    def center(self):
        return self._center

    @center.setter
    def center(self, val):
        self._center = val
        self.state_changed.emit()

    @property
    def zoom(self):
        return self._zoom

    @zoom.setter
    def zoom(self, val):
        self._zoom = val
        self.state_changed.emit()

    @property
    def markers(self):
        return list(self._markers)

    def add_marker(self, marker):
        self._markers.append(marker)
        self.state_changed.emit()

    def clear_markers(self):
        self._markers = []
        self.state_changed.emit()

    
    def init_drones(self):
        """根據 drone_count 與 drone_configs 初始化 Drone 物件"""
        self.drones = []
        for i, cfg in enumerate(self.drone_configs):
            drone = Drone(
                drone_id=i + 1,
                connection_string=cfg.get("connection_string", ""),
                alt=cfg.get("alt", 15),
                speed=cfg.get("speed", 5.0)
            )
            self.drones.append(drone)