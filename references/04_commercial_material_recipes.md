# 十二大商业级写实材质家族 — Cycles 5.2.1 完整配方卡 & 12 项反 CG 守卫（Skill `v1.3`）

> 覆盖 12 大商业材质家族、**4 档旧化（`wear_tier = 0..3`）**、**8 类品类自适应多缺陷贴图栈（`scratch_profile="auto"`）**、**Poly Haven CC0 实扫基底集成**、**`PBR_AutoUV` 真实米制自动 UV**、**3D 连续磨损打散 + 凸边门控**、**6 波段物理 Cauchy 色散钻石**与 **12 项反 CG 鉴证红线**（空间摩擦学依据详见 [05_wear_tribology_and_spatial_zones.md](./05_wear_tribology_and_spatial_zones.md)）。

---

## 0. 八大品类多缺陷贴图栈（`scratch_profile="auto"`）与 12 项反 CG 质量守卫

### 0.1 八大品类多缺陷贴图栈（`v1.3` 标定参数）
`pbr_builders.py` 从 25 张 2K CC0 贴图库中按品类自动组合 2–5 张互补微缺陷图（受 `scratch_strength` [T0=0 / T1=0.22 / T2=0.55 / T3=0.85, 严格 `5–25 µm`]、`scratch_contrast` [1.8 / 1.5 / 1.3 + 纯黑去底雾]、`scratch_roughness_delta` [`+0.06/+0.14/+0.22`]、`pitting_strength` [T1=`0.08` / T2=`0.18` / T3=`0.38`]、`smudge_strength` [`0.70/1.0/1.25`，旗舰电子件 T0=`0.0` / T1<=`0.025`] 精细调控；亦可传入 `imperfection_stack: [...]` 手动覆写）：

| `scratch_profile` | 自动命中品类 | 25-Map 互补缺陷贴图栈 | 核心光学响应特征（v1.3 手术级升级） |
|---|---|---|---|
| **`metal_linear`** | 阳极/拉丝/涂漆/皱纹漆/铸造金属 | `micro_scratches` + `pitting_micro_dents` +（T2/3 `heavy_wear_scratches` + `impact_chips_dents` + `oil_grime_streaks`）+ `oxidized_patina_mottle` + `fingerprints_smudges` | 锐利内凹线性划痕（`Bump.invert=True`）+ **3D `OBJECT_BOX` 连续磨损打散（零 UV 缝切口！）** + **`0.485..0.515` 锐利悬崖 & `(4*m*(1-m))^4 * 0.35` 极细薄唇（喷粉 `×0.82` / 皱纹漆 `×0.72`，零黑烟灰带！）** |
| **`plastic_scuff`** | 哑光/高光工程塑料、ABS、橡胶壳体 | `pitting_micro_dents`（极克制 `<=18 µm` 微点）+ 双旋转稀疏 `scratch_plastic_scuffs` + `micro_scratches` + `wipe_marks_directional` / `fingerprints_smudges` | **`8–18 µm` SPI D1/D2 细蚀纹** + 深炭黑（`0.022–0.038`）+ **暗 ABS 及 T0–T2 漫反射发白强制 `= 0.0`（零亮灰米粒划痕！）**；刮痕严格门控于接触棱边（`clamp(edge*0.85 + hotspot + 0.12*cluster)`），靠**掠射降糙 `-0.10..-0.16`（`>=0.10`）+ `8–20 µm` 凹沟**读出！ |
| **`car_swirl`** | 汽车多层车漆、高光钢琴漆/碳纤清漆 | `swirl_marks_normal`（链式叠加橘皮入 `Coat Normal`）+ `scratch_glass_sleeks` + `water_spots_mineral` + `fingerprints_smudges` | 仅作用于清漆层 `Coat Normal` & `Coat Roughness` — **严禁改变底漆漫反射色** |
| **`glass_sleek`** | 光学玻璃、蓝宝石表镜、镜头、前盖屏 | `scratch_glass_sleeks`（极稀疏 `2–6 µm` 微丝）+ `wipe_marks_directional` + `water_spots_mineral` + `fingerprints_smudges` | 极微高光粗糙度与微米凹凸 — **零漫反射色偏** |
| **`leather_scuff`** | 全粒面苯胺真皮、油蜡皮、麂皮 | `leather_pores` + `scratch_leather_creases` + `fingerprints_smudges` | **毛孔凹腔微 AO（`0.72..1.0`）+ 粗糙度反转** + 凸边暖蜡 Pull-up + 手触 `burnish_shine` |
| **`wood_varnish`** | 实木清漆、胡桃木/玫瑰木胶合板 | `wood_grain_pores` + `impact_chips_dents` + `micro_scratches`（主入 `Coat Roughness`） | 优先叠加于 Poly Haven 实扫木纹之上，严禁裸 `TexWave` 条纹 |
| **`fabric_wear`** | 亚麻、圈圈呢、丝绒、声学网布、科技尼龙 | `fabric_weave_height`/`normal` + `fabric_pilling_fuzz` + `dust_speckle` | 经纬缝微 AO + 绒毛倒毛/起球 — **绝对零硬划痕、绝对禁用 `NG_AntiTile_VoronoiUV`！** |
| **`none`** | 钻石、纯净液体、美妆散粉、无瑕瓷器 | 仅基础微公差 | 绝对纯净光学表面 |

