import subprocess
import os
import sys

def launch_sitl(drone_count: int):
    """
    執行位於 configs 資料夾中的 start_drone_sitl.py 腳本來啟動模擬器。

    Args:
        drone_count (int): 要啟動的無人機數量。

    Returns:
        subprocess.Popen: 執行的子程序物件，如果失敗則返回 None。
    """
    # 假設此檔案在 controller/，要找到 configs/start_drone_sitl.py
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sitl_script_path = os.path.join(project_root, "configs", "start_drone_sitl.py")

    print(f"正在呼叫 SITL 啟動腳本: {sitl_script_path}，數量: {drone_count}")
    # 使用 sys.executable 確保用同一個 Python 解譯器執行
    return subprocess.Popen([sys.executable, sitl_script_path, str(drone_count)])