
import sys
import math
import random
import pygame
import time
from input_method_utils import set_input_method_to_english
from sound_player import play_audio as play_sfx
from sound_player import load_sfx
from sound_player import play_BGM
# 程序启动时先切换为英文输入法
if __name__ == "__main__":
    # 第一步：锁定输入法为英文
    switch_success = set_input_method_to_english()
    if switch_success:
        print("输入法已成功切换为英文，程序开始运行...")
    else:
        print("输入法切换失败，程序继续运行（可能存在输入异常）...")
# 初始化Pygame
pygame.init()

def draw_bullet(surface, b):
    """Draw a bullet which can be circle or ellipse with colored border and white interior.

    For ellipse, use 'major' and 'minor' fields (pixels). Collision uses 'minor' (short axis).
    """
    try:
        shape = b.get("shape", "circle")
        x = int(b.get("x", 0))
        y = int(b.get("y", 0))
        color = b.get("color", (255,255,255))
        if shape == "ellipse":
            maj = int(b.get("major", b.get("radius", 8)))
            mino = int(b.get("minor", b.get("radius", 4)))
            w = maj * 2 + 8
            h = mino * 2 + 8
            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            # interior white
            pygame.draw.ellipse(surf, (255,255,255), (4,4, w-8, h-8))
            # border: thicker stroke
            border_w = max(1, int(max(maj, mino) * 0.18))
            try:
                pygame.draw.ellipse(surf, tuple(color[:3]), (4,4, w-8, h-8), border_w)
            except Exception:
                pygame.draw.ellipse(surf, (200,200,200), (4,4, w-8, h-8), border_w)
            # 旋转：使长轴指向速度向量方向
            try:
                vx = float(b.get("vx", 0.0))
                vy = float(b.get("vy", -1.0))
                ang_rad = math.atan2(vy, vx)
                ang_deg = math.degrees(ang_rad)
                # Pygame.rotate 以逆时针为正，所以取负角度以使长轴沿速度方向
                rot = pygame.transform.rotate(surf, -ang_deg)
                r = rot.get_rect(center=(x, y))
                surface.blit(rot, r.topleft)
            except Exception:
                surface.blit(surf, (x - maj - 4, y - mino - 4))
        else:
            # circle
            r = int(b.get("radius", 4))
            try:
                pygame.draw.circle(surface, tuple(color[:3]), (x, y), r)
            except Exception:
                pygame.draw.circle(surface, (255,255,255), (x, y), r)
    except Exception:
        pass

# 从外部 YAML 加载配置（将配置从主脚本分离）
try:
    from config_loader import DESIGN, CONFIG, SIZE_MULT, TASKBAR_MARGIN, WINDOW_SCALE, FRAME_MARGIN, UI_MARGIN
except Exception as e:
    print("加载配置失败：", e)
    raise
from spellcard import SP1SpellCard, SP2SpellCard


# 屏幕与缩放（在启动时计算）
screen = None
pygame.display.set_caption("STG弹幕射击游戏 - Pygame版")
clock = pygame.time.Clock()
font = pygame.font.SysFont("SimHei", 24)  # 支持中文显示
small_font = pygame.font.SysFont("SimHei", 18)

SCALE = 1.0
GAME_AREA = None  # 新增：游戏实际渲染与逻辑区域（左侧），格式为 {"x","y","width","height"}

# 玩家/敌机/子弹数据（将在 init_window_and_scale 中初始化）
player = None
enemy = None
bullets = []
player_bullets = []
sub_enemies = []  # SP1的子敌机
# 当前屏幕上的炸弹圈实体列表（每个为 dict）
bombs = []
sp1_spell = None
sp2_spell = None
current_spell_obj = None
# SP 结束过场与清弹状态（用于实现结束后 0.5s 自上至下清弹并暂停 1s）
sp_transition = None

# 游戏状态
current_sp = 1
sp_timer = None  # 以 tick 为单位（1 tick = 1/60s）
score = 0
is_slow = False
spawn_tick = 0.0  # SP2子敌机生成计数器（tick）
game_running = False
start_screen = True
# grace 奖励系统（当子机半径 100% + n% 区域与子弹重合触发）
grace_count = 0
# 从玩家配置中读取 grace 设置（已合并至 CONFIG['player']）
player_cfg = CONFIG.get("player", {})
grace_enabled = player_cfg.get("grace_enabled", True)
grace_margin_percent = player_cfg.get("grace_margin_percent", 0.05)
grace_score = player_cfg.get("grace_score", 50)
grace_draw_enabled = player_cfg.get("grace_draw_enabled", True)
grace_display_time = player_cfg.get("grace_display_time", 0.5)
grace_color = tuple(player_cfg.get("grace_color", [200, 255, 200]))
# grace 特效列表：每项为 dict {x,y,text,ttl_ticks,color}
grace_effects = []

# HP 条平滑显示用的当前比例（0.0-1.0）
hp_bar_frac = 1.0

# 按键状态跟踪
keys = {
    "left": False,
    "right": False,
    "up": False,
    "down": False,
    "shift": False,
    "shoot": False
}

def init_sp1_sub_enemies():
    """Delegated: 初始化 SP1 子敌机（由 spellcard 管理）"""
    global sp1_spell
    if sp1_spell is not None:
        sp1_spell.init()

# 初始化pygame音频模块（关键：设置合适的参数支持多通道）
pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)



def move_player(dt_ticks):
    """玩家移动控制，限制在 game_area 内（dt_ticks: tick 单位）"""
    global GAME_AREA
    speed = player["slow_speed"] if is_slow else player["speed"]
    dx, dy = 0, 0

    # 按键控制
    if keys["left"]:
        dx -= 1
    if keys["right"]:
        dx += 1
    if keys["up"]:
        dy -= 1
    if keys["down"]:
        dy += 1

    # 归一化方向（斜向移动速度一致）
    if dx != 0 or dy != 0:
        length = math.sqrt(dx**2 + dy**2)
        dx /= length
        dy /= length

    # 更新位置（之前版本遗漏导致自机无法移动）
    player["x"] += dx * speed * dt_ticks
    player["y"] += dy * speed * dt_ticks

    # 更新位置并限制在 game_area 内
    left = GAME_AREA["x"] + player["radius"]
    right = GAME_AREA["x"] + GAME_AREA["width"] - player["radius"]
    top = GAME_AREA["y"] + player["radius"]
    bottom = GAME_AREA["y"] + GAME_AREA["height"] - player["radius"]
    player["x"] = max(left, min(right, player["x"]))
    player["y"] = max(top, min(bottom, player["y"]))

def spawn_sp1_bullets(dt_ticks):
    """Delegated: SP1 子弹生成（由 spellcard 管理）"""
    if sp1_spell is not None:
        sp1_spell.update(dt_ticks)

def spawn_sp2_bullets(dt_ticks):
    """Delegated: SP2 子弹生成（由 spellcard 管理）"""
    if sp2_spell is not None:
        sp2_spell.update(dt_ticks)