### 0.2 12 项反 CG 鉴证红线总览（12-Point Anti-CG Forensic Guardrails）

| # | 适用题材 | 典型 CG 穿帮 | Skill `v1.3` 永久工程守卫 |
|---:|---|---|---|
| **1** | 实木家具/弯板 | 程序 `TexWave` 卡通斑马木纹 | 实木强制走 Poly Haven 实扫 PBR（`polyhaven_texture_id` + `Multiply` 改色）；Lint `WOOD_PROCEDURAL_WAVE_CARTOON` |
| **2** | 圆柱音箱/网布 | 音箱网布 Voronoi 方块拼布缝 | `auto_fix_uv_real_world_scale(mode="cylinder")` 建 `PBR_AutoUV` + **硬禁方向性材质调用 `NG_AntiTile_VoronoiUV`**（`DIRECTIONAL_VORONOI_ANTITILE_BANNED` ERROR） |
| **3** | 丝绒/古雕金 | 橡胶感丝绒 & 融化黄油古雕金 | `velvet_suede` `Facing^1.8` `0.42×` 深核倒毛 + `0.20 mm` 微绒；`antique_gold` 凹腔 `AO` 浓缩咖啡棕铜锈 vs 抛亮凸脊 |
| **4** | 亚麻/多层夹板 | 扁平发白亚麻纱布 & 假胶合板条纹 | 织物**经纬缝微 AO 压暗**（`0.58..1.0` / `0.44..1.0`）；`plywood_edge` 纤维交替叠层 + 暗酚醛胶线 + 逐层明糙差 |
| **5** | 工业机箱/暗 ABS | ABS 亮灰米粒划痕 & 倒角宽黑烟灰带 | 暗 ABS `8–18 µm` 细蚀纹 + 深炭黑（`0.022–0.038`）+ **发白 `= 0.0`**（边缘门控双旋转稀疏刮痕：掠射降糙 `-0.10..-0.16` + `8–20 µm` 凹沟）；喷粉掉漆锁 **`0.485..0.515` 悬崖 + `(4*m*(1-m))^4 * 0.35` 薄唇（`×0.82`）零黑烟灰带！** |
| **6** | 复古仪器/皱纹漆 | 圆柱 UV 缝一刀切 & 平壁大块掉漆斑 | `crinkle_enamel` 漆黑 `0.014–0.022` + `0.55 mm` 绸脊；**`ALWAYS_3D_OBJECT_BOX_SLOTS` 强制 3D 连续采样**（Lint `WEAR_BREAKUP_UV_SEAM_RISK` ERROR）；`edge_chip_metal` 强制经 **`Raw Convex Edge` 凸边门控** + 薄唇（`×0.72`） |
| **7** | 精密腕表/表镜 | 锡纸大三角鱼鳞纹、表盘捏尖、霓虹紫 AR | `perlage` 锁 `2.2 mm` 圆径（`0.0088 m`）；`sunburst_radial` 中心 `r < 1.5 mm` 柔退消捏尖；`sapphire` AR 压至 `102–118 nm @ IOR 1.38` |
| **8** | 旗舰电子/镜头 | 糊雾/砂纸 AG 玻璃 & 发灰镜头内筒 | `frosted_ag_glass` 锁微距可辨酸蚀微晶（**`etch_scale=4200`**, **`flake_scale=6800`**, `flake_strength=0.115`, `Metallic 0.34`, `Rough 0.25`, `Coat 0.40@0.16`）+ T0=`0.0`/T1<=`0.025` 极净油膜；内筒强制 **`optical_black_baffle`**（`0.008–0.015`） |
| **9** | 精密笔具/小五金 | 小尺度精密笔杆表面橘皮肿胀 | 尺度感知微凹凸律：`<15 cm` 精密件 `anodized_beadblast <= 10 µm`（`scale >= 5000`），`piano_lacquer <= 4 µm` |
| **10** | 钻石/彩宝戒托 | 过饱和假彩边钻石、无台面焦散 & 跑焦玛瑙 | 钻石强制 **6 波段物理 Cauchy `ShaderNodeBsdfGlass`（`n_d=2.4175`, `V_d=55.3`, `dispersion_boost=1.0`）+ `studio_rig="jewelry_caustics"`** 实机路径追踪台面焦散（Lint `DIAMOND_DISPERSION_BOOST_HIGH`）；玛瑙 6 阶晶质层理 + **`f/5.6–f/8.0`** |
| **11** | 侘寂粗陶/陶器 | 均匀波点麻疹或被抹平泥棕的粗陶 | `unglazed_wabi_sabi` 始终叠铸 **2 八度 `0.15–0.55 mm` 粗砂微孔齿感（`distance=0.00028 m`, `strength=0.75–0.82`）+ 暖信乐烧窑变 + 域扭曲聚团铁斑** + `textile_raking` **`34°` 抬高主光 & `45°` 高位微轮廓光** |
| **12** | 真皮坐具/酒香瓶 | 塑料膜感真皮 & 中心过曝死白酒瓶 | `aniline_leather` 毛孔微 AO（`0.72..1.0`）+ 粗糙度反转（`0.63 → 0.34`）+ 凸边 Pull-up；酒瓶用 `studio_rig="beverage_backlit"` |

