# input_method_utils.py
import platform
import ctypes
import subprocess
import time

def set_input_method_to_english():
    """
    将系统输入法切换为英文状态
    适配Windows/macOS/Linux（优先保证Windows可用性）
    返回值：bool - 切换成功返回True，失败返回False
    """
    os_type = platform.system()
    try:
        if os_type == "Windows":
            # Windows系统：调用user32.dll切换输入法为英文
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            ENGLISH_LCID = 0x0409  # 美式英语LCID
            current_layout = user32.GetKeyboardLayout(0)
            current_lcid = current_layout & 0xFFFF
            
            if current_lcid != ENGLISH_LCID:
                user32.ActivateKeyboardLayout(ENGLISH_LCID, 0)
                time.sleep(0.2)  # 确保切换生效
            return True

        elif os_type == "Darwin":  # macOS
            english_input_method = "U.S."  # 替换为你的英文输入法名称
            cmd = f'''
            osascript -e '
            tell application "System Events"
                tell process "TextInputMenuAgent"
                    click menu bar item 1 of menu bar 1
                    click menu item "{english_input_method}" of menu 1 of menu bar item 1 of menu bar 1
                end tell
            end tell
            '''
            subprocess.run(cmd, shell=True, check=True, capture_output=True)
            time.sleep(0.2)
            return True

        elif os_type == "Linux":
            # 适配ibus框架，fcitx需替换为fcitx-remote命令
            subprocess.run(["ibus", "engine", "xkb:us::eng"], check=True)
            time.sleep(0.2)
            return True

        else:
            print(f"暂不支持{os_type}系统的输入法自动切换")
            return False
            
    except Exception as e:
        print(f"输入法切换失败: {e}")
        return False