def update_bullets(dt_ticks):
    """更新子弹位置并移除 game_area 外的子弹（dt_ticks 为 tick 单位）"""
    global bullets, GAME_AREA
    new_bullets = []
    left = GAME_AREA["x"] - CONFIG["bullet"]["radius"]
    right = GAME_AREA["x"] + GAME_AREA["width"] + CONFIG["bullet"]["radius"]
    top = GAME_AREA["y"] - CONFIG["bullet"]["radius"]
    bottom = GAME_AREA["y"] + GAME_AREA["height"] + CONFIG["bullet"]["radius"]
    for bullet in bullets:
        bullet["x"] += bullet["vx"] * dt_ticks
        bullet["y"] += bullet["vy"] * dt_ticks
        # 初始化 grace 标记（若子弹来自旧数据或其他创建处没有设置）
        if "graced" not in bullet:
            bullet["graced"] = False
        # 检查是否在 game_area 内（带外扩 radius）
        if (left <= bullet["x"] <= right and top <= bullet["y"] <= bottom):
            new_bullets.append(bullet)
        # 否则直接丢弃（立即清除）
    bullets = new_bullets


def update_death_reaction(dt_ticks):
    """处理玩家被弹后的反应窗口：当反应时间到期且玩家未使用炸弹规避，则应用待处理伤害。"""
    if player is None:
        return
    if not player.get("death_hit_pending", False):
        return
    # 递减计时
    player["death_reaction_ticks"] = max(0, player.get("death_reaction_ticks", 0) - dt_ticks)
    # 若窗口到期且仍待处理，则应用伤害
    if player.get("death_reaction_ticks", 0) <= 0:
        dmg = int(player.get("pending_damage", 1))
        # 应用伤害并给予无敌
        player["hp"] = max(0, player.get("hp", 1) - dmg)
        # 重置炸弹数为配置值（现行为保留）
        player["bomb_count"] = CONFIG.get("player", {}).get("bomb_count", 3)
        inv_s = CONFIG.get("player", {}).get("invul_seconds", 3)
        inv_ticks = int(inv_s * 60)
        player["invul_ticks"] = inv_ticks
        player["invul_total"] = inv_ticks
        # 清除待处理标记
        player.pop("death_hit_pending", None)
        player.pop("death_reaction_ticks", None)
        player.pop("pending_damage", None)
        # 返回是否死亡，供调用者触发 game over
        return player.get("hp", 0) <= 0
    return False


def update_bombs(dt_ticks):
    """更新炸弹圈：
    - 移除与圈碰撞的敌方子弹（并使圈缩小）
    - 每累计3 tick，对圈内的敌机/子敌造成1点伤害（可多次触发）
    - 当圈半径缩至最小或移出屏幕时销毁
    """
    global bombs, bullets, current_spell_obj, sp1_spell, GAME_AREA
    if not bombs:
        return
    remove_bombs = []
    for b in list(bombs):
        try:
            # 移动炸弹圈
            b["x"] = b.get("x", 0) + b.get("vx", 0) * dt_ticks
            b["y"] = b.get("y", 0) + b.get("vy", 0) * dt_ticks

            b["age"] += dt_ticks
            b["damage_acc"] += dt_ticks
            # 处理与子弹碰撞：立即移除子弹并缩小圈
            removed_any = False
            for bl in list(bullets):
                dx = bl["x"] - b["x"]
                dy = bl["y"] - b["y"]
                r = bl.get("radius", 0)
                if dx*dx + dy*dy <= (b.get("radius", 0) + r) ** 2:
                    try:
                        bullets.remove(bl)
                    except Exception:
                        pass
                    # 碰撞导致缩小,缩小程度根据配置的 bomb_shrink_percent 调整，并考虑当前圈大小（越大每次碰撞缩小越多）
                    b["radius"] = max(0, b.get("radius", 0) - (b.get("shrink", 8))*(b.get('radius', 0)/(CONFIG.get("game_area", {}).get("width", 800))*CONFIG.get("player", {}).get("bomb_init_radius_ratio", 0.5)))
                    removed_any = True
            # 每3 tick 对圈内敌机造成伤害一次
            # 使用配置的伤害间隔（tick 单位）
            dmg_interval = int(CONFIG.get("player", {}).get("bomb_damage_interval_ticks", 3))
            while b.get("damage_acc", 0) >= dmg_interval:
                b["damage_acc"] -= dmg_interval
                # 若有 sub_enemies（SP1），优先对它们造成伤害
                try:
                    if current_spell_obj is not None and hasattr(current_spell_obj, 'sub_enemies') and getattr(current_spell_obj, 'sub_enemies'):
                        for sub in list(current_spell_obj.sub_enemies):
                            dx = sub["x"] - b["x"]
                            dy = sub["y"] - b["y"]
                            if dx*dx + dy*dy <= (b.get("radius", 0) + sub.get("radius", 0)) ** 2:
                                try:
                                    current_spell_obj.take_damage(1)
                                except Exception:
                                    pass
                                # 敌机被圈内伤害也会使圈缩小
                                b["radius"] = max(0, b.get("radius", 0) - b.get("shrink", 8))
                    else:
                        # 对主敌造成伤害
                        try:
                            en = None
                            if current_spell_obj is not None:
                                en = current_spell_obj.get_enemy()
                        except Exception:
                            en = None
                        if en is not None:
                            dx = en["x"] - b["x"]
                            dy = en["y"] - b["y"]
                            if dx*dx + dy*dy <= (b.get("radius", 0) + en.get("radius", 0)) ** 2:
                                try:
                                    current_spell_obj.take_damage(1)
                                except Exception:
                                    pass
                                b["radius"] = max(0, b.get("radius", 0) - b.get("shrink", 8))
                except Exception:
                    pass

            # 超出屏幕或半径缩为0则销毁
            out_of_screen = False
            try:
                if GAME_AREA is not None:
                    # 若圈中心完全离开窗口四周一定边界则视为离开
                    if b["x"] < 0 or b["x"] > CONFIG.get("window_width", 800) or b["y"] < 0 or b["y"] > CONFIG.get("window_height", 600):
                        out_of_screen = True
            except Exception:
                pass
            if b.get("radius", 0) <= 4 or out_of_screen:
                try:
                    bombs.remove(b)
                except Exception:
                    pass
        except Exception:
            try:
                bombs.remove(b)
            except Exception:
                pass


