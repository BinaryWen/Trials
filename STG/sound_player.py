import pygame
import time
try:
    from config_loader import CONFIG
except Exception as e:
    print("加载配置失败：", e)
    raise

# 音效占位（若有 assets/sfx 下的文件会尝试加载）
sfx_pldead = None
sfx_graze = None
sfx_tan = None
sfx_timeout = None
last_countdown_second = None
sfx_tan_channel = None
vol = CONFIG.get("audio", {}).get("sfx_volume", 0.8)
BGM_vol = CONFIG.get("audio", {}).get("bgm_volume", 0.8)

def load_sfx():
    global sfx_pldead, sfx_graze, sfx_tan, sfx_timeout, sfx_tan_channel
    # 从配置读取全局 SFX 音量（fallback 0.8）
    
    try:
        pygame.mixer.init()
        try:
            # 尝试增加可用通道以便为发射音分配独立通道
            try:
                pygame.mixer.set_num_channels(32)
            except Exception:
                pass
            sfx_pldead = pygame.mixer.Sound("assets/sfx/pldead00.wav")
            sfx_graze = pygame.mixer.Sound("assets/sfx/graze.wav")
            sfx_tan = pygame.mixer.Sound("assets/sfx/tan00.wav")
            sfx_timeout = pygame.mixer.Sound("assets/sfx/timeout2.wav")
            # 主 SFX 音量
            sfx_pldead.set_volume(vol)
            sfx_graze.set_volume(vol)
            sfx_timeout.set_volume(vol)
            # tan 专用音量（允许在配置中单独调整）
            tan_vol = CONFIG.get("audio", {}).get("tan_volume", 0.5)
            sfx_tan.set_volume(tan_vol)
            # 分配独立通道（若配置了特定索引则使用）
            try:
                chan_idx = int(CONFIG.get("audio", {}).get("tan_channel", 10))
                sfx_tan_channel = pygame.mixer.Channel(chan_idx)
            except Exception:
                sfx_tan_channel = None
        except Exception as e:
            print("部分音效加载失败：", e)
            sfx_pldead = None
            sfx_graze = None
            sfx_tan = None
            sfx_timeout = None
            sfx_tan_channel = None
    except Exception as e:
        print("音频子系统初始化失败：", e)
        sfx_pldead = None
        sfx_graze = None
        sfx_tan = None
        sfx_timeout = None
        sfx_tan_channel = None

from datetime import datetime
AUDIO_PLAY_RECORD = {}
def play_audio(
    audio_path,
    target_channels,
    rate_limit_seconds=0.5,  # 播放频率限制：最短间隔（秒）
    volume=1.0,
    force_override=False
):
    """
    播放音频，同时实现：
    1. 仅使用指定通道播放
    2. 全局频率限制（同一音频最短播放间隔）
    :param audio_path: 音频文件路径
    :param target_channels: 限定的通道列表（如[0,1,2]）
    :param rate_limit_seconds: 最短播放间隔（秒），0=无限制
    :param volume: 音量（0.0-1.0）
    :param force_override: 通道全占时是否强制覆盖
    :return: 播放的通道对象 / None（失败）
    """
    global AUDIO_PLAY_RECORD
    audio_path = "assets/sfx/" + audio_path + ".wav" 

    # ========== 第一步：频率限制检查 ==========
    current_time = time.time()
    # 获取该音频最后一次播放的时间（默认0）
    last_play_time = AUDIO_PLAY_RECORD.get(audio_path, 0)
    # 计算时间间隔
    time_diff = current_time - last_play_time

    # 如果间隔小于限制阈值，直接返回（不播放）
    if rate_limit_seconds > 0 and time_diff < rate_limit_seconds:
        #print(f"音频 {audio_path} 播放频率超限（间隔{time_diff:.2f}秒 < 限制{rate_limit_seconds}秒），跳过播放")
        return None

    # ========== 第二步：指定通道找空闲 ==========
    try:
        sound = pygame.mixer.Sound(audio_path)
        sound.set_volume(volume)

        # 遍历目标通道找空闲
        idle_channel = None
        for ch_id in target_channels:
            #print(f"检查通道 {ch_id} 是否空闲...")
            if not (0 <= ch_id < pygame.mixer.get_num_channels()):
                #print(f"通道ID {ch_id} 不合法，跳过")
                continue
            channel = pygame.mixer.Channel(ch_id)
            if not channel.get_busy():
                idle_channel = channel
                break

        # 处理通道占用情况
        if idle_channel:
            # 播放音频并更新最后播放时间
            idle_channel.play(sound)
            AUDIO_PLAY_RECORD[audio_path] = current_time
            #print(f"音频 {audio_path} 已在通道 {idle_channel.get_id()} 播放（间隔{time_diff:.2f}秒，符合频率限制）")
            return idle_channel
        else:
            if force_override:
                # 强制覆盖目标列表第一个通道
                override_channel = pygame.mixer.Channel(target_channels[0])
                override_channel.play(sound)
                AUDIO_PLAY_RECORD[audio_path] = current_time
                #print(f"目标通道全占，强制覆盖通道 {override_channel.get_id()} 播放 {audio_path}")
                return override_channel
            else:
                #print(f"指定通道 {target_channels} 全占，{audio_path} 播放失败")
                return None

    except Exception as e:
        print(f"音频播放异常：{e}")
        return None

def play_BGM(
    audio_path,
    volume=BGM_vol,
    force_override=True
):
    """
    播放音频，同时实现：
    1. 仅使用指定通道1
    :param audio_path: 音频文件路径
    :param volume: 音量（0.0-1.0）
    :param force_override: 通道全占时是否强制覆盖
    """
  
    audio_path = "assets/music/" + audio_path + ".mp3" 
    try:
        sound = pygame.mixer.Sound(audio_path)
        sound.set_volume(volume)

        # 只使用第一个目标通道
        ch_id = 0
        channel = pygame.mixer.Channel(ch_id)

        if not channel.get_busy() or force_override:
            channel.play(sound, loops=-1)  # 循环播放
            #print(f"音频 {audio_path} 已在通道 {channel.get_id()} 播放")
            return channel
        else:
            #print(f"通道 {ch_id} 正在播放其他音频，{audio_path} 播放失败")
            return None

    except Exception as e:
        print(f"音频播放异常：{e}")
        return None

   



def play_plst00():
    play_audio("plst00", target_channels=[8,9], force_override=True,rate_limit_seconds=0.2, volume=CONFIG.get("audio", {}).get("shoot_volume", 1.0))
def play_tan00():
    play_audio("tan00", target_channels=(CONFIG.get("audio", {}).get("tan_channel", [])), volume=CONFIG.get("audio", {}).get("tan_volume", 0.5), force_override=True)