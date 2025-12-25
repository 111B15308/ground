import json
import dronekit
from drone.formation_flying import FormationFlying
import threading
from PyQt5.QtCore import QObject
from PyQt5 import QtWidgets, QtWebEngineWidgets, QtCore
from view.settings_dialog import SettingsDialog
from view.drone_config_dialog import DroneConfigDialog
from view.view import MapView
from controller.mission_api import mission_api
from dronekit import connect, VehicleMode, LocationGlobalRelative
from drone.drone import Drone
from geopy.distance import geodesic
import time
import os
from model import helpers, formation_setting # ✅ 匯入 helpers 和 formation_setting


class MapController(QObject):
    def __init__(self, model, view, drone_count):
        super().__init__()
        self.model = model
        self.view = view
        
        self.map_loaded = False  # 新增 flag，預設 False，等 WebView 載入完成後觸發
        self.drones = []
        self.current_wp_index = 0
        self.sequence_flying = False  # 防止重複啟動任務的鎖
        self.stop_sequence_flag = threading.Event() # ✅ (修正1) 統一使用 Event 物件
        self.formation_deployed = False # ✅ (新增3) 用於檢查隊形是否已展開
        self.collision_detected = False # ✅ (新增) 碰撞偵測旗標，防止重複警告
        self.timer = QtCore.QTimer()
        self.timer.timeout.connect(self.refresh_status)
        self.timer.timeout.connect(self.update_all_states)
        self.timer.timeout.connect(self._check_for_collisions) # ✅ (新增) 定期檢查碰撞
        self.timer.start(1000)  # 每 1000ms (1秒) 更新一次

        # connect UI buttons (top_bar 隱藏但按鈕物件存在)
        #self.view.add_btn.clicked.connect(self.on_add_marker_clicked)
        #self.view.center_btn.clicked.connect(self.on_center_clicked)
        self.view.deploy_btn.clicked.connect(self._on_deploy_formation) # ✅ (修正2) 綁定展開隊型按鈕
        self.view.arm_takeoff_btn.clicked.connect(self._on_arm_and_takeoff_all)
        self.view.fly_btn.clicked.connect(self._on_fly_to_next_wp)
        self.view.seq_btn.clicked.connect(self._on_fly_sequence) # ✅ 這個按鈕現在會根據無人機數量決定行為
        # self.view.formation_btn.clicked.connect(self._on_fly_formation_mission) # 此按鈕已合併至 seq_btn
        self.view.clear_btn.clicked.connect(self.on_clear_markers)
        self.view.stop_btn.clicked.connect(self.on_emergency_stop)
        self.view.rtl_btn.clicked.connect(self.on_rtl)

        # connect from JS (右鍵航點) -> Bridge slot emits waypointAdded signal
        self.view.bridge.waypointAdded.connect(self.on_waypoint_added)

        # IMPORTANT: 等 WebView 載入完成後再 sync（避免 setCenter 等函式尚未定義）
        self.view.webview.page().loadFinished.connect(self.on_map_loaded)
        self.view.connect_btn.clicked.connect(lambda: self.on_connect_clicked(drone_count))

    def sync_model_to_view(self, reset_center=False):
        c = self.model.center
        z = self.model.zoom
        if reset_center:
            self.view.run_js(f"setCenter({c['lat']}, {c['lng']}, {z});")
        self.view.run_js("clearMarkers();")
        coords = []
        for m in self.model.markers:
            label = (m.get("label") or "").replace("'", "\\'")
            self.view.run_js(f"addMarker('{m['id']}', {m['lat']}, {m['lng']}, '{label}');")
            coords.append([m['lat'], m['lng']])
        if len(coords) > 1:
            self.view.run_js(f"drawPath({json.dumps(coords)});")
    
    def on_map_loaded(self, ok):
        if ok:
            print("✅ 地圖載入完成")
            self.map_loaded = True
            # 地圖載入完成後，再同步 model 航點到 view
            self.sync_model_to_view(reset_center=True)
        else:
            print("❌ 地圖載入失敗")

    def on_connect_clicked(self, drone_count):
        """
        使用者點擊「連線」後的邏輯。
        為每台無人機彈出設定視窗，讓使用者手動輸入連線資訊。
        """
        # 如果 self.drones 不存在或為空，則初始化
        if not hasattr(self, "drones") or not self.drones:
            self.drones = [None] * drone_count

        # 確保列表長度足夠
        while len(self.drones) < drone_count:
            self.drones.append(None)
        
        # 收集已設定的無人機高度，用於檢查衝突 {drone_id: alt}
        existing_altitudes = {}
        for existing_drone in self.drones:
            if existing_drone:
                existing_altitudes[existing_drone.id] = existing_drone.alt

        # 依序設定每台無人機
        for i in range(drone_count):
            # 如果該無人機已存在且已連線，則跳過
            if self.drones[i] and self.drones[i].connected:
                print(f"🟢 Drone {i+1} 已連線，跳過。")
                continue
            # 彈出設定視窗
            config_dialog = DroneConfigDialog(i + 1, existing_altitudes)
            if config_dialog.exec_() != QtWidgets.QDialog.Accepted:
                print(f"🟡 使用者取消設定 Drone {i+1}，連線流程中止。")
                # 如果中途取消，則終止整個連線流程，但保留已連線的無人機
                break 

            # 從視窗取得使用者輸入的資訊
            address = config_dialog.addr_input.text().strip()
            port = int(config_dialog.port_input.text())
            alt = config_dialog.alt_input.value()
            speed = config_dialog.speed_input.value()
            connection_str = f"{address}:{port}"

            # 建立 Drone 物件
            drone = Drone(drone_id=i + 1, connection_string=connection_str, alt=alt, speed=speed)

            # 明確地呼叫 connect 方法
            drone.connect()
            
            # 將建立的 drone 物件 (無論成功與否) 存入列表中
            self.drones[i] = drone
            # 如果連線成功，將其高度加入檢查列表，供下一台無人機檢查
            if drone.connected:
                existing_altitudes[drone.id] = drone.alt

        # --- 所有連線嘗試結束後，一次性更新模型和 mission_api ---
        self.model.drones = self.drones
        mission_api.drones = self.drones
        
        success_count = sum(1 for d in self.drones if d and d.connected)
        print(f"📡 完成連線流程，共 {success_count}/{drone_count} 台無人機成功連線。")

    def refresh_status(self):
        self.view.update_status_panels(self.model.drones)    

    def update_all_states(self):
        """定期更新所有無人機狀態到地圖"""
        if not getattr(self, "map_loaded", False):
            return
        states = {}
        for drone in self.model.drones:
            s = drone.get_state()
            if s:
                states[drone.id] = {
                    "lat": s["lat"],
                    "lon": s["lon"],
                    "alt": s["alt"],
                    "speed": s["speed"],
                    "yaw": s["yaw"],
                    "mode": s["mode"]
                }
        if states:
            self.view.update_drone_positions(states)

    def _check_for_collisions(self):
        """
        定期檢查所有無人機之間是否存在碰撞風險。
        """
        # 如果已經偵測到碰撞，或無人機數量不足，則不執行
        if self.collision_detected or not self.drones or len(self.drones) < 2:
            return

        # 1. 收集所有已解鎖無人機的當前狀態
        active_drones_states = []
        for drone in self.drones:
            if drone and drone.connected:
                state = drone.get_state()
                # 只檢查已解鎖且有有效位置的無人機
                if state and state.get("armed"):
                    active_drones_states.append({"id": drone.id, **state})

        if len(active_drones_states) < 2:
            return

        # 2. 兩兩比較無人機的位置
        for i in range(len(active_drones_states)):
            for j in range(i + 1, len(active_drones_states)):
                drone_a = active_drones_states[i]
                drone_b = active_drones_states[j]

                # 檢查垂直距離
                alt_diff = abs(drone_a['alt'] - drone_b['alt'])
                if alt_diff < 1.0:  # 垂直距離小於 1 公尺
                    # 檢查水平距離
                    pos_a = (drone_a['lat'], drone_a['lon'])
                    pos_b = (drone_b['lat'], drone_b['lon'])
                    horizontal_dist = geodesic(pos_a, pos_b).meters

                    if horizontal_dist < 1.0: # 水平距離也小於 1 公尺
                        print(f"💥 碰撞偵測！ Drone {drone_a['id']} 與 Drone {drone_b['id']} 位置重疊！")
                        self.collision_detected = True # 設定旗標，避免重複警告
                        # 顯示緊急警告並執行緊急停止
                        self.view.show_critical_alert(
                            f"Drone {drone_a['id']} 和 Drone {drone_b['id']} 發生碰撞，全機已緊急停止！"
                        )
                        self.on_emergency_stop()
                        return # 偵測到一次碰撞後即停止本次檢查

    def on_clear_markers(self):
        """清除模型中的航點，並呼叫 JS 清除地圖上的圖示和線條"""
        self.model.clear_markers()
        self.view.run_js("clearMarkers();")  # ✅ 呼叫 JS 清除圖示和紅線
        self.formation_deployed = False # ✅ (新增3) 清除航點後，重設展開狀態
        self.current_wp_index = 0  # ✅ 將航點索引重設為 0

    def on_waypoint_added(self, lat, lng):
        if lat is None or lng is None:
            print("❌ 無效航點")
            return
        marker = {
            "id": f"m{len(self.model.markers)+1}",
            "lat": float(lat),
            "lng": float(lng),
            "label": f"第{len(self.model.markers)+1}航點"
        }
        self.model.add_marker(marker)
        self.sync_model_to_view()

    def _fly_formation_to_next_wp(self):
        """
        (群飛模式) 計算隊形在下一個虛擬航點的位置，並命令所有無人機飛過去。
        """
        wp_index = self.current_wp_index
        virtual_waypoint_obj = LocationGlobalRelative(
            self.model.markers[wp_index]["lat"],
            self.model.markers[wp_index]["lng"],
            self.drones[0].alt # 使用第一台無人機的高度作為基準
        )

        # 決定隊形朝向：使用前一個航點到當前航點的方向
        if wp_index > 0:
            prev_wp_obj = LocationGlobalRelative(
                self.model.markers[wp_index - 1]["lat"],
                self.model.markers[wp_index - 1]["lng"],
                self.drones[0].alt
            )
            bearing = helpers.get_bearing(prev_wp_obj, virtual_waypoint_obj)
        else:
            # 如果是第一個航點，沒有前一個點，暫時不設定特定朝向
            bearing = None

        # 獲取並設定當前隊形
        num_drones = len(self.drones)
        formation_name = getattr(self.model, "formation", "Wedge")
        formation_setting.set_formation(formation_name, num_drones, leader_id=1)

        # 使用 FormationFlying 類來執行飛行
        formation_flyer = FormationFlying(self.drones)
        print(f"🚁 群飛編隊飛往第 {wp_index + 1} 個航點...")
        
        # ✅ 修正：傳入 self.drones 以使用獨立高度
        target_positions = helpers.calculate_formation_positions_at_waypoint(self.drones, virtual_waypoint_obj, bearing)

        def fly_thread():
            try:
                # --- 1. ✅ 恢復前置檢查 ---
                # 檢查當前位置是否正確 (wp_index-1)，朝向是否已對準當前目標 (wp_index)
                is_ready = False
                if wp_index > 0:
                    prev_wp_marker = self.model.markers[wp_index - 1]
                    prev_wp_obj = LocationGlobalRelative(prev_wp_marker['lat'], prev_wp_marker['lng'], self.drones[0].alt)
                    expected_positions = helpers.calculate_formation_positions_at_waypoint(self.drones, prev_wp_obj, bearing)
                    is_ready = formation_flyer.verify_formation_and_orientation(expected_positions, bearing, self.stop_sequence_flag)
                else: # 如果是飛向第一個點 (在展開隊型後)，則不需要前置檢查
                    is_ready = True
                
                # --- 2. 執行飛行 ---
                if is_ready and not self.stop_sequence_flag.is_set():
                    formation_flyer.waypoint_following(list(target_positions.values()), self.stop_sequence_flag)
            except Exception as e:
                print(f"❌ 手動群飛執行緒發生錯誤: {e}")
            finally:
                self.sequence_flying = False # 解鎖
                print("手動群飛執行緒已結束。")
        
        threading.Thread(target=fly_thread, daemon=True).start()

    def _on_fly_to_next_wp(self):
        """讓 Drone1 飛往下一個航點"""
        if not hasattr(self, "current_wp_index"):
            self.current_wp_index = 0  # ✅ 初始化航點索引

        if not self.model.markers:
            print("❌ 尚未設定航點")
            return
        if not self.drones:
            print("❌ 尚未連線任何無人機")
            return

        if self.current_wp_index >= len(self.model.markers):
            print("✅ 已抵達最後一個航點")
            return
        
        # ✅ (新增3) 檢查隊形是否已展開
        if len(self.drones) > 1 and not self.formation_deployed:
            self.view.show_warning("還未展開無人機隊型!")
            return

        # ✅ 檢查是否為群飛模式
        if len(self.drones) > 1:
            # ✅ 檢查是否已有任務在執行
            if self.sequence_flying:
                self.view.show_warning("任務已在執行中，請勿重複點擊！")
                return
            self.sequence_flying = True # ✅ 上鎖
            self.stop_sequence_flag.clear() # ✅ (修正1) 重設停止旗標

            self._fly_formation_to_next_wp()
            self.current_wp_index += 1 # 指向下一個目標
            return

        # --- 以下為單機模式的原始邏輯 ---
        wp = self.model.markers[self.current_wp_index]
        lat, lon = wp["lat"], wp["lng"]

        try:
            drone = self.drones[0]
            # ✅ 1. 在飛行前檢查是否已解鎖
            if not drone.get_state().get("armed"):
                self.view.show_warning("無人機還未解鎖!")
                return

            vehicle = drone.vehicle
            alt = vehicle.location.global_relative_frame.alt
            print(f"🛫 Drone1 飛往第 {self.current_wp_index + 1} 個航點: ({lat}, {lon}, {alt})")

            # 若不是 GUIDED 模式就切換
            if vehicle.mode.name != "GUIDED":
                vehicle.mode = VehicleMode("GUIDED")
                time.sleep(1)

            # ✅ 2. 記錄飛行前的位置
            start_pos = vehicle.location.global_relative_frame

            # ✅ 設定機頭朝向目標點
            # WP_YAW_BEHAVIOR=1: FACE NEXT WAYPOINT
            if vehicle.parameters['WP_YAW_BEHAVIOR'] != 1:
                vehicle.parameters['WP_YAW_BEHAVIOR'] = 1

            # ✅ 送出飛行指令
            vehicle.simple_goto(LocationGlobalRelative(lat, lon, alt))

            # ✅ 3. 延遲一小段時間後，檢查無人機是否移動
            time.sleep(2) # 等待 2 秒讓無人機有時間反應
            current_pos = vehicle.location.global_relative_frame
            distance_moved = geodesic(
                (start_pos.lat, start_pos.lon),
                (current_pos.lat, current_pos.lon)
            ).meters

            # ✅ 4. 判斷是否成功飛行
            if distance_moved < 0.5: # 如果移動距離小於 0.5 公尺，視為未成功飛行
                print("⚠️ 未成功飛行，目標航點將保持不變。")
                # 因為沒有成功飛行，所以不增加 current_wp_index
            else:
                print("✅ 飛行指令已成功執行，無人機移動中。")
                self.current_wp_index += 1  # 成功飛行，移到下一個航點

        except Exception as e:
            print(f"⚠️ 飛行指令失敗: {e}")
    
    def _on_arm_and_takeoff_all(self):
        """所有已連線的無人機進入GUIDED並起飛到設定高度"""
        if not self.drones:
            print("❌ 尚未連線任何無人機")
            return

        print("🟡 所有無人機準備解鎖並起飛...")

        def arm_and_takeoff_task(drone: Drone):
            """單台無人機的解鎖與起飛任務，用於背景執行緒"""
            try:
                print(f"🚁 Drone {drone.id} 開始解鎖程序...")
                drone.set_guided_and_arm()  # 執行阻塞的解鎖與模式切換
                print(f"🚁 Drone {drone.id} 解鎖完成，開始起飛...")
                drone.takeoff(drone.alt)  # 執行阻塞的起飛
            except Exception as e:
                print(f"⚠️ Drone {drone.id} 解鎖或起飛失敗: {e}")

        for drone in self.drones:
            if not drone.connected:
                print(f"⛔ Drone {drone.id} 未連線，略過起飛。")
                continue
            # 為每台無人機啟動一個背景執行緒來執行完整的解鎖+起飛流程
            thread = threading.Thread(target=arm_and_takeoff_task, args=(drone,), daemon=True)
            thread.start()

        print("✅ 所有無人機的起飛指令已送出 (背景執行中)。")

    def _on_deploy_formation(self):
        """
        點擊「展開隊型」按鈕的邏輯。
        執行兩階段部署：位置就位 -> 姿態就位。
        """
        # --- 1. 前置條件檢查 ---
        if len(self.drones) <= 1:
            self.view.show_warning("此功能需要至少 2 台已連線的無人機。")
            return
        if len(self.model.markers) < 1: # 至少需要1個航點來決定朝向
            self.view.show_warning("請至少在地圖上設定 1 個航點以決定初始朝向。")
            return
        if self.sequence_flying:
            self.view.show_warning("任務已在執行中，請勿重複點擊！")
            return
        
        # 檢查所有無人機是否都已解鎖
        for drone in self.drones:
            if not drone.get_state().get("armed"):
                self.view.show_warning(f"Drone {drone.id} 尚未解鎖，無法展開隊型！")
                return

        # --- 2. 準備部署參數 ---
        self.sequence_flying = True # 上鎖
        self.stop_sequence_flag.clear() # 重設停止旗標

        # 獲取並設定隊形
        num_drones = len(self.drones)
        formation_name = getattr(self.model, "formation", "Wedge")
        formation_setting.set_formation(formation_name, num_drones, leader_id=1)

        # --- 3. 計算部署位置與姿態 ---
        first_wp_marker = self.model.markers[0]
        leader_target_pos = LocationGlobalRelative(first_wp_marker['lat'], first_wp_marker['lng'], self.drones[0].alt)
        
        second_wp_marker = self.model.markers[1]
        second_wp_obj = LocationGlobalRelative(second_wp_marker['lat'], second_wp_marker['lng'], self.drones[0].alt)
        target_bearing = helpers.get_bearing(leader_target_pos, second_wp_obj)

        # --- 4. 啟動背景執行緒 ---
        def deploy_thread():
            try:
                formation_flyer = FormationFlying(self.drones)
                # ✅ 恢復並行模式：讓所有無人機同時就位並轉向
                target_positions = helpers.calculate_formation_positions_at_waypoint(self.drones, leader_target_pos, target_bearing)
                formation_flyer.deploy_and_orient_formation(list(target_positions.values()), target_bearing, self.stop_sequence_flag)
                
                if not self.stop_sequence_flag.is_set():
                    self.formation_deployed = True # 標記為已成功展開
                    self.current_wp_index = 1 # ✅ 將下一個航點索引設為1，代表下次從航點2開始飛
                    print("▶️ 編隊已準備就緒，可以開始執行航線任務。")
            except Exception as e:
                print(f"❌ 展開隊型執行緒發生錯誤: {e}")
            finally:
                self.sequence_flying = False # 解鎖
                print("展開隊型執行緒已結束。")

        print("🚀 啟動展開隊型背景執行緒...")
        threading.Thread(target=deploy_thread, daemon=True).start()

    # === 新增：控制按鈕事件 ===
    def on_emergency_stop(self):
        print("⚠️ 按下緊急停止")
        self.stop_sequence_flag.set() # ✅ (修正) 設定停止旗標，通知背景執行緒終止
        # 這裡不重設 self.current_wp_index，以便下次可以從同一個航點繼續
        mission_api.emergency_stop()

    def on_rtl(self):
        print("🟢 按下返回Home")
        mission_api.return_to_launch()
    
    def _on_fly_sequence(self):
        """Drone1 依序飛往剩下的航點（背景執行緒）"""
        # ✅ 整合邏輯：根據無人機數量決定行為
        if len(self.drones) > 1:
            print("🚁 偵測到多台無人機，啟動群飛循序任務...")
            
            # ✅ (新增3) 檢查隊形是否已展開
            if not self.formation_deployed:
                self.view.show_warning("還未展開無人機隊型!")
                return

            self._on_fly_formation_mission()
            return

        if not self.drones or not self.model.markers: # 單機模式的檢查
            print("❌ 尚未連線或未設定航點")
            return
        
        # ✅ 檢查是否已有循序飛行任務在執行
        if self.sequence_flying:
            print("⚠️ 循序飛行任務已在執行中，請勿重複點擊。")
            return
        self.sequence_flying = True # ✅ 上鎖
        self.stop_sequence_flag.clear() # ✅ (修正1) 重設停止旗標

        # ✅ 增加未解鎖警告
        drone = self.drones[0]
        if not drone.get_state().get("armed"):
            self.view.show_warning("無人機還未解鎖!")
            return

        def sequence_thread():
            drone = self.drones[0]  # 目前只控制 Drone1
            vehicle = drone.vehicle

            try:
                while self.current_wp_index < len(self.model.markers):
                    # ✅ 在每個迴圈開始時檢查停止旗標
                    if self.stop_sequence_flag.is_set():
                        print("🛑 循序飛行任務被手動終止。")
                        break

                    wp = self.model.markers[self.current_wp_index]
                    lat, lon = wp["lat"], wp["lng"]
                    alt = vehicle.location.global_relative_frame.alt
                    print(f"🛫 Drone1 飛往第 {self.current_wp_index + 1} 個航點: ({lat}, {lon}, {alt})")

                    # 確保 GUIDED 模式
                    if vehicle.mode.name != "GUIDED":
                        vehicle.mode = VehicleMode("GUIDED")
                        time.sleep(1)

                    # 增加飛行確認機制
                    start_pos = vehicle.location.global_relative_frame
                    vehicle.simple_goto(LocationGlobalRelative(lat, lon, alt))
                    time.sleep(2) # 等待反應
                    current_pos = vehicle.location.global_relative_frame
                    distance_moved = geodesic((start_pos.lat, start_pos.lon), (current_pos.lat, current_pos.lon)).meters

                    if distance_moved < 0.5:
                        print(f"⚠️ Drone1 未能成功飛往第 {self.current_wp_index + 1} 個航點，任務終止。")
                        break

                    # 等待到達航點
                    while True:
                        # ✅ 在等待時也檢查停止旗標
                        if self.stop_sequence_flag.is_set():
                            break
                        current = vehicle.location.global_relative_frame
                        dist_to_target = geodesic((current.lat, current.lon), (lat, lon)).meters
                        if dist_to_target < 1.0: # 到達半徑 1 公尺內
                            break
                        time.sleep(1)

                    if self.stop_sequence_flag.is_set(): continue # 如果是手動停止，直接跳到 while 迴圈的開頭進行最終檢查

                    print(f"✅ Drone1 抵達第 {self.current_wp_index + 1} 個航點")
                    self.current_wp_index += 1

                print("✅ Drone1 已完成或終止循序飛行任務")
            finally:
                # ✅ 使用 finally 確保任務無論如何結束，都會解鎖
                self.sequence_flying = False
                self.formation_deployed = False # ✅ (新增3) 任務結束後，需要重新展開

        # 啟動背景執行緒
        threading.Thread(target=sequence_thread, daemon=True).start()

    def _execute_formation_mission_thread(self, all_drone_missions: dict):
        """
        在背景執行緒中執行完整的群飛任務。
        """
        try:
            # 1. 轉置航線，方便依序讀取
            transposed_missions = helpers.transpose_to_location_relative(all_drone_missions)
            if not transposed_missions:
                print("❌ 航線轉置失敗，任務中止。")
                return

            # 2. 建立一個 FormationFlying 的實例來控制所有無人機
            # 注意：這裡的 FormationFlying 不再自己連線，而是直接使用 controller 建立好的 drone 物件
            formation_flyer = FormationFlying(self.drones)
            
            # ✅ 因為 "展開隊型" 已經處理了到航點1的飛行，所以這裡直接從航點2開始
            # 我們可以在這裡做一次前置檢查，確保從航點1出發的狀態是正確的

            # 4. 依序執行後續航點
            for waypoint_id, waypoints in transposed_missions.items():
                if self.stop_sequence_flag.is_set():
                    print("🛑 群飛任務被手動終止。")
                    break
                
                # ✅ 修正：跳過航點1 (因為 "展開隊型" 已處理)，並正確遍歷到最後一個航點
                if waypoint_id < 2:
                    continue

                # 顯示的航點ID應為使用者感知的ID，即 2, 3, ...
                # 而總數就是使用者點擊的數量
                formation_flyer.waypoint_following(waypoints, self.stop_sequence_flag)

            if not self.stop_sequence_flag.is_set():
                print("✅ 所有航點執行完畢，群飛任務完成！")
            
            # 5. 任務結束後可以選擇執行 RTL 或其他操作
            # formation_flyer.rtl_all()

        except Exception as e:
            print(f"❌ 群飛任務執行緒發生錯誤: {e}")
        finally:
            # ✅ 使用 finally 確保任務無論如何結束，都會解鎖
            self.sequence_flying = False
            self.formation_deployed = False # ✅ (新增3) 任務結束後，需要重新展開
            print("群飛任務執行緒已結束。")

    def on_emergency_stop(self): # on_emergency_stop
        print("⚠️ 按下緊急停止")
        self.stop_sequence_flag.set() # ✅ (修正1) 設定停止旗標，通知背景執行緒終止
        # 這裡不重設 self.current_wp_index，以便下次可以從同一個航點繼續
        mission_api.emergency_stop()

    def on_rtl(self):
        print("🟢 按下返回Home")
        mission_api.return_to_launch()

    def _on_fly_formation_mission(self):
        """
        讀取 UI 上的航點和設定，計算群飛路徑並開始任務。
        """
        if not self.drones or not self.model.markers:
            self.view.show_warning("尚未連線無人機或未在地圖上設定航點！")
            return

        # ✅ 檢查是否已有循序飛行任務在執行
        if self.sequence_flying:
            self.view.show_warning("任務已在執行中，請勿重複點擊！")
            return
        self.sequence_flying = True # ✅ 上鎖
        self.stop_sequence_flag.clear() # ✅ (修正1) 重設停止旗標

        # 1. 從 Model 獲取 UI 上的航點
        # model.markers 是 dict 列表，我們需要轉換成 LocationGlobalRelative 物件列表
        ui_waypoints = []
        for marker in self.model.markers:
            # 假設所有無人機使用第一台的預設高度
            alt = self.drones[0].alt if self.drones else formation_setting.formation_params["altitude"]
            wp = LocationGlobalRelative(marker['lat'], marker['lng'], alt)
            ui_waypoints.append(wp)
        
        print(f"🗺️ 從地圖讀取到 {len(ui_waypoints)} 個中心航點。")

        # 2. 獲取並設定隊形
        # 假設 drone_count 和 formation 已經透過 settings_dialog 設定在 model 中
        num_drones = len(self.drones) # 以實際連線數量為準
        formation_name = getattr(self.model, "formation", "Wedge") # 從 model 取隊形，預設 Wedge
        
        # 呼叫我們在 formation_setting.py 中新增的函式
        formation_setting.set_formation(formation_name, num_drones, leader_id=1)

        # 3. 呼叫 helpers 計算所有無人機的航線
        # 將 UI 航點傳入
        all_drone_missions = helpers.save_all_drone_missions(self.drones, virtual_center_waypoints_objs=ui_waypoints)

        if not all_drone_missions:
            print("❌ 計算群飛航線失敗，任務中止。")
            return
        
        print("✅ 所有無人機的獨立航線計算完成！")
        # helpers.plot_mission_waypoints(all_drone_missions) # 繪製出計算結果以供預覽 (暫時關閉)

        # 4. ✅ 將計算好的航線交給背景執行緒去執行
        print("🚀 啟動群飛任務背景執行緒...")
        mission_thread = threading.Thread(target=self._execute_formation_mission_thread, args=(all_drone_missions,), daemon=True)
        mission_thread.start()