def update_player_bullets(dt_ticks):
    """更新玩家发射的子弹并处理与符卡碰撞（伤害）"""
    global player_bullets, bullets, score, current_spell_obj
    new_p = []
    left = GAME_AREA["x"] - 50
    right = GAME_AREA["x"] + GAME_AREA["width"] + 50
    top = GAME_AREA["y"] - 50
    bottom = GAME_AREA["y"] + GAME_AREA["height"] + 50
    for pb in player_bullets:
        pb["x"] += pb["vx"] * dt_ticks
        pb["y"] += pb["vy"] * dt_ticks
        # 在游戏区外移除
        if not (left <= pb["x"] <= right and top <= pb["y"] <= bottom):
            continue
        hit = False
        # 若当前符卡支持 take_damage，则检测命中（优先命中子敌集合或主敌）
        try:
            if current_spell_obj is not None:
                # SP1：检查子敌碰撞
                if hasattr(current_spell_obj, "sub_enemies") and current_spell_obj.sub_enemies:
                    for sub in current_spell_obj.sub_enemies:
                        dx = pb["x"] - sub["x"]
                        dy = pb["y"] - sub["y"]
                        if dx*dx + dy*dy <= (pb["radius"] + sub.get("radius", 0))**2:
                            damaged = False
                            try:
                                damaged = current_spell_obj.take_damage(pb.get("damage", 1))
                            except Exception:
                                pass
                            hit = True
                            break
                else:
                    # 对于没有子敌的符卡，命中主敌中心
                    en = None
                    try:
                        en = current_spell_obj.get_enemy()
                    except Exception:
                        en = None
                    if en is not None:
                        dx = pb["x"] - en["x"]
                        dy = pb["y"] - en["y"]
                        if dx*dx + dy*dy <= (pb["radius"] + en.get("radius", 0))**2:
                            try:
                                current_spell_obj.take_damage(pb.get("damage", 1))
                            except Exception:
                                pass
                            hit = True
        except Exception:
            pass

        if not hit:
            new_p.append(pb)
        else:
            # 命中时提前得分/切换由 update_sp 处理（根据 current_spell_obj.hp）
            pass

    player_bullets = new_p


def check_grace():
    """检查 SP1 的子敌与子弹是否进入 grace 区域。

    规则：若子弹未被标记为已触发 grace（bullet['graced'] == False）且
    距离某子敌 <= 子敌.radius * (1 + grace_margin_percent)，则触发一次 grace：
    - 将 bullet['graced'] 设为 True（每颗子弹只触发一次）
    - 全局 grace_count +1，score 增加 grace_score
    """
    global grace_count, score
    # 全局开关：若未启用则不检测
    if not grace_enabled:
        return
    if player is None:
        return
    # 玩家判定半径（扩展 grace_margin_percent）
    gr = player.get("radius", 0) * (1.0 + float(grace_margin_percent))
    gx = player["x"]
    gy = player["y"]
    for b in bullets:
        if b.get("graced", False):
            continue
        dx = b["x"] - gx
        dy = b["y"] - gy
        if dx * dx + dy * dy <= gr * gr:
            b["graced"] = True
            grace_count += 1
            score += int(grace_score)
            # 添加视觉特效（位置在玩家中心），ttl 以 tick 计
            ttl = int(grace_display_time * 60)
            grace_effects.append({"x": gx, "y": gy, "text": f"+{int(grace_score)}", "ttl": ttl, "color": grace_color})
            # 播放 graze 音效（若加载成功）

            play_sfx("graze", target_channels=[2,3,4,5,6],force_override=True,volume=CONFIG.get("audio", {}).get("graze_volume", 1),rate_limit_seconds=0)
            '''
            try:
                if sfx_graze is not None:
                    sfx_graze.play()
            except Exception:
                pass
            '''
def check_hit():
    """被弹判定（圆形碰撞检测）"""
    # 若玩家无敌中则不判定被弹
    if player is None:
        return False
    if player.get("invul_ticks", 0) > 0:
        return False

    # 返回 True 表示 HP 归零，应触发 game_over；否则扣 HP 并继续
    def _bullet_collision_radius(b):
        try:
            if b.get("shape") == "ellipse":
                return int(b.get("minor", b.get("radius", 0)))
        except Exception:
            pass
        return int(b.get("radius", 0))

    for b in list(bullets):
        dx = player["x"] - b["x"]
        dy = player["y"] - b["y"]
        br = _bullet_collision_radius(b)
        distance = math.sqrt(dx**2 + dy**2)
        # 内切判定：当玩家判定圆与子弹判定圆内切（子弹位于玩家判定圆内部并接触）时视为被弹
        # 即判定 distance <= player.radius - bullet.radius（当差为负时则不判定）
        # 使用绝对差以支持子弹半径可能大于玩家判定半径的情形
        threshold = abs(float(player.get("radius", 0)) - float(br))
        if distance <= threshold:
            # 播放被弹提示音（立即播放以给玩家反馈）
            try:
                play_sfx("pldead00", target_channels=[7],force_override=True,volume=CONFIG.get("audio", {}).get("pldead_volume", 0.9),rate_limit_seconds=0.1)
            except Exception:
                pass
            # 反应时间：优先使用 tick 单位配置 death_reaction_ticks（若存在），
            # 否则使用秒数配置 death_reaction_seconds 并转换为 tick（1s = 60 tick）
            p_cfg = CONFIG.get("player", {})
            if "death_reaction_ticks" in p_cfg:
                reaction_ticks = int(p_cfg.get("death_reaction_ticks", 0))
            else:
                reaction_seconds = p_cfg.get("death_reaction_seconds", 0.14)
                reaction_ticks = int(reaction_seconds * 60)
            # 若配置允许反应且玩家有炸弹，则进入待处理状态，延迟应用伤害
            if reaction_ticks > 0 and int(player.get("bomb_count", 0)) > 0:
                player["death_hit_pending"] = True
                player["death_reaction_ticks"] = reaction_ticks
                player["pending_damage"] = 1
                # 移除触发的子弹以避免重复判定
                try:
                    bullets.remove(b)
                except Exception:
                    pass
                return False
            # 否则立即应用伤害（原行为）
            # 扣除 1 点 HP
            player["hp"] = max(0, player.get("hp", 1) - 1)
            player["bomb_count"] = CONFIG.get("player", {}).get("bomb_count", 3)
            try:
                bullets.remove(b)
            except Exception:
                pass
            # 触发短暂无敌（默认 3 秒，可在 CONFIG.player.invul_seconds 覆盖）
            inv_s = CONFIG.get("player", {}).get("invul_seconds", 3)
            inv_ticks = int(inv_s * 60)
            player["invul_ticks"] = inv_ticks
            player["invul_total"] = inv_ticks
            # 若 HP 已归零，返回 True 表示游戏结束
            if player["hp"] <= 0:
                return True
            return False
    return False

def update_sp(dt_ticks):
    """更新SpellCard状态（sp_timer 以 tick 为单位）"""
    global sp_timer, current_sp, score, bullets, current_spell_obj, sp1_spell, sp2_spell
    global sp_transition
    # 如果当前处于符卡启动等待期，则不减少 sp_timer（等待结束后才开始计时）
    try:
        if current_spell_obj is not None and getattr(current_spell_obj, 'starting_ticks', 0) > 0:
            # 在这里仅提前结束启动等待（主 update 也会检查），并返回
            current_spell_obj.starting_ticks = max(0, current_spell_obj.starting_ticks - dt_ticks)
            return
    except Exception:
        pass

    # 倒计时（tick）
    sp_timer -= dt_ticks
    # 若当前符卡有 hp 属性并归零，则提前结束该符卡
    try:
        if current_spell_obj is not None and getattr(current_spell_obj, 'hp', None) is not None:
            if current_spell_obj.hp <= 0:
                sp_timer = 0
    except Exception:
        pass

    # 当计时结束且尚未处于过场（transition）时，启动清弹过场：在0.5s内自上到下清除子弹并暂停1s
    if sp_timer <= 0 and sp_transition is None:
        # 先加分
        if current_spell_obj is not None:
            score += current_spell_obj.score_reward
        # 准备过场数据
        bullets_sorted = sorted(list(bullets), key=lambda b: b.get('y', 0))
        next_sp = 2 if current_sp == 1 else 1
        next_spell = sp2_spell if current_sp == 1 else sp1_spell
        sp_transition = {
            'phase': 'clearing',
            'elapsed': 0.0,
            'duration_clear': int(0.5 * 60),
            'duration_pause': int(1.0 * 60),
            'bullets_order': bullets_sorted,
            'removed': 0,
            'bonus': current_spell_obj.score_reward if current_spell_obj is not None else 0,
            'played_bonus': False,
            'next_sp': next_sp,
            'next_spell': next_spell
        }
        return