---

## 1. 精密金属、复古烤漆与钟表工艺（`precision_metal`）
*适用：直线/径向拉丝金属、精密喷砂阳极、复古黑皱纹漆、古雕氧化金/青铜、瑞士鱼鳞纹与太阳纹表盘、镜面表壳与光学消光黑筒。*

- **核心节点拓扑（v1.2 升级）**：
  - **导体基底**：优先 **`ShaderNodeBsdfMetallic`**（`F82` 模式或 `PHYSICAL_CONDUCTOR` 实测 RGB $n, k$）；配 `studio_rig="metal_darkroom"` 的 V-渐变条灯 + 负补光卡雕出白-金属-纯黑三区高反差。
  - **复古黑皱纹烤漆（`crinkle_enamel` — v1.3 升级配方）**：真漆黑线性反照率 **`0.014–0.022`**（默认 `(0.016, 0.017, 0.019)`，Linter 放行至 `0.014`）+ 域扭曲反转 **`Voronoi DISTANCE_TO_EDGE`** 构造 **`0.4–0.7 mm`（默认 `0.55 mm`）** 紧致细窄褶脊 + 高频微波纹；**绸面亮脊 `Roughness 0.22–0.30`（默认 `0.24`）vs 哑暗沟谷 `Roughness 0.55`** + 微弱烤漆釉 `Coat(0.18, Rough=0.20)`；**磨损打散槽强制 3D `OBJECT_BOX`（零 UV 缝直线一刀切！）**，边缘掉漆经 **`Raw Convex Edge` 凸边门控（零平壁油漆斑！）+ `0.485..0.515` 锐利悬崖 + `(4*m*(1-m))^4 * 0.35` 极细薄唇（`×0.72`，零宽黑烟灰！）+ `0.00015 m` 台阶**露出拉丝复古黄铜底材！
  - **古雕氧化金 / 做旧青铜（`antique_gold` / `oxidized_bronze`）**：以零件尺度 **`ShaderNodeAmbientOcclusion(inside=False, Distance=part_size_m*0.08)`** 精准锁定雕刻凹纹深缝，向内混入**深浓缩咖啡棕氧化铜锈（`Albedo ×0.14`, `Metallic 0.25`, `Roughness 0.72`）**，同时保持凸起卷草棱脊高抛光纯金/青铜（`Metallic 1.0`, `Roughness 0.14–0.22`），彻底根除“融化黄油”扁平感！
  - **瑞士鱼鳞纹（`perlage`）**：强制锁定真实钟表 **`2.2 mm` 单圆径（`0.0088 m` 平铺周期，`tile_scale = 1.0 / 0.0088`）** + `perlage_rotation`（`Non-Color` + **`interpolation='Linear'`**，**仅入 `Anisotropic Rotation`**，严禁入 `Bump`！）+ `Anisotropic 0.88`, `Roughness 0.26`，彻底消灭放大后的“锡纸大三角”。
  - **无捏尖径向太阳纹表盘（`sunburst_radial`）**：细腻周期性径向 `TexGabor`/波纹金属光（`Metallic 0.92`, `Roughness 0.16–0.24`, `Anisotropic 0.72`, `RADIAL_Z`）+ **中心 `r < 1.5 mm` 平滑衰减罩**（消除极点几何锥形捏尖！）+ 表盘清漆釉面 **`Coat(Weight=0.60, Roughness=0.04, IOR=1.52)`**。
  - **精密喷砂阳极（`anodized_beadblast` — 尺度感知律）**：对 `<15 cm` 精密钢笔/表壳自动收紧喷砂微珠至 **`0.08–0.18 mm`（`scale >= 5000` 对象米制）** 且 **`Bump.Distance <= 0.000010 m`（10 µm）**；哑黑阳极锁深邃金属黑 `0.015–0.028`（默认 `0.020`, `Metallic 0.92`, `Roughness 0.27`）。
  - **光学镜头内消光黑筒（`optical_black_baffle`）**：极低反射消光黑 `0.008–0.015`（默认 `0.010`, `Metallic 0.08`, `Roughness 0.62`, `Diffuse Roughness 0.55`, `Specular IOR Level 0.12`，Linter 放行至 `0.008`）。
  - **直线/径向拉丝与锻打铸铁**：`TexGabor(2D)` 直线拉丝（严禁挂 `NG_AntiTile_VoronoiUV`！）；`NG_Aniso_Radial_Brushed` 支持 `RADIAL_X/Y/Z`；磨损打散强制连续 **3D `OBJECT_BOX`**，掉漆露底经 `Raw Convex Edge` 门控 + **`0.485..0.515` 悬崖 + 4 次方极细薄唇（喷粉 `×0.82` / 皱纹漆 `×0.72`）** + `0.00015 m` 物理台阶露出干净平滑拉丝裸金属（`Roughness 0.14–0.20`）。
