import sys
import subprocess
import os

def main():
    """
    根據傳入的無人機數量，執行對應的模擬器啟動腳本。
    用法: python start_drone_sitl.py <drone_count>
    """
    if len(sys.argv) < 2:
        print("❌ 錯誤: 請提供無人機數量 (例如: python start_drone_sitl.py 3)")
        sys.exit(1)

    try:
        drone_count = int(sys.argv[1])
    except ValueError:
        print(f"❌ 錯誤: 無效的數量 '{sys.argv[1]}'")
        sys.exit(1)

    # 獲取當前腳本所在的目錄
    configs_dir = os.path.dirname(os.path.abspath(__file__))
    # 批次檔的執行目錄
    ardu_sim_dir = os.path.join(configs_dir, "ardu_sim")
    # 批次檔的完整路徑
    script_path = os.path.join(ardu_sim_dir, f"start_simulator_{drone_count}.bat")

    if not os.path.exists(script_path):
        print(f"❌ 錯誤: 找不到啟動腳本 '{script_path}'")
        sys.exit(1)

    print(f"🚀 正在啟動 {drone_count} 台無人機模擬器...")
    # 使用 Popen 在新的命令視窗中執行 .bat 檔案，並指定工作目錄 (cwd)
    process = subprocess.Popen(script_path, creationflags=subprocess.CREATE_NEW_CONSOLE, cwd=ardu_sim_dir)
    print(f"✅ 已執行 '{os.path.basename(script_path)}' (PID: {process.pid})")

if __name__ == "__main__":
    main()