def update_grace_effects(dt_ticks):
    """更新 grace 特效：ttl 递减，并产生向上漂移动画效果"""
    remove = []
    for eff in grace_effects:
        eff["ttl"] -= dt_ticks
        # 上浮速度（像素/tick），小幅上浮，使用 SCALE 影响
        eff["y"] -= 0.5 * dt_ticks * SCALE
        if eff["ttl"] <= 0:
            remove.append(eff)
    for r in remove:
        grace_effects.remove(r)


def process_sp_transition(dt_ticks):
    """处理符卡结束的过场：
    - phase 'clearing'：在 duration_clear 时间内按 bullets_order 自上到下逐步移除子弹
    - phase 'pause'：在 duration_pause 时间内暂停一切游戏更新
    过场结束后切换到下一符卡并初始化
    """
    global sp_transition, bullets, current_sp, current_spell_obj, sp_timer
    if sp_transition is None:
        return
    sp_transition['elapsed'] += dt_ticks
    if sp_transition['phase'] == 'clearing':
        total = len(sp_transition['bullets_order'])
        dur = max(1, sp_transition['duration_clear'])
        frac = min(1.0, float(sp_transition['elapsed']) / float(dur))
        target_removed = int(frac * total)
        to_remove = target_removed - sp_transition.get('removed', 0)
        if to_remove > 0 and total > 0:
            # 按预定顺序移除前 to_remove 个未移除的子弹
            removed = 0
            for b in list(sp_transition['bullets_order']):
                if removed >= to_remove:
                    break
                # 从全局 bullets 中移除该对象（若仍存在）
                try:
                    if b in bullets:
                        bullets.remove(b)
                        removed += 1
                except Exception:
                    pass
            sp_transition['removed'] = sp_transition.get('removed', 0) + removed
        # 若清弹时间到，进入 pause 阶段
        if sp_transition['elapsed'] >= sp_transition['duration_clear']:
            sp_transition['phase'] = 'pause'
            sp_transition['elapsed'] = 0.0
            # 进入 pause 时播放 bonus 音效并准备浮动文字（只触发一次）
            try:
                if not sp_transition.get('played_bonus', False):
                    try:
                        play_sfx('bonus', target_channels=(CONFIG.get('audio', {}).get('bonus_channel', [12,13])), force_override=True, volume=CONFIG.get('audio', {}).get('bonus_volume', 1.0), rate_limit_seconds=0)
                    except TypeError:
                        try:
                            play_sfx('bonus')
                        except Exception:
                            pass
                    sp_transition['played_bonus'] = True
            except Exception:
                pass
            try:
                # 在 pause 期间在屏幕中心显示提示文本
                cx = GAME_AREA['x'] + GAME_AREA['width'] // 2
                cy = GAME_AREA['y'] + GAME_AREA['height'] // 2
                sp_transition['center'] = (cx, cy)
            except Exception:
                sp_transition['center'] = (CONFIG.get('window_width', 800)//2, CONFIG.get('window_height', 600)//2)
        return
    elif sp_transition['phase'] == 'pause':
        # 在 pause 阶段等待，直到时间耗尽
        if sp_transition['elapsed'] >= sp_transition['duration_pause']:
            # 过场结束：切换 SP 并初始化新符卡
            try:
                current_sp = sp_transition.get('next_sp', current_sp)
                current_spell_obj = sp_transition.get('next_spell', current_spell_obj)
                if current_spell_obj is not None:
                    current_spell_obj.init()
                    sp_timer = current_spell_obj.duration_ticks
                    try:
                        # 根据切换后的 current_sp 播放对应 BGM
                        if current_sp == 1:
                            play_BGM("th07")
                        else:
                            play_BGM("th15")
                    except Exception:
                        pass
            except Exception:
                pass
            # 清除过场状态
            sp_transition = None
        return

def draw_ui():
    """绘制游戏UI，信息区在右侧 panel"""
    global GAME_AREA, UI_MARGIN
    info_x = GAME_AREA["x"] + GAME_AREA["width"] + UI_MARGIN
    # SP名称
    sp_name_text = f"SpellCard: {'波与粒的境界' if current_sp == 1 else '纯粹的子弹地狱'}"
    sp_name_surf = font.render(sp_name_text, True, (255, 255, 255))
    screen.blit(sp_name_surf, (info_x, UI_MARGIN))
    
    # 剩余时间
    time_text = f"剩余时间: {sp_timer/60:.1f}s"
    # 倒计时临近 10 秒时显示为红色
    time_color = (255, 0, 0) if sp_timer is not None and sp_timer <= 10 * 60 else (255, 255, 255)
    time_surf = font.render(time_text, True, time_color)
    screen.blit(time_surf, (info_x, UI_MARGIN + 40))
    
    # 分数
    score_text = f"分数: {score}"
    score_surf = font.render(score_text, True, (255, 255, 255))
    screen.blit(score_surf, (info_x, UI_MARGIN + 80))
    # 玩家生命值
    hp_text = f"HP: {player.get('hp', 0)}"
    hp_surf = font.render(hp_text, True, (255, 100, 100))
    screen.blit(hp_surf, (info_x, UI_MARGIN + 100))

    power_text = f"Power: {player.get('power_level', 0)}"
    power_surf = font.render(power_text, True, (255, 100, 100))
    screen.blit(power_surf, (info_x, UI_MARGIN + 120))
    # Grace 信息
    grace_text = f"Grace: {grace_count}"
    grace_surf = font.render(grace_text, True, (200, 255, 200))
    screen.blit(grace_surf, (info_x, UI_MARGIN + 140))
    # Bomb 剩余次数
    bomb_text = f"Bombs: {player.get('bomb_count', 0)}"
    bomb_surf = font.render(bomb_text, True, (200, 200, 255))
    screen.blit(bomb_surf, (info_x, UI_MARGIN + 160))

def draw_start_screen():
    """绘制开始界面：左侧显示示意画面，右侧显示文字和开始按钮"""
    global GAME_AREA, UI_MARGIN
    screen.fill((0, 0, 0))
    # 左侧为 game_area 背景
    pygame.draw.rect(screen, (10, 10, 26), (GAME_AREA["x"], GAME_AREA["y"], GAME_AREA["width"], GAME_AREA["height"]))
    # 标题（右侧信息区）
    title_font = pygame.font.SysFont("SimHei", 48)
    title_surf = title_font.render("STG弹幕射击", True, (255, 255, 0))
    info_x = GAME_AREA["x"] + GAME_AREA["width"] + UI_MARGIN
    screen.blit(title_surf, (info_x, int(40 * SCALE)))
    
    # 操作说明（右侧）
    info_font = pygame.font.SysFont("SimHei", 16)
    info1 = info_font.render("键盘：方向键移动 | Shift减速", True, (255, 255, 255))
    info2 = info_font.render("Z开火,X释放Bomb", True, (255, 255, 255))
    screen.blit(info1, (info_x, int(320 * SCALE)))
    screen.blit(info2, (info_x, int(400 * SCALE)))
    
    # 开始按钮（右侧）
    btn_w = int(200 * SCALE)
    btn_h = int(80 * SCALE)
    btn_x = info_x
    btn_y = int(220 * SCALE)
    btn_rect = pygame.Rect(btn_x, btn_y, btn_w, btn_h)
    pygame.draw.rect(screen, (255, 255, 0), btn_rect)
    btn_text = info_font.render("开始", True, (0, 0, 0))
    screen.blit(btn_text, (btn_rect.centerx - btn_text.get_width()/2, btn_rect.centery - btn_text.get_height()/2))

def get_start_button_rect():
    """返回开始按钮的矩形（右侧信息区）"""
    global GAME_AREA, UI_MARGIN
    w = int(200 * SCALE)
    h = int(80 * SCALE)
    x = GAME_AREA["x"] + GAME_AREA["width"] + UI_MARGIN
    y = int(220 * SCALE)
    return pygame.Rect(x, y, w, h)

def do_bomb():
    """立即执行炸弹效果：清除弹幕并触发短暂无敌与音效"""
    global bullets, player
    try:
        #bullets.clear()
        pass
    except Exception:
        pass
    inv_s = CONFIG.get("player", {}).get("invul_seconds", 3)
    inv_ticks = int(inv_s * 60)
    if player is not None:
        player["invul_ticks"] = inv_ticks
        player["invul_total"] = inv_ticks
    try:
        play_sfx("bomb00", target_channels=[8,9,10,11],force_override=True,volume=CONFIG.get("audio", {}).get("bomb_volume", 1),rate_limit_seconds=0)
    except Exception:
        pass
    # 生成一个炸弹圈实体（位置在当时玩家处），炸弹会对进入范围的子弹/敌机生效并随着碰撞缩小
    try:
        global bombs, GAME_AREA
        if player is None:
            return
        # 初始半径基于 game area 大小，防止过大或过小
        if GAME_AREA is not None:
            ratio = CONFIG.get("player", {}).get("bomb_init_radius_ratio", 0.35)
            init_r = int(min(GAME_AREA.get("width", 400), GAME_AREA.get("height", 300)) * float(ratio))
        else:
            init_r = 180
        init_r = max(24, init_r)
        shrink_pct = CONFIG.get("player", {}).get("bomb_shrink_percent", 0.08)
        shrink_px = max(4, int(init_r * float(shrink_pct)))
        # 速度（像素/tick），已在 init_window_and_scale 中缩放
        b_vy = -float(CONFIG.get("player", {}).get("bomb_speed", 6))
        b_vx = 0.0
        b = {
            "x": float(player.get("x", 0)),
            "y": float(player.get("y", 0)),
            "init_radius": init_r,
            "radius": init_r,
            "shrink": shrink_px,
            "vx": b_vx,
            "vy": b_vy,
            "damage_acc": 0.0,  # 计时器，用于每3帧造成1伤害
            "age": 0.0,
            "color": (200, 200, 255)
        }
        bombs.append(b)
    except Exception:
        pass

def try_use_bomb():
    """尝试使用炸弹：按次数限制并防止长按重复触发（仅在 KEYDOWN 时调用）。"""
    global player
    if player is None:
        return
    # 若处于被弹反应窗口内，使用炸弹可规避本次被弹（消耗一个炸弹并给予无敌）
    if player.get("death_hit_pending", False):
        try:
            do_bomb()
        except Exception:
            pass
        # 清除待处理被弹标记（已用炸弹规避）
        player.pop("death_hit_pending", None)
        player.pop("death_reaction_ticks", None)
        # 消耗一次炸弹次数（后续代码也会再减一次，因此这里直接返回以避免重复减）
        # NOTE: do_bomb 不会修改 bomb_count，try_use_bomb 在正常路径会减1，
        # 因为我们已经触发了 do_bomb，这里继续执行到减计数逻辑下方。
        
    # 若已按住则不重复触发（KEYDOWN 调用方需设置/检查 bomb_hold）
    if player.get("bomb_hold", False):
        return
    # 检查剩余次数
    remaining = int(player.get("bomb_count", 0))
    if remaining <= 0:
        # 可在此播放失败音效或提示
        return
    # 执行炸弹并减少次数
    do_bomb()
    player["bomb_count"] = max(0, remaining - 1)

def init_window_and_scale():
    """根据显示器与目标比例（主窗口 4:3，左侧 game_area 5:6）计算窗口、缩放和初始化实体
    窗口按理论值的 WINDOW_SCALE (75%) 缩放，并在窗口内使用 margin 预留边距，左侧为 game_area（5:6），右侧为信息区。
    """
    global screen, SCALE, player, enemy, sp_timer, GAME_AREA, UI_MARGIN
    info = pygame.display.Info()
    display_w, display_h = info.current_w, info.current_h

    # 预留任务栏高度，计算可用高度
    avail_h = max(480, display_h - TASKBAR_MARGIN)

    # 目标主窗口理论最大宽度（受 4:3 比例与显示器限制）
    max_w_by_height = int(avail_h * 4.0 / 3.0)
    max_w = min(display_w, max_w_by_height)
    base_w = max(640, min(DESIGN["width"], max_w))

    # 应用窗口缩放比例（理论值的75%）
    window_w = max(640, int(base_w * WINDOW_SCALE))
    window_h = int(window_w * 3.0 / 4.0)

    # 如果计算后高度仍超出可用高度，则以可用高度为准并修正宽度
    if window_h > avail_h:
        window_h = avail_h
        window_w = int(window_h * 4.0 / 3.0)
        window_w = min(window_w, display_w)

    CONFIG["window_width"] = window_w
    CONFIG["window_height"] = window_h
    # 窗口化（非全屏）
    screen = pygame.display.set_mode((window_w, window_h))

    # 计算外边距（基于窗口高度）并确保至少 FRAME_MARGIN 像素
    margin = max(FRAME_MARGIN, int(window_h * 0.03))
    UI_MARGIN = margin

    # game_area 高度为 window_h - 2*margin，宽度按 5:6 比例（宽:高 = 5:6）
    ga_h = max(100, window_h - 2 * margin)
    ga_w = int(ga_h * 5.0 / 6.0)
    # 将 game_area 放置在窗口左上方并留出左右/上下边距
    GAME_AREA = {"x": margin, "y": margin, "width": ga_w, "height": ga_h}

    # 计算 SCALE 基于 game_area 相对于设计分辨率的缩放（不放大）
    SCALE = min(GAME_AREA["width"] / DESIGN["width"], GAME_AREA["height"] / DESIGN["height"], 1.0)

    # 按 SCALE 缩放尺寸相关的配置（基于原 CONFIG），并应用 SIZE_MULT 放大可视半径
    CONFIG["player"]["radius"] = max(1, int(CONFIG["player"]["radius"] * SCALE * SIZE_MULT))
    CONFIG["player"]["speed"] = CONFIG["player"]["speed"] * SCALE
    CONFIG["player"]["slow_speed"] = CONFIG["player"]["slow_speed"] * SCALE
    # 缩放炸弹移动速度（按配置）
    try:
        CONFIG["player"]["bomb_speed"] = CONFIG.get("player", {}).get("bomb_speed", 6) * SCALE
    except Exception:
        CONFIG["player"]["bomb_speed"] = 6 * SCALE
    CONFIG["enemy"]["radius"] = max(1, int(CONFIG["enemy"]["radius"] * SCALE * SIZE_MULT))
    CONFIG["enemy"]["y"] = int(CONFIG["enemy"]["y"] * SCALE)
    CONFIG["sp1"]["sub_enemy_radius"] = CONFIG["sp1"]["sub_enemy_radius"] * SCALE
    CONFIG["bullet"]["radius"] = max(1, int(CONFIG["bullet"]["radius"] * SCALE * SIZE_MULT))
    CONFIG["bullet"]["speed"] = CONFIG["bullet"]["speed"] * SCALE

    # 初始化玩家与敌机（位置在 game_area 内）
    player = {
        "x": GAME_AREA["x"] + GAME_AREA["width"] / 2.0,
        "y": GAME_AREA["y"] + GAME_AREA["height"] - int(100 * SCALE),
        "radius": CONFIG["player"]["radius"],
        "speed": CONFIG["player"]["speed"],
        "slow_speed": CONFIG["player"]["slow_speed"],
        "hp": CONFIG.get("player", {}).get("hp", 3),
        # 无敌计时（tick 单位）与总时长（用于闪烁频率计算）
        "invul_ticks": 0,
        "invul_total": 0,
        "color": (0, 255, 0),
                "power_level": CONFIG.get("player", {}).get("power_level", 1),
                # 炸弹相关：剩余次数与按键持有状态（用于防止长按触发）
                "bomb_count": int(CONFIG.get("player", {}).get("bomb_count", 3)),
                "bomb_hold": False,
    }
    enemy = {
        "x": GAME_AREA["x"] + GAME_AREA["width"] / 2.0,
        "y": GAME_AREA["y"] + CONFIG["enemy"]["y"],
        "radius": CONFIG["enemy"]["radius"],
        "color": CONFIG["enemy"]["color"]
    }

    # sp_timer 保持 tick 单位（60 tick = 1 秒）
    # 使用 SpellCard 类来管理具体行为
    global sp1_spell, sp2_spell, current_spell_obj, sp_timer, last_countdown_second
    sp1_spell = SP1SpellCard(CONFIG, lambda: GAME_AREA, lambda: player, lambda: enemy, lambda: bullets, lambda: SCALE * SIZE_MULT, play_sfx=play_sfx)
    sp2_spell = SP2SpellCard(CONFIG, lambda: GAME_AREA, lambda: player, lambda: enemy, lambda: bullets, lambda: SCALE * SIZE_MULT, play_sfx=play_sfx)
    current_spell_obj = sp1_spell
    current_spell_obj.init()
    sp_timer = current_spell_obj.duration_ticks
    globals()['last_countdown_second'] = None
    try:
        # 播放对应 SP 的背景音乐
        if current_sp == 1:
            play_BGM("th07")
        else:
            play_BGM("th15")
    except Exception:
        pass


# 初始化窗口与实体
init_window_and_scale()
# 尝试加载音效
load_sfx()

def game_over():
    """游戏结束处理"""
    global game_running, start_screen, bullets, sub_enemies, spawn_tick, is_slow
    game_running = False
    # 清理弹幕与子敌，复位计数与状态，复位自机与主敌位置
    bullets = []
    sub_enemies = []
    spawn_tick = 0.0
    is_slow = False
    for k in keys:
        keys[k] = False
    # 复位自机与敌机到 game_area 中心/默认位置（若未初始化则跳过）
    if GAME_AREA is not None:
        if player is not None:
            player["x"] = GAME_AREA["x"] + GAME_AREA["width"] / 2.0
            player["y"] = GAME_AREA["y"] + GAME_AREA["height"] - int(100 * SCALE)
            player["hp"] = CONFIG.get("player", {}).get("hp", 3)
            player["power_level"] = CONFIG.get("player", {}).get("power_level", 1)
        if enemy is not None:
            enemy["x"] = GAME_AREA["x"] + GAME_AREA["width"] / 2.0
            enemy["y"] = GAME_AREA["y"] + CONFIG["enemy"]["y"]
    

    # 显示结束提示（绘制在 game_area 内部并居中）
    over_font = pygame.font.SysFont("SimHei", 25)
    over_text = over_font.render(f"游戏结束！最终分数：{score}", True, (255, 0, 0))
    if GAME_AREA is not None:
        # 在 game_area 上绘制背景以提高可读性
        pygame.draw.rect(screen, (0, 0, 0), (GAME_AREA["x"], GAME_AREA["y"], GAME_AREA["width"], GAME_AREA["height"]))
        tx = GAME_AREA["x"] + GAME_AREA["width"] / 2 - over_text.get_width() / 2
        ty = GAME_AREA["y"] + GAME_AREA["height"] / 2 - over_text.get_height() / 2
        screen.blit(over_text, (int(tx), int(ty)))
    else:
        # 退回到窗口中心（兼容性备份）
        screen.blit(over_text, (CONFIG["window_width"]/2 - over_text.get_width()/2, int(CONFIG["window_height"]/2 - over_text.get_height()/2)))
    pygame.display.flip()
    pygame.time.wait(1200)  # 等待1.2秒，短些以便快速重启
    start_screen = True  # 返回开始界面

# 主游戏循环
while True:
    dt_ms = clock.tick(60)  # 限制60帧，返回毫秒级帧间隔
    # 统一时间单位为 tick（1 tick = 1/60s）
    dt_ticks = dt_ms * 60.0 / 1000.0
    
    # 事件处理
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            pygame.quit()
            sys.exit()
        
        # 鼠标点击（处理开始按钮）
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if start_screen:
                btn_rect = get_start_button_rect()
                if btn_rect.collidepoint(event.pos):
                    start_screen = False
                    game_running = True
                    # 重置游戏状态（sp_timer 使用 tick 单位）
                    current_sp = 1
                    score = 0
                    spawn_tick = 0.0
                    bullets.clear()        # 新增：清除残留子弹
                    sub_enemies.clear()    # 新增：清除残留子敌
                    # 复位按键与减速状态
                    for k in keys:
                        keys[k] = False
                    is_slow = False
                    # 切换到 SP1 并初始化对应 SpellCard
                    current_spell_obj = sp1_spell
                    if current_spell_obj is not None:
                        current_spell_obj.init()
                        sp_timer = current_spell_obj.duration_ticks
                        # 重置倒计时音效状态
                        globals()['last_countdown_second'] = None
                        try:
                            play_BGM("th07")
                        except Exception:
                            pass

        # 按键按下
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_LEFT:
                keys["left"] = True
            elif event.key == pygame.K_RIGHT:
                keys["right"] = True
            elif event.key == pygame.K_UP:
                keys["up"] = True
            elif event.key == pygame.K_DOWN:
                keys["down"] = True
            elif event.key == pygame.K_LSHIFT or event.key == pygame.K_RSHIFT:
                keys["shift"] = True
                is_slow = True
            elif event.key == pygame.K_g:
                # 切换 grace 判定圈绘制（运行时可切换）
                grace_draw_enabled = not grace_draw_enabled
            elif event.key == pygame.K_z:
                keys["shoot"] = True
            elif event.key == pygame.K_x:
                # 仅在按下瞬间尝试使用炸弹（防止长按连续触发）
                if player is not None:
                    try_use_bomb()
                    player["bomb_hold"] = True
                keys["bomb"] = True
        
        # 按键松开
        if event.type == pygame.KEYUP:
            if event.key == pygame.K_LEFT:
                keys["left"] = False
            elif event.key == pygame.K_RIGHT:
                keys["right"] = False
            elif event.key == pygame.K_UP:
                keys["up"] = False
            elif event.key == pygame.K_DOWN:
                keys["down"] = False
            elif event.key == pygame.K_LSHIFT or event.key == pygame.K_RSHIFT:
                keys["shift"] = False
                is_slow = False
            elif event.key == pygame.K_z:
                keys["shoot"] = False
            elif event.key == pygame.K_x:
                # 释放按键，允许下一次按下触发炸弹
                if player is not None:
                    player["bomb_hold"] = False
                keys["bomb"] = False

    # 开始界面
    if start_screen:
        draw_start_screen()
    else:
        # 游戏运行中
        if game_running:
            # 清屏
            screen.fill((10, 10, 26))  # 深色背景

            # 游戏逻辑更新
            # 先更新符卡计时与可能的过场触发
            update_sp(dt_ticks)
            # 始终允许玩家移动（即使处于过场）
            try:
                move_player(dt_ticks)
            except Exception:
                pass
            # 若处于符卡过场（清弹+暂停），则处理过场逻辑并跳过符卡/子弹的常规更新
            if sp_transition is not None:
                process_sp_transition(dt_ticks)
            else:
                # 正常游戏更新：由当前 SpellCard 实例处理子弹/子敌产生
                if current_spell_obj is not None:
                    current_spell_obj.update(dt_ticks)
                # 更新子弹位置后检查 grace
                check_grace()
                update_bullets(dt_ticks)

            # 更新无敌计时（若存在）
            try:
                if player is not None and player.get("invul_ticks", 0) > 0:
                    player["invul_ticks"] = max(0, player.get("invul_ticks", 0) - dt_ticks)
            except Exception:
                pass
            # Bomb 触发已在按键处理（KEYDOWN）中处理，避免长按连续触发和计数问题
            # 更新炸弹圈实体（处理与子弹/敌机的碰撞、伤害与缩小）
            try:
                update_bombs(dt_ticks)
            except Exception:
                pass
            # 玩家持续射击处理（Z）
            try:
                shoot_cfg = CONFIG.get("player", {}).get("shoot", {})
                if keys.get("shoot", False) and shoot_cfg.get("enabled", False):
                    # 使用简单计数器放在 player dict
                    if "shot_acc" not in player:
                        player["shot_acc"] = 0
                    player["shot_acc"] += dt_ticks
                    rate = int(shoot_cfg.get("fire_rate_ticks", 3))
                    # 每 rate tick 发一颗
                    while player["shot_acc"] >= rate:
                        player["shot_acc"] -= rate
                        # 生成子弹
                        ang = -math.pi/2  # 向上
                        spd = float(shoot_cfg.get("bullet_speed", 12))
                        vx = math.cos(ang) * spd
                        vy = math.sin(ang) * spd
                        br = int(shoot_cfg.get("bullet_radius", 4))
                        color = shoot_cfg.get("bullet_color", [180,180,255,180])
                        for i in range(int(player["power_level"])):
                            if player["power_level"] > 1:
                                if keys.get("shift", False):
                                    # 减速时多发子弹角度更集中
                                    spread = 0.03  # 角度分散（弧度）   
                                # 多发时稍微分散角度
                                else:
                                    spread = 0.1  # 角度分散（弧度）
                                ang_i = ang + (i - (player["power_level"] - 1) / 2) * spread
                                vx_i = math.cos(ang_i) * spd
                                vy_i = math.sin(ang_i) * spd
                            player_bullets.append({
                                "x": player["x"] + (i - (player["power_level"] - 1) / 2) * 10,
                                "y": player["y"] - player["radius"] - 2,
                                "vx": vx_i if player["power_level"] > 1 else vx,
                                "vy": vy_i if player["power_level"] > 1 else vy,
                            "radius": br,
                            "color": tuple(color[:3]),
                            "alpha": color[3] if len(color) > 3 else 255,
                            "damage": int(shoot_cfg.get("damage", 1))
                        })
                        # 发射音（低概率或独立通道在 play_sfx 中处理）
                        from sound_player import play_plst00
                        try:
                            play_plst00()
                        except Exception:
                            pass
                else:
                    if player is not None and "shot_acc" in player:
                        player.pop("shot_acc", None)
            except Exception as e:
                print("DEBUG:Error in shooting logic:", e)
                pass

            # 倒计时小于等于10秒时每整秒播放倒计时音效并让时间显示为红色
            try:
                if sp_timer is not None:
                    remaining_sec = int(sp_timer / 60)
                    last = globals().get('last_countdown_second')
                    if remaining_sec < 10 and remaining_sec >= 0 and remaining_sec != last:
                        # 播放倒计时音效
                        play_sfx("timeout2",target_channels=[30,31,32],force_override=True,volume=CONFIG.get("audio", {}).get("countdown_volume", 1.3))
                        globals()['last_countdown_second'] = remaining_sec
            except Exception:
                pass

            # 更新并渲染 grace 特效（ttl 管理）
            update_grace_effects(dt_ticks)
            # 更新玩家子弹
            update_player_bullets(dt_ticks)

            # 处理被弹后的反应窗口（若到期并导致死亡则结束游戏）
            try:
                if update_death_reaction(dt_ticks):
                    game_over()
                    # 跳过后续检测
                    continue
            except Exception:
                pass

            # 被弹检测
            if check_hit():
                game_over()

            # 绘制元素
            # 主敌机

            # 主敌机
            pygame.draw.circle(screen, enemy["color"], (int(enemy["x"]), int(enemy["y"])), int(enemy["radius"]))
            # SP1子敌机
            if current_sp == 1:
                if sp1_spell is not None:
                            for sub in sp1_spell.sub_enemies:
                                pygame.draw.circle(screen, sub["color"], (int(sub["x"]), int(sub["y"])), int(sub["radius"]))
                            # 绘制 grace 判定圈（围绕玩家，可开关）
                            if grace_draw_enabled and player is not None:
                                gr = int(player.get("radius", 0) * (1.0 + float(grace_margin_percent)))
                                pygame.draw.circle(screen, grace_color, (int(player["x"]), int(player["y"])), gr, 1)
            # 玩家（考虑无敌时的虚化与闪烁）
            try:
                inv = player.get("invul_ticks", 0)
                if inv and player.get("invul_total", 0) > 0:
                    total = max(1, player.get("invul_total", 1))
                    frac = inv / total
                    # 闪烁周期：随剩余时间减小而减小（频率增大）
                    period_max = 24  # 初始慢闪烁
                    period_min = 4   # 结束时快速闪烁
                    period = max(1, int(period_max * frac + period_min * (1.0 - frac)))
                    visible = ((int(inv) // period) % 2) == 0
                    if visible:
                        # 画出虚化层（多层半透明同心圆）
                        rad = int(player["radius"])
                        surf_size = max(32, rad * 6)
                        tmp = pygame.Surface((surf_size, surf_size), pygame.SRCALPHA)
                        cx = surf_size // 2
                        cy = surf_size // 2
                        # 三层虚化
                        try:
                            pygame.draw.circle(tmp, (*player["color"], 60), (cx, cy), int(rad * 2.2))
                            pygame.draw.circle(tmp, (*player["color"], 40), (cx, cy), int(rad * 1.6))
                            pygame.draw.circle(tmp, (*player["color"], 24), (cx, cy), int(rad * 1.2))
                        except Exception:
                            pass
                        screen.blit(tmp, (int(player["x"] - cx), int(player["y"] - cy)))
                        # 绘制主体
                        pygame.draw.circle(screen, player["color"], (int(player["x"]), int(player["y"])), rad)
                    else:
                        # 隐藏主体以实现闪烁效果（不绘制）
                        pass
                else:
                    pygame.draw.circle(screen, player["color"], (int(player["x"]), int(player["y"])), int(player["radius"]))
            except Exception:
                pygame.draw.circle(screen, player["color"], (int(player["x"]), int(player["y"])), int(player["radius"]))
            # 减速时显示判定圆
            if is_slow:
                pygame.draw.circle(screen, (255, 255, 255), (int(player["x"]), int(player["y"])), int(player["radius"]), 2)
            # 子弹
            # 绘制炸弹圈（在子弹之前，以便在视觉上覆盖子弹）
            for b in bombs:
                try:
                    r = int(max(1, b.get("radius", 0)))
                    surf = pygame.Surface((r*2+8, r*2+8), pygame.SRCALPHA)
                    cx = surf.get_width()//2
                    cy = surf.get_height()//2
                    # 半透明填充为更明显的效果
                    try:
                        pygame.draw.circle(surf, (*b.get("color", (200,200,255)), 40), (cx, cy), r)
                        pygame.draw.circle(surf, (*b.get("color", (200,200,255)), 200), (cx, cy), r, max(2, int(r*0.08)))
                    except Exception:
                        pass
                    screen.blit(surf, (int(b.get("x",0) - cx), int(b.get("y",0) - cy)))
                except Exception:
                    pass
            for bullet in bullets:
                try:
                    draw_bullet(screen, bullet)
                except Exception:
                    try:
                        pygame.draw.circle(screen, bullet["color"], (int(bullet["x"]), int(bullet["y"])), int(bullet.get("radius", 1)))
                    except Exception:
                        pass
            # 玩家子弹
            for pb in player_bullets:
                try:
                    pygame.draw.circle(screen, pb.get("color", (180,180,255)), (int(pb["x"]), int(pb["y"])), int(pb["radius"]))
                except Exception:
                    pass
            # 绘制 grace 特效（漂浮文字）
            for eff in grace_effects:
                txt_surf = small_font.render(eff["text"], True, eff.get("color", grace_color))
                screen.blit(txt_surf, (int(eff["x"] - txt_surf.get_width() / 2), int(eff["y"] - txt_surf.get_height() / 2)))
            # UI
            draw_ui()
            # 过场文字提示（在 pause 阶段显示 Spellcard Clear / Bonus +n）
            try:
                if sp_transition is not None and sp_transition.get('phase') == 'pause':
                    cx, cy = sp_transition.get('center', (GAME_AREA['x'] + GAME_AREA['width']//2, GAME_AREA['y'] + GAME_AREA['height']//2))
                    # 大号字体
                    try:
                        title_font = pygame.font.SysFont('SimHei', int(90 * SCALE))
                        bonus_font = pygame.font.SysFont('SimHei', int(90 * SCALE))
                    except Exception:
                        title_font = pygame.font.SysFont('SimHei', 90)
                        bonus_font = pygame.font.SysFont('SimHei', 90)
                    t1 = title_font.render('Spellcard Clear', True, (255, 230, 120))
                    t2 = bonus_font.render(f"Bonus +{int(sp_transition.get('bonus', 0))}", True, (255, 255, 255))
                    screen.blit(t1, (int(cx - t1.get_width() / 2), int(cy - t1.get_height())))
                    screen.blit(t2, (int(cx - t2.get_width() / 2), int(cy + 4)))
            except Exception:
                pass
        
        else:
            game_over()
    
    # 最上层：绘制平滑 HP 条（位于 display 最顶部）
    try:
        if GAME_AREA is not None and current_spell_obj is not None:
            cfg_key = 'sp1' if current_sp == 1 else 'sp2'
            max_hp_cfg = CONFIG.get(cfg_key, {}).get('hp')
            cur_hp = getattr(current_spell_obj, 'hp', None)
            if cur_hp is not None and max_hp_cfg is not None and max_hp_cfg > 0:
                # 目标比例
                target_frac = max(0.0, min(1.0, float(cur_hp) / float(max_hp_cfg)))
                # 平滑插值（指数衰减），参数：每秒响应速度
                try:
                    import math as _math
                    lerp_speed = 8.0
                    dt_sec = dt_ticks / 60.0 if 'dt_ticks' in globals() else (1.0/60.0)
                    alpha = 1.0 - _math.exp(-lerp_speed * dt_sec)
                except Exception:
                    alpha = 0.15
                # 更新全局平滑变量
                try:
                    globals()['hp_bar_frac'] = globals().get('hp_bar_frac', 1.0) + (target_frac - globals().get('hp_bar_frac', 1.0)) * alpha
                except Exception:
                    globals()['hp_bar_frac'] = target_frac

                full_w = int(GAME_AREA['width'] * 0.92)
                bar_h = max(6, int(8 * SCALE))
                bx = GAME_AREA['x'] + (GAME_AREA['width'] - full_w) // 2
                by = GAME_AREA['y'] + 4
                # 背景白条（边框样式）
                pygame.draw.rect(screen, (50,50,50), (bx-2, by-2, full_w+4, bar_h+4))
                pygame.draw.rect(screen, (255,255,255), (bx, by, full_w, bar_h))
                inner_w = int(full_w * globals().get('hp_bar_frac', 1.0))
                if inner_w > 0:
                    # 颜色由绿->黄->红（高血量为绿）
                    if globals().get('hp_bar_frac', 1.0) > 0.66:
                        col = (50, 220, 50)
                    elif globals().get('hp_bar_frac', 1.0) > 0.33:
                        col = (240, 200, 40)
                    else:
                        col = (240, 80, 80)
                    pygame.draw.rect(screen, col, (bx, by, inner_w, bar_h))
    except Exception:
        pass

    # 更新显示
    pygame.display.flip()