- **旧化档位**：`Tier 0` 纯光学精纯；`Tier 1` 掠射微油膜；`Tier 2` 局部 `5–25 µm` 凹划痕 + 凸边抛亮；`Tier 3` 极锐利暗底漆碎裂掉漆露拉丝裸金属 + 接缝零镜面浮灰。

---

## 2. 汽车多层车漆、太阳纹与斜纹碳纤维（`automotive_paint`）
*适用：固态漆、金属薄片漆、珠光变色漆、清漆太阳纹、2×2 斜纹树脂碳纤维。*

- **核心节点拓扑**：
  - **固态漆 / 金属薄片漆 / 珠光漆**：`Principled` + `NG_DualNormal_MetalFlakes`（底材 `Normal`）+ 独立光洁 `Coat(Weight=1.0, Roughness=0.015–0.03, IOR=1.6–1.8)` + 独立 `Coat Normal` 橘皮（`Noise(Detail=1.5)`, `10–30 µm`）；珠光漆配 `Thin Film(200–480 nm, IOR=1.25–1.42)`。
  - **清漆太阳纹（仅限 `Tier 2+` / `enable_swirls=True`）**：`swirl_marks_normal`（默认 `swirl_strength=0.07`, `coat_ior=1.75`）与 `OrangePeel_CoatBump` 链式共存入 `Coat Normal`；叠加 `fingerprints_smudges` & `water_spots_mineral` 至 `Coat Roughness`。
  - **2×2 斜纹碳纤维（`carbon`）**：`Metallic 0.52`, `Roughness 0.28–0.38`, `Anisotropic 0.70` + `carbon_twill_mask` 驱动经纬旋转差 `0.25` + `carbon_twill_normal` 合并保留 `Bevel Normal` + 顶层光洁树脂 `Coat(1.0, 0.02, IOR=1.54)`；缺/拉伸 UV 走 `PBR_AutoUV`，**严禁调用 `NG_AntiTile_VoronoiUV`！**
- **旧化档位**：`Tier 0` 禁太阳纹；`Tier 1` 极微擦拭雾感；`Tier 2` 局部太阳纹 + 微划痕；`Tier 3` 锐利碎石崩漆露底漆/金属 + 物理台阶 + 下裙边浮尘。

---

## 3. 消费电子特种背板、工业喷粉与哑光 ABS（`electronics_backplate`）
*适用：旗舰手机丝绸 AG 磨砂玻璃背板、微亮片/钢琴漆壳体、工业喷粉机箱、深炭黑哑光 ABS 面板、炫彩镀膜背板、CNC 中框。*

