import subprocess
import threading
import time
import os
import sys
import inspect
from drone.formation_flying import FormationFlying 
from drone.drone import Drone 
from controller.drone_launcher import launch_sitl


class MissionAPI:
    def __init__(self):
        self._formation = None
        self._sitl_processes = []
        self._mavproxy_processes = []

    # -------------------------------
    # 緊急停止 / 返航
    # -------------------------------
    def emergency_stop(self):
        """緊急停止所有無人機"""
        if not self.drones:
            print("⚠️ 尚未連線任何無人機")
            return
        print("🚁 緊急停止所有無人機 (原地懸停)")
        for drone in self.drones:
            drone.hold_position()

    def return_to_launch(self):
        """所有無人機返航"""
        if not self.drones:
            print("⚠️ 尚未連線任何無人機")
            return
        print("🔙 所有無人機返航中 (切換至 RTL 模式)...")
        for drone in self.drones:
            drone.rtl()

# 建立全域實例供其他 controller 使用
mission_api = MissionAPI()
