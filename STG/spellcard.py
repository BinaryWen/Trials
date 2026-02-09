import math
import random


"""
spellcard.py
封装符卡（SpellCard）相关逻辑：
- `SpellCardBase`：符卡基类，提供公共接口与状态（持续时间、得分等）。
- `SP1SpellCard`：实现 SP1 的子敌（围绕主敌机旋转）与子弹产生逻辑。
- `SP2SpellCard`：实现 SP2 的子敌生成与扇形发射逻辑。

设计原则：
- 不直接操作全局游戏状态，而是通过传入的“getter”函数访问游戏所需数据（例如 game_area、player、enemy、bullets 列表等），便于解耦与单元测试。
- 每个符卡对象负责自身初始化（`init`）与每帧更新（`update`），包括子敌行为与子弹生成。
"""


class SpellCardBase:
    """符卡基类

    参数说明（构造器）:
    - config: 全局配置字典（通常来自 `config_loader.CONFIG`），包含各符卡与子弹参数
    - get_game_area: 无参函数，返回当前 `GAME_AREA`（dict）
    - get_player: 无参函数，返回当前玩家状态（dict）
    - get_enemy: 无参函数，返回当前主敌状态（dict）
    - bullets_list_getter: 无参函数，返回全局 `bullets` 列表对象，符卡通过 append 新建子弹
    - scale_getter:（可选）无参函数，返回缩放比例，用于计算视觉尺寸

    公有属性:
    - duration_ticks: 符卡持续时长（以 tick 为单位，1 tick = 1/60s）
    - score_reward: 符卡结束时的得分奖励（子类设置）
    """

    def __init__(self, config, get_game_area, get_player, get_enemy, bullets_list_getter, scale_getter=lambda: 1.0, play_sfx=None):
        self.config = config
        self.get_game_area = get_game_area
        self.get_player = get_player
        self.get_enemy = get_enemy
        self.get_bullets = bullets_list_getter
        self.get_scale = scale_getter
        # 可选的音效播放回调：play_sfx(name: str)
        self.play_sfx = play_sfx
        # 默认从 config 中读取 sp_time（秒），转换为 tick 单位。
        # 注意：各符卡可在自己的配置（如 config['sp1']['duration']）中覆盖此值，子类通常会在构造中读取并设置
        self.duration_ticks = int(self.config.get("sp_time", 20) * 60)
        self.score_reward = 0
        # 符卡当前血量（子类在构造中覆盖）
        self.hp = None
        # 启动延迟（秒->tick），在符卡真正开始前等待该时长（默认 2s）
        try:
            self.start_delay_ticks = int(float(self.config.get("sp_start_delay", 2)) * 60)
        except Exception:
            self.start_delay_ticks = int(2 * 60)
        # 当前剩余启动等待 ticks（init 时设置）
        self.starting_ticks = 0

    def init(self):
        """符卡初始化钩子。子类可覆盖以创建子敌、重置计时器等。"""
        # 基类 init 仅设置启动等待（子类应在最后调用或继承该行为）
        self.starting_ticks = self.start_delay_ticks

    def update(self, dt_ticks):
        """每帧更新：子类实现具体行为并可能向 bullets 列表添加子弹。

        参数 dt_ticks: 本帧时间长度（tick 单位）
        """
        # 基类行为：在启动等待期间不产生子弹/行为，但播放 charge 音效提示
        if getattr(self, 'starting_ticks', 0) > 0:
            # 播放 charge 音效（限频），若有外部 play_sfx 回调则使用
            try:
                if hasattr(self, 'play_sfx') and self.play_sfx is not None:
                    chs = self.config.get('audio', {}).get('charge_channel', [20,21])
                    vol = self.config.get('audio', {}).get('charge_volume', 1.0)
                    # 限频为 0.5s，避免过于频繁
                    try:
                        self.play_sfx('charge', target_channels=chs, force_override=True, volume=1.5, rate_limit_seconds=0.5)
                    except TypeError:
                        # 某些回调签名可能不接受 keyword args
                        try:
                            self.play_sfx('charge')
                        except Exception:
                            pass
            except Exception:
                pass
            self.starting_ticks = max(0, self.starting_ticks - dt_ticks)
            return
        # 子类实现具体行为
        return