- **核心节点拓扑（v1.3 手术级升级）**：
  - **精密酸蚀微晶 AG 磨砂玻璃背板（`frosted_ag_glass`）**：锁定宏微距清晰可辨、绝不被 OIDN 抹成糊雾塑料的酸蚀微晶丝光——**`etch_scale = 3200–5200`（默认 `4200` → `0.18–0.30 mm` 丝绸微晶）、`flake_scale = 5500–8000`（默认 `6800`）、`flake_strength = 0.09–0.14`（默认 `0.115`）**，同步驱动 `Coat Normal` 与 `0.58×` 次表层 `Base Normal`；搭配丝绸金属基底（`Metallic 0.28–0.38` [默认 `0.34`], `Roughness 0.22–0.28` [默认 `0.25±0.025`]）+ `Coat(Weight=0.40, Roughness=0.16, IOR=1.52)`，排除粗糙 `surface_roughness_var`，并自动钳位旗舰油膜 **`smudge_strength`: Tier 0 = `0.0` / Tier 1 <= `0.025`**（零云雾糊斑！）。
  - **深炭黑哑光注塑 ABS（`abs` / `molded`）**：锁定深炭黑线性反照率 **`0.022–0.038`**（默认 `0.028`, `Roughness 0.46`, `Diffuse Roughness 0.25`，Linter 拦截 `> 0.09` 发灰！），SPI D1/D2 模蚀纹严格钳位 **`8–18 µm`**（Linter 拦截 `> 30 µm`）；**暗 ABS 与 Tier 0/1/2 漫反射应力发白强制 `= 0.0`（彻底消灭亮灰米粒划痕印章！）**，刮痕采用双旋转稀疏尺度并严格门控在接触棱边/USB 口周（`clamp(edge*0.85 + contact_hotspot + 0.12*cluster)`），靠**掠射高光降糙（`-0.10..-0.16`, `>=0.10`）+ `8–20 µm` 内凹细沟**读出真实质感！
  - **工业缎面喷粉烤漆（`powder_coat`）**：细绸面喷粉微齿（`0.4 mm` 尺度、`15 µm` 微凹凸、`Roughness 0.30–0.36`）+ **3D `OBJECT_BOX` 连续打散 + `Raw Convex Edge` 凸边门控 + `0.485..0.515` 锐利悬崖 + `(4*m*(1-m))^4 * 0.35` 极细薄唇（`×0.82`，彻底消灭倒角黑炭污带！）+ `0.00015 m` 台阶**露出明亮拉丝裸铝（`Roughness 0.14–0.20`）。
  - **高光碳塑微粒钢琴漆（`lacquer` — 尺度感知律）**：深黑电介质底（`metallic=0.02`, `0.024` linear）+ 镜面 `Coat(1.0, Rough=0.014, IOR=1.60)`，`<15 cm` 钢笔/小曲面橘皮 `Bump <= 4 µm` 保障倒影丝滑无肿胀。
  - **炫彩镀膜（`iridescent`）& 微亮片（`flake`）& CNC 中框（`cnc`）& 消光筒（`optical_black_baffle`）& 皱纹漆（`crinkle_enamel`）**：`NG_ThinFilm_Angle_NM` 输出原始纳米 `150–550 nm`；CNC 拉丝保持连续不断裂（禁用 Voronoi 防平铺）。

---

## 4. 多层光学玻璃、液体与酒瓶摄影（`optical_glass_liquid`）
*适用：蓝宝石表镜、多片 AR 镀膜镜头、红酒/香槟/香水瓶与液体、渐变磨砂、长虹玻璃、车灯棱格。*

- **核心节点拓扑（v1.2 升级）**：
  - **克制蓝宝石表镜 AR 镀膜（`sapphire` / `watch_crystal`）**：`IOR = 1.77`, `Roughness = 0.004`, **`Thin Film Thickness = 102–118 nm`（默认 `108 nm`）, `Thin Film IOR = 1.38`**，并与无膜蓝宝石平滑混匀，仅在掠射弧边现一抹轻语般真实蓝宝石深蓝反光，**彻底消除荧光霓虹紫边框！**
  - **酒瓶/香槟/香水瓶光学与 `beverage_backlit` 协同**：表面 `Principled(Transmission=1.0, Base Color=0.99, IOR=1.52/1.355)` + **`Volume Absorption`**（Beer-Lambert 厚底深色、薄壁清透；液体微穿插内壁 `0.05 mm`；气泡锁 `IOR=1.0`）；校准与商拍强制切换 **`studio_rig="beverage_backlit"`**（瓶后半透窄灯箱点亮宝石般液色 + 左右 `1:9` 极窄垂直勾边条灯 + 瓶前中心离镜黑旗彻底消除正面过曝死白！）。
  - **外亮内磨砂 / 渐变磨砂 / 长虹玻璃 / 多片 AR 镜头**：渐变磨砂走原点无关 `TexCoord.Generated.Z`；多片 AR 镜头微错 `IOR (1.50/1.52/1.55)` + `optical_black_baffle` 绝对黑内筒；`optics_glass` 档保证 `transmission >= 16, volume >= 4`。
