from PyQt5 import QtWidgets, QtGui, QtCore
from PyQt5.QtWidgets import QLineEdit

class DroneConfigDialog(QtWidgets.QDialog):
    def __init__(self, index, existing_altitudes: dict):
        super().__init__()
        self.setWindowTitle(f"第 {index} 台無人機設定")
        self.resize(300, 120)  # 300 120
        self.existing_altitudes = existing_altitudes

        layout = QtWidgets.QFormLayout(self)

        # === 連線位置 (IP 與 Port) ===
        h_ip = QtWidgets.QHBoxLayout()
        label_ip = QtWidgets.QLabel("連線位置 (IP 與 Port):tcp:")

        # 前面一格：協定/IP (長)
        self.addr_input = QtWidgets.QLineEdit("127.0.0.1")
        self.addr_input.setFixedWidth(200)  # 調寬一點比較清楚

        # 後面一格：Port (短)
        self.port_input = QtWidgets.QLineEdit(str(5760 + (index - 1) * 10))
        self.port_input.setFixedWidth(80)

        # ✅ 正確加到 h_ip 內
        h_ip.addWidget(label_ip)
        h_ip.addWidget(self.addr_input)
        h_ip.addWidget(self.port_input)
        h_ip.addStretch()  

        # ✅ 加入主 layout
        layout.addRow(h_ip)

        # === 高度 (1~30 公尺) ===
        self.alt_input = QtWidgets.QSpinBox()
        self.alt_input.setRange(1, 30)
        
        # 根據 index 計算預設高度，形成錯開的效果
        base_alt = 15
        alt_step = 2
        default_alt = base_alt
        if index > 1:
            if index % 2 == 0:  # 偶數台 (2, 4, ...) 向上錯開
                default_alt = base_alt + (index // 2) * alt_step
            else:  # 奇數台 (3, 5, ...) 向下錯開
                default_alt = base_alt - ((index - 1) // 2) * alt_step
        self.alt_input.setValue(default_alt)
        layout.addRow("起飛高度 (m):", self.alt_input)

        # === 速度 (1~10 m/s) ===
        self.speed_input = QtWidgets.QDoubleSpinBox()
        self.speed_input.setRange(1, 10)
        self.speed_input.setDecimals(1)
        self.speed_input.setValue(5.0)
        layout.addRow("飛行速度 (m/s):", self.speed_input)

        # === 確認按鈕 ===
        self.confirm_btn = QtWidgets.QPushButton("確認")
        self.confirm_btn.clicked.connect(self.validate_and_accept)
        layout.addRow(self.confirm_btn)


    def validate_and_accept(self):
        """檢查輸入值是否在範圍內"""
        try:
            port = int(self.port_input.text())
        except ValueError:
            self.show_error("Port 必須是數字!")
            return

        altitude = self.alt_input.value()

        # 檢查高度是否與已存在的無人機衝突
        for drone_id, existing_alt in self.existing_altitudes.items():
            if altitude == existing_alt:
                reply = QtWidgets.QMessageBox.warning(
                    self,
                    "高度衝突警告",
                    f"起飛高度與第 {drone_id} 台無人機相同 ({altitude}m)，可能發生碰撞！\n\n您確定要使用此高度嗎？",
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.No
                )
                if reply == QtWidgets.QMessageBox.No:
                    return # 使用者選擇取消，停留在當前視窗
                break # 使用者選擇繼續，跳出迴圈繼續後續檢查

        speed = self.speed_input.value()

        if not (1000 <= port <= 10000):
            self.show_error("Port 超出輸入範圍!! (1000 ~ 10000)")
            return
        if not (1 <= altitude <= 30):
            self.show_error("高度超出輸入範圍!! (1 ~ 30)")
            return
        if not (1 <= speed <= 10):
            self.show_error("速度超出輸入範圍!! (1 ~ 10)")
            return

        self.accept()

    def show_error(self, message):
        msg = QtWidgets.QMessageBox(self)
        msg.setWindowTitle("錯誤")
        msg.setText(message)
        msg.setIcon(QtWidgets.QMessageBox.Warning)
        msg.setStandardButtons(QtWidgets.QMessageBox.Ok)
        msg.exec_()