class SP1SpellCard(SpellCardBase):
    """SP1 实现：
    - 在主敌机周围创建若干“子敌机”（sub enemies），按固定半径围绕主敌旋转。
    - 子敌按配置的频率发射子弹，子弹方向与子敌当前位置的朝向一致。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # SP1 结束得分
        self.score_reward = 1000
        # 子敌列表（每个元素是 dict，包含 x,y,angle,fire_tick,radius,color）
        self.sub_enemies = []
        # 角速度相关：使用状态机控制角速度沿时间变化（加速、保持、反向等）
        cfg = self.config
        # 最大角速度（rad/tick），优先读取新的配置项，否则退化到原有 rotate_speed
        self.max_angular_speed = cfg.get("sp1", {}).get("max_rotate_speed", cfg.get("sp1", {}).get("rotate_speed", 0.02))
        # 角加速度（rad/tick^2），可在 config 中设置 rotate_accel（默认：在1秒内达到最大速度）
        default_accel = self.max_angular_speed / 60.0 if self.max_angular_speed != 0 else 0.0005
        self.angular_accel = cfg.get("sp1", {}).get("rotate_accel", default_accel)
        # 保持时间（秒） -> tick
        self.hold_ticks = int(cfg.get("sp1", {}).get("hold_time", 1.0) * 60)
        # 当前角速度（rad/tick）初始化为 0
        self.angular_velocity = 0.0
        # 状态机：'accel_pos' -> 'hold_pos' -> 'accel_neg' -> 'hold_neg' -> ...
        self._state = "accel_pos"
        self._state_timer = 0
        # 子敌环绕半径缩减系数（用于“削减子机旋转半径”），可通过 config sp1.radius_mult 调整
        self.radius_mult = cfg.get("sp1", {}).get("radius_mult", 0.6)
        # 每个符卡可单独设置持续时间（秒）: config['sp1']['duration']（若存在则覆盖全局 sp_time）
        sp1_duration = cfg.get("sp1", {}).get("duration")
        if sp1_duration is not None:
            self.duration_ticks = int(sp1_duration * 60)
        # 符卡血量
        self.hp = int(cfg.get("sp1", {}).get("hp", 20))

    def init(self):
        """初始化子敌：根据配置创建环绕主敌的子敌数组，并限制在 GAME_AREA 内。"""
        # 重置符卡血量（init 时恢复到配置值）
        self.hp = int(self.config.get("sp1", {}).get("hp", 20))
        self.sub_enemies = []
        GAME_AREA = self.get_game_area()
        enemy = self.get_enemy()
        cfg = self.config

        # 子敌均匀分布的角度步长
        angle_step = (math.pi * 2) / cfg["sp1"]["sub_enemy_count"]
        for i in range(cfg["sp1"]["sub_enemy_count"]):
            angle = i * angle_step
            # 以主敌位置为中心，沿角度放置子敌
            effective_radius = cfg["sp1"]["sub_enemy_radius"] * self.radius_mult
            x = enemy["x"] + effective_radius * math.cos(angle)
            y = enemy["y"] + effective_radius * math.sin(angle)

            # 子敌的可视半径根据缩放计算，确保至少为 1
            radius = max(1, int(5 * self.get_scale()))

            # 边界夹取，保证子敌在 GAME_AREA 内
            x = max(GAME_AREA["x"] + radius, min(GAME_AREA["x"] + GAME_AREA["width"] - radius, x))
            y = max(GAME_AREA["y"] + radius, min(GAME_AREA["y"] + GAME_AREA["height"] - radius, y))

            self.sub_enemies.append({
                "x": x,
                "y": y,
                "angle": angle,
                "fire_tick": 0.0,
                "radius": radius,
                "color": (0, 255, 255)
            })
        # 初始化角速度与状态
        self.angular_velocity = 0.0
        self._state = "accel_pos"
        self._state_timer = 0
        # 启动等待（在符卡开始前有短暂无行为期）
        self.starting_ticks = getattr(self, 'start_delay_ticks', int(2 * 60))
    def update(self, dt_ticks):
        """更新每个子敌的位置（围绕主敌旋转）并在到达发射周期时生成子弹。

        子弹信息以 dict 形式 append 到全局 bullets 列表中：
        {"x","y","vx","vy","radius","color"}
        """
        # 启动等待期间不做任何行为
        if getattr(self, 'starting_ticks', 0) > 0:
            self.starting_ticks = max(0, self.starting_ticks - dt_ticks)
            return
        cfg = self.config
        GAME_AREA = self.get_game_area()
        enemy = self.get_enemy()
        bullets = self.get_bullets()
        fire_rate = cfg["sp1"]["fire_rate"]

        # 先更新角速度状态机（global for all sub_enemies）
        # 状态机流程：accel_pos -> hold_pos -> accel_neg -> hold_neg -> repeat
        if self._state == "accel_pos":
            self.angular_velocity += self.angular_accel * dt_ticks
            if self.angular_velocity >= self.max_angular_speed:
                self.angular_velocity = self.max_angular_speed
                self._state = "hold_pos"
                self._state_timer = 0
        elif self._state == "hold_pos":
            self._state_timer += dt_ticks
            if self._state_timer >= self.hold_ticks:
                self._state = "accel_neg"
        elif self._state == "accel_neg":
            # decrease angular_velocity toward negative max
            self.angular_velocity -= self.angular_accel * dt_ticks
            if self.angular_velocity <= -self.max_angular_speed:
                self.angular_velocity = -self.max_angular_speed
                self._state = "hold_neg"
                self._state_timer = 0
        elif self._state == "hold_neg":
            self._state_timer += dt_ticks
            if self._state_timer >= self.hold_ticks:
                self._state = "accel_pos"

        # 根据当前角速度更新每个子敌角度与位置
        for sub in self.sub_enemies:
            sub["angle"] += self.angular_velocity * dt_ticks

            # 根据新的角度计算子敌位置（使用缩减后的半径）
            effective_radius = cfg["sp1"]["sub_enemy_radius"] * self.radius_mult
            sub["x"] = enemy["x"] + effective_radius * math.cos(sub["angle"])
            sub["y"] = enemy["y"] + effective_radius * math.sin(sub["angle"])

            # 再次夹取到 GAME_AREA 内，防止越界
            sub["x"] = max(GAME_AREA["x"] + sub["radius"], min(GAME_AREA["x"] + GAME_AREA["width"] - sub["radius"], sub["x"]))
            sub["y"] = max(GAME_AREA["y"] + sub["radius"], min(GAME_AREA["y"] + GAME_AREA["height"] - sub["radius"], sub["y"]))

            # 发射计时，达到频率则发射一枚子弹
            sub["fire_tick"] += dt_ticks
            if sub["fire_tick"] >= fire_rate:
                sub["fire_tick"] = 0.0
                vx = math.cos(sub["angle"]) * cfg["bullet"]["speed"]
                vy = math.sin(sub["angle"]) * cfg["bullet"]["speed"]
                # 支持从 sp1 配置读取椭圆参数
                b = {
                    "x": sub["x"],
                    "y": sub["y"],
                    "vx": vx,
                    "vy": vy,
                    "radius": cfg["bullet"]["radius"],
                    "color": cfg["bullet"]["color"],
                    "shape": cfg.get("sp1", {}).get("bullet_shape", "circle")
                }
                axes = cfg.get("sp1", {}).get("bullet_axes")
                if axes and isinstance(axes, (list, tuple)) and len(axes) >= 2:
                    try:
                        scale = self.get_scale()
                        b["major"] = int(axes[0] * scale)
                        b["minor"] = int(axes[1] * scale)
                        b["radius"] = int(b["minor"])
                    except Exception:
                        pass
                bullets.append(b)
                # 发射音（可选）
                try:
                    if hasattr(self, "play_sfx") and self.play_sfx is not None:
                        self.play_sfx("tan00", force_override=True, target_channels=(self.config.get("audio", {}).get("tan_channel", [])), volume=self.config.get("audio", {}).get("tan_volume", 0.5),rate_limit_seconds=0.2)
                except Exception:
                    pass

    def take_damage(self, amount: int):
        try:
            if self.hp is None:
                return False
            self.hp = max(0, int(self.hp) - int(amount))
            return self.hp <= 0
        except Exception:
            return False


class SP2SpellCard(SpellCardBase):
    """SP2 实现：
    - 周期性在画面上方/上三分之一处生成一个子敌（逻辑实体），该子敌朝向玩家并以扇形发射多枚子弹。
    - 本实现不保留子敌实体的长期状态，仅在生成时计算并发射子弹。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.score_reward = 2000
        # 符卡血量
        self.hp = int(self.config.get("sp2", {}).get("hp", 30))
        # spawn_tick 用于计数到下一次 spawn
        self.spawn_tick = 0.0
        # 可通过 config['sp2']['duration'] 单独设置 SP2 持续时间（秒）
        sp2_duration = self.config.get("sp2", {}).get("duration")
        if sp2_duration is not None:
            self.duration_ticks = int(sp2_duration * 60)
        # 支持多阶段（mode）攻击：从 config['sp2']['modes'] 读取若干模式
        # 每个模式在 cfg 中以 dict 定义，示例在 config.yml 中给出
        self.mode_states = {}
        modes_cfg = self.config.get("sp2", {}).get("modes", {})
        for name in modes_cfg:
            # 每个模式维护自己的 spawn_tick
            self.mode_states[name] = {"spawn_tick": 0.0}
        # 用于跟踪时间驱动的阶段与 hp 驱动的阶段
        self.elapsed_ticks = 0
        self._phase_idx = None
        # 阶段依据：'time' 或 'hp'
        self.phase_by = self.config.get("sp2", {}).get("phase_by", "time")

    def init(self):
        """重置生成计时器（在符卡开始或重置时调用）。"""
        self.spawn_tick = 0.0
        # 重置符卡血量与阶段状态（避免上一次回合残留）
        self.hp = int(self.config.get("sp2", {}).get("hp", 30))
        self.elapsed_ticks = 0
        self._phase_idx = None
        # reset per-mode spawn ticks
        for k in list(self.mode_states.keys()):
            self.mode_states[k]["spawn_tick"] = 0.0
        # 启动等待（在符卡开始前有短暂无行为期）
        self.starting_ticks = getattr(self, 'start_delay_ticks', int(2 * 60))
        self.play_sfx("charge", force_override=True, target_channels=(self.config.get("audio", {}).get("tan_channel", [])), volume=1.5, rate_limit_seconds=0.2)        

    def update(self, dt_ticks):
        # 更新 elapsed
        self.elapsed_ticks += dt_ticks
        # 计算当前阶段（0,1,2,3）根据 phase_by
        total = max(1, self.duration_ticks)
        phase_idx = 0
        try:
            if self.phase_by == "hp" and self.hp is not None:
                # hp 驱动：以剩余hp / 初始hp 来判断阶段
                init_hp = int(self.config.get("sp2", {}).get("hp", 1))
                frac = 1.0 - (self.hp / init_hp) if init_hp > 0 else 0.0
            else:
                # time 驱动：以 elapsed / total
                frac = min(1.0, float(self.elapsed_ticks) / float(total))
            if frac < 1.0/4.0:
                phase_idx = 0
            elif frac < 2.0/4.0:
                phase_idx = 1
            elif frac < 3.0/4.0:
                phase_idx = 2
            else:
                phase_idx = 3
        except Exception:
            phase_idx = 0
        # 若阶段发生变化，则清除敌方子弹（阶段切换时移除敌弹）
        if self._phase_idx is None:
            self._phase_idx = phase_idx
        elif self._phase_idx != phase_idx:
            try:
                self.get_bullets().clear()
            except Exception:
                pass
            self._phase_idx = phase_idx
        # 根据 phase_idx 决定启用哪些模式：
        # 0 -> [mode1], 1 -> [mode1,mode2], 2 -> [mode1,mode2,mode3], 3 -> [mode1,mode2,mode3,mode4]
        enabled_modes = set()
        if phase_idx == 0:
            enabled_modes.add("mode1")
        elif phase_idx == 1:
            enabled_modes.update(["mode1", "mode2"])
        elif phase_idx == 2:
            enabled_modes.update(["mode1", "mode2", "mode3"])
        elif phase_idx == 3:
            enabled_modes.update(["mode1", "mode2", "mode3", "mode4"])
        """周期性生成'子敌'并发射扇形子弹。

        生成逻辑：
        - 在 GAME_AREA 的上方 1/3 区域处随机选 x和y
        - 计算指向玩家的基础角度 base_angle
        - 以 base_angle 为起点，按配置的角度步长发射若干颗子弹
        """
        cfg = self.config
        GAME_AREA = self.get_game_area()
        player = self.get_player()
        bullets = self.get_bullets()

        # 支持多种模式：可同时启用多个模式（config 中每个 mode 有 enabled 字段）
        modes_cfg = cfg.get("sp2", {}).get("modes", {})
        # 公用生成 helper：根据 mode_cfg 发射子弹（从 sub_x, sub_y）
        def _spawn_bullets_from(sub_x, sub_y, mode_cfg):
            # 模式可覆盖发射参数与子弹数据
            fire_count = mode_cfg.get("fire_count", cfg["sp2"].get("fire_count", 12))
            fire_angle = math.radians(mode_cfg.get("fire_angle", cfg["sp2"].get("fire_angle", 30)))
            bullet_speed = mode_cfg.get("bullet_speed", cfg["bullet"].get("speed"))
            bullet_radius = mode_cfg.get("bullet_radius", cfg["bullet"].get("radius"))
            bullet_color = tuple(mode_cfg.get("bullet_color", cfg["sp2"].get("bullet_color", [255, 102, 102])))

            for i in range(fire_count):
                # 先计算起始点（若 spawn_radius>0 放在圆环上）
                spawn_radius_cfg = mode_cfg.get("spawn_radius", cfg["sp2"].get("spawn_radius", 0))
                spawn_radius = spawn_radius_cfg * self.get_scale() if spawn_radius_cfg else 0
                if spawn_radius > 0:
                    theta = (2 * math.pi) * (i / max(1, fire_count))
                    bx = sub_x + spawn_radius * math.cos(-theta)
                    by = sub_y + spawn_radius * math.sin(-theta)
                    # 子弹速度方向：从圆心指向子弹的径向方向（向外）
                    direction_angle = math.atan2(by - sub_y, bx - sub_x)
                else:
                    bx = sub_x
                    by = sub_y
                    # 原有行为：朝向玩家并按扇形角度梯度分布
                    direction_angle = math.atan2(player["y"] - sub_y, player["x"] - sub_x) - i * fire_angle

                vx = math.cos(direction_angle) * bullet_speed
                vy = math.sin(direction_angle) * bullet_speed

                # 支持椭圆形子弹：若模式或符卡设置了 'bullet_axes' 或 'bullet_major'/'bullet_minor'
                b = {
                    "x": bx,
                    "y": by,
                    "vx": vx,
                    "vy": vy,
                    "radius": bullet_radius,
                    "color": bullet_color,
                    "shape": mode_cfg.get("bullet_shape", cfg.get("sp2", {}).get("bullet_shape", "circle"))
                }
                # 读取轴长（未缩放）；优先 mode_cfg -> cfg['sp2']
                axes = mode_cfg.get("bullet_axes") or cfg.get("sp2", {}).get("bullet_axes")
                if axes and isinstance(axes, (list, tuple)) and len(axes) >= 2:
                    try:
                        scale = self.get_scale()
                        b["major"] = int(axes[0] * scale)
                        b["minor"] = int(axes[1] * scale)
                        # 碰撞时按短轴计算半径
                        b["radius"] = int(b["minor"])
                    except Exception:
                        pass
                else:
                    # 也支持单独字段
                    maj = mode_cfg.get("bullet_major", cfg.get("sp2", {}).get("bullet_major"))
                    mino = mode_cfg.get("bullet_minor", cfg.get("sp2", {}).get("bullet_minor"))
                    if maj and mino:
                        try:
                            scale = self.get_scale()
                            b["major"] = int(maj * scale)
                            b["minor"] = int(mino * scale)
                            b["radius"] = int(b["minor"])
                        except Exception:
                            pass

                bullets.append(b)
                # 发射音（可选）
                try:
                    if hasattr(self, "play_sfx") and self.play_sfx is not None:

                        self.play_sfx("tan00", force_override=True, target_channels=(self.config.get("audio", {}).get("tan_channel", [])), volume=self.config.get("audio", {}).get("tan_volume", 0.5),rate_limit_seconds=0.2)
                except Exception:
                    pass

        # 遍历每个模式并按各自 spawn_rate 触发
        for name, mode in modes_cfg.items():
            # 同时尊重配置的 enabled 和当前阶段允许的模式
            if not mode.get("enabled", False) or name not in enabled_modes:
                continue
            state = self.mode_states.setdefault(name, {"spawn_tick": 0.0})
            state["spawn_tick"] += dt_ticks
            rate = mode.get("spawn_rate", cfg.get("sp2", {}).get("spawn_rate", 15))
            if state["spawn_tick"] < rate:
                continue
            state["spawn_tick"] = 0.0

            mtype = mode.get("type", 2)
            # 模式1：在敌机周围一定半径圈内生成子机
            if mtype == 1:
                enemy = self.get_enemy()
                count = mode.get("spawn_count", 1)
                r = mode.get("spawn_radius", cfg.get("sp2", {}).get("spawn_radius", 0)) * self.get_scale()
                for _ in range(count):
                    theta = random.uniform(0, 2 * math.pi)
                    sx = enemy["x"] + r * math.cos(theta)
                    sy = enemy["y"] + r * math.sin(theta)
                    _spawn_bullets_from(sx, sy, mode)

            # 模式2：原有行为（在上三分之一区域随机生成）
            elif mtype == 2:
                margin = max(10, int(20 * self.get_scale()))
                for i in range(2):
                    sx = random.uniform(GAME_AREA["x"] + margin, GAME_AREA["x"] + GAME_AREA["width"] - margin)
                    sy = GAME_AREA["y"] + random.uniform(0, GAME_AREA["height"] / 3)
                    _spawn_bullets_from(sx, sy, mode)

            # 模式3：在屏幕两侧左右两侧1/4区域同时随机生成子机，y > 1/2 区域
            elif mtype == 3:
                ga_x = GAME_AREA["x"]
                ga_y = GAME_AREA["y"]
                ga_w = GAME_AREA["width"]
                ga_h = GAME_AREA["height"]
                # 改为在上半区（y 小的方向）生成：y 范围为 [ga_y, ga_y + ga_h/2]
                y_top_min = ga_y
                y_top_max = ga_y + ga_h / 3
                left_x_min = ga_x
                left_x_max = ga_x + ga_w * 0.25
                right_x_min = ga_x + ga_w * 0.75
                right_x_max = ga_x + ga_w
                # 并行在左右两侧各生成一名或多名子机
                pairs = mode.get("pairs", 1)
                for _ in range(pairs):
                    lx = random.uniform(left_x_min, left_x_max)
                    ly = random.uniform(y_top_min, y_top_max)
                    rx = random.uniform(right_x_min, right_x_max)
                    ry = random.uniform(y_top_min, y_top_max)
                    _spawn_bullets_from(lx, ly, mode)
                    _spawn_bullets_from(rx, ry, mode)
            elif mtype == 4:
                # 模式4：在敌机处不朝向玩家生成，子弹以固定角度梯度分布（不指向玩家）
                enemy = self.get_enemy()
                sx = enemy["x"]
                sy = enemy["y"]
                _spawn_bullets_from(sx, sy, mode)

            else:
                # 未知类型退化为模式2
                sx = random.uniform(GAME_AREA["x"], GAME_AREA["x"] + GAME_AREA["width"])
                sy = GAME_AREA["y"] + random.uniform(0, GAME_AREA["height"] / 3)
                _spawn_bullets_from(sx, sy, mode)

    def take_damage(self, amount: int):
        try:
            if self.hp is None:
                return False
            self.hp = max(0, int(self.hp) - int(amount))
            return self.hp <= 0
        except Exception:
            return False