- **旧化档位**：`Tier 0` 绝对通透；`Tier 1` 掠射微指纹；`Tier 2` 用 **`height_band`** 在瓶肩/瓶跟叠加环形擦伤（自动屏蔽反照率发灰与金属露底）；`Tier 3` 明显冷凝水迹与瓶肩浮灰。

---

## 5. 钻石与高色散宝石光学（`diamond_gemstone` — v1.3 升级）
*适用：明亮式/祖母绿切工钻石、水晶棱镜彩虹焦散、18K 奢华珠宝戒托。*

- **核心节点拓扑（v1.3 6 波段物理 Cauchy 棱镜）**：
  - `NG_Dispersion_Glass_RGB` 采用 **6 波段精确能量守恒物理 Cauchy `ShaderNodeBsdfGlass`（`MULTI_GGX`）棱镜**（`656 nm` Red → `420 nm` Violet，权重总和严格 `(1.0, 1.0, 1.0)`；每条波长独立拥有精确 Fresnel 与全内反射 TIR 临界角！）；
  - 默认锁真实钻石常数：**`ior = 2.4175`, `abbe_number = 55.3`, `dispersion_boost = 1.0`**（6 波段折射率 `[2.4098, 2.4175, 2.4260, 2.4354, 2.4447, 2.4542]`；Linter 对 `> 1.35` 报 `DIAMOND_DISPERSION_BOOST_HIGH` WARN）；保持 `Fast Shadow Bypass = 0.0` 以允许实机路径追踪焦散穿透；
  - 强制配 **`studio_rig="jewelry_caustics"`**（`max_bounces=24`, `transmission_bounces=16`, `glossy_bounces=12`, `blur_glossy=0.05`, `sample_clamp_indirect=0.0`, 2 盏 `0.032–0.06 m` 针尖火花盘灯 + `Roughness=0.42` 半哑丝缎暗台面），在台面实机投影璀璨白光与光谱焦散斑！多景深珠宝微距继续严守 **Macro Focus Plane Rule（`f/5.6–f/8.0`）**。
- **旧化档位**：默认锁定 `Tier 0`（商业珠宝纯净火彩）。

---

## 6. 晶质条纹玛瑙与半透明 3S 软体（`subsurface_organic`）
*适用：晶质翡翠/孔雀石/红玉髓/烟晶条纹玛瑙、视差琥珀、美妆膏体/口红、TPU 软胶、薄壁气球。*

- **核心节点拓扑（v1.2 升级）**：
  - **晶质条纹玛瑙 / 玉髓（`gemstone_agate_3s`）**：**彻底淘汰模糊卡通橙色色块与扁平 `Translucent`！** 改用多八度域扭曲高细节 `Noise(Detail=10, Roughness=0.62)` + **6 阶锐利晶质石英/玉髓矿物色带 `ValToRGB`**，叠加真实光学 **`Transmission Weight = 0.45–0.72`（`IOR 1.54`, `Roughness 0.03–0.07`）** + 内部 **`Volume Absorption`（Beer-Lambert）** + 克制 **`Subsurface Weight = 0.25–0.45`（`Scale = 0.003–0.008 m`）** + 抛光清漆 `Coat(0.35, 0.018)`！内置三大真实矿物预设：**`malachite_emerald`**（翠绿孔雀石/翡翠）、**`deep_carnelian`**（深红玉髓）、**`smoky_banded_agate`**（烟晶条纹玛瑙）。
  - **视差琥珀（`NG_Parallax_Depth`）/ 膏体 / 口红 / 薄壁气球（`Thin Wall = True`）**：口红/TPU 强制水密流形，薄壳走 `Thin Wall = True` + `BackRim` 逆光验真。

---

## 7. 磨损橡胶、轮胎、路面贴花与水面（`rubber_road_water`）
*适用：汽车轮胎与卡钳、沥青路肩、路面补丁、水洼光学弯月面。*

- **核心节点拓扑**：轮胎用 `MixShader` 组合炭黑橡胶（`0.022–0.038`, `Diffuse Roughness 0.45`, 胎面 `0.70–0.82` vs 侧壁 `0.38–0.50`）+ **`NG_Surface_Dust_Layer` 纯零镜面 `Diffuse BSDF` 干土浮灰**塞入胎纹沟槽；水面接触弯月面用 `Geometry Proximity → Attribute → Bump`。

---

## 8. 真皮、丝绒与高端编织织物（`leather_fabric`）
*适用：全粒面苯胺真皮、高端宝石丝绒、比利时亚麻、圈圈呢羊毛、声学透声网布、科技尼龙。*

- **核心节点拓扑（v1.3 全面升级，配 `studio_rig="textile_raking"` `34°` 抬高掠射主光 + `45°` 高位微轮廓光验收！）**：
  - **宝石丝绒与麂皮（`velvet_suede`）**：实现真实物理 **Velvet Optical Flop（光学核心变暗倒毛）**——`LayerWeight.Facing → Math(POWER, 1.8)` 将正视核心压深至 **`0.38×–0.50×`（默认 `0.42×`）深邃宝石绒心**，掠射边缘柔亮泛出同色绒光，配合 **`Sheen Weight = 1.0`, `Sheen Roughness = 0.38`, `Diffuse Roughness = 0.88`, `Specular IOR Level = 0.10`** + **`0.20 mm` 微绒点阵凹凸（`0.00018 m`）** + 柔和坐区倒毛扫痕（Crushed-Nap Sweep），**彻底根治“橡胶塑料布”！**
  - **平纹亚麻（`woven_linen`）& 声学透声网布（`acoustic_mesh`）**：
    - 优先通过 `polyhaven_texture_id` / `polyhaven_search` 加载真实 Poly Haven CC0 实扫织物贴图集（如 `rough_linen` / `denim_fabric_05` / `hessian_380`）+ 无损 `Multiply` 改色；
    - 缺/拉伸 UV 强制走 **`coord_mode="AUTO_UV_METRIC"`**（圆筒音箱用 `AUTO_UV_CYLINDER`，坐垫用 `AUTO_UV_SMART`）精确 `1 UV = 1 m`；
    - **经纬缝微 AO 反照率压暗（Thread-Crevice Micro-AO）**：将编织高度/凹缝经 `MapRange(0..1 → 0.58..1.0)`（亚麻）或 `0.44..1.0`（深声学网布）**直接乘入 `Base Color`**，配合经纬杂色竹节（Melange Slub）与 28° 掠射光，令每根交错纱线拥有照片级立体阴影，绝不泛白扁平像医用纱布！
    - **硬禁 `NG_AntiTile_VoronoiUV`**（及粗块粗糙度叠加）！仅用低频 3D `Noise(Scale=3.0–3.5)` 做自然起伏，彻底消灭方块拼布缝！
  - **全粒面苯胺真皮（`aniline_leather`）**：将毛孔与粒面高度同步喂入两路核心调制——**① 毛孔凹腔微 AO 压暗（孔谷 `×0.72` vs 粒脊 `×1.0`）** + **② 粗糙度反转（凹孔哑糙 `0.58–0.68` [默认 `0.63`] vs 凸起粒面温润 `0.30–0.40` [默认 `0.34`]）** + 凸边曲率暖蜡泛浅（Pull-up）+ 坐区/扶手 `burnish_shine` 深色包浆，彻底根除乙烯基人造革塑料感！
  - **圈圈呢羊毛（`boucle_wool`）& 科技尼龙（`technical_nylon`）**：高 `Diffuse Roughness (0.65–0.85)` + 压低 `Specular IOR Level (0.14–0.28)` + `Sheen(MICROFIBER)`；大特写可启 `enable_fabric_displacement=True`（锁 `Midlevel=0.5`）。
- **铁律守卫**：全部纺织变体锁定 `scratch_profile="fabric_wear"`（**严禁硬划痕/掉漆/`Bump.invert=True`！**）且非金属 `wear_tier >= 2` 自动关闭亮金属露底。

---

## 9. 印刷包装、烫金、盲压与非 UV 贴花（`packaging_decal`）
*适用：红酒/香槟酒标、24K 烫金 Logo、盲压棉纸盒、非 UV 工业警示丝印。*

- **核心节点拓扑**：标签面片 `Shrinkwrap + Solidify(0.15 mm)` + 单一共享 `Mapping` 锁定分色遮罩；`MixShader` 拆分哑光棉纸底（`Diffuse Roughness 0.55` + 盲压 `50 µm` Bump）+ 局光油墨 + 干净二值 24K 金属烫金（`Metallic 1.0, Roughness 0.08–0.14`）；无 UV 贴花用 `TexCoord(Object=Empty) → TexImage(extension='CLIP')`。

---

## 10. 双层物理屏显、LED 与微颗粒粉体（`screen_emissive_powder`）
*适用：OLED/LCD 屏幕与前盖玻璃、黑体/窄谱 LED、美妆散粉与刷毛。*

- **核心节点拓扑**：双层屏幕留 `0.5–1.5 mm` 真实空气隙——底层无贴图默认息屏黑 `emission_strength=0.0`，前盖玻璃走 `glass_sleek` + `Is Shadow Ray` 透明阴影旁路；LED 用 `ShaderNodeBlackbody(6000–7000K)` / `ShaderNodeWavelength`。

---

## 11. 实木、胶合板切边、侘寂粗陶与矿石（`architecture_mineral_wood`）
*适用：胡桃木/玫瑰木/橡木实木家具、多层胶合板切边、侘寂无釉粗陶、含钛矿石与灰泥。*

- **核心节点拓扑（v1.3 全面升级）**：
  - **真实硬木（`wood_hardwood`）**：**强制优先通过 `polyhaven_texture_id` / `polyhaven_search` 拉取 Poly Haven CC0 实扫木纹**（如 `smoked_walnut_veneer`），配 **`coord_mode="AUTO_UV_BOX_PCA"`**（PCA 最长轴自动对齐 `U`，木纹天然沿椅腿/横梁顺向流淌！）与无损 `Multiply` 调色（可染玫瑰木/烟熏胡桃/暖橡木）+ 缎面清漆 `Coat(0.32, 0.12)`；离线兜底已彻底替换为多阶域扭曲大教堂年轮 + 拉伸 `Gabor` 导管凹凸，**严禁裸 `ShaderNodeTexWave` 斑马条纹（Linter 报 `WOOD_PROCEDURAL_WAVE_CARTOON`！）**。
  - **真实多层胶合板切边（`plywood_edge`）**：水平 **`1.5–2.5 mm` 薄木叠层** + **极细深色酚醛树脂暗胶缝** + **交替顺纹/端面木纤维微凹凸（相邻单板 `TexNoise` 方向正交拉伸！）** + 1D `WhiteNoise` 逐层明暗与粗糙度差异（`Roughness 0.44–0.56`），呈现真实打磨桦木/胡桃木胶合板边缘，彻底告别平滑棕色正弦斑马线！
  - **侘寂无釉粗陶（`unglazed_wabi_sabi` — v1.3 升级配方）**：**严禁未扭曲均匀 `Voronoi F1` 波点麻疹（Linter 报 `CERAMIC_UNWARPED_VORONOI_POLKADOTS`！）**，也绝不允许实扫墙面灰泥将原生陶泥颗粒抹平或压成泥暗棕！`_build_wabi_sabi_stoneware_nodes` 始终叠铸 **2 八度 `0.15–0.55 mm` 粗砂长石/石英微孔凹凸（`2000`/`5400`, `distance=0.00028 m`, `strength=0.75–0.82`）+ 暖信乐烧米白/暖黄/陶土窑变斑驳 + 微孔 AO + Z 轴域扭曲手拉坯微环（`0.00006–0.00012 m`）+ 域扭曲聚团铁斑**，并配 **`studio_rig="textile_raking"`（`34°` 抬高掠射主光 + `45°` 高位微轮廓光 `Calib_Textile_HighMicroRim`）** 清晰雕出瓶口肩颈与全器身粗砂齿感！
  - **含钛细腻矿石**：高八度 `TexNoise(FBM, Detail=12–15, Roughness=0.35)` 暗岩基底 + 拉伸 `Gabor` 金属矿脉。

---

## 12. 商业插画 / 风格化写实 PBR（`stylized_commercial_pbr`）
*适用：潮玩、设计感桌面静物、孟菲斯几何与高品味电商视觉。*

- **核心节点拓扑**：4 色相 + 中性色（线性白封顶 `0.80`，暗部 `0.025–0.035`）；`70–80%` 底面保持干净低噪双频 `Roughness (0.33–0.50)`；精准 `Bevel` 倒角 + `Oren-Nayar Diffuse Roughness` + Blender 5.2 `Light Linking` 轮廓光，通常锁定 `Tier 0–1`。
