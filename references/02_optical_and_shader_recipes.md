# 02 · 光学物理常数、着色配方、23 个验证节点组与 2K 扫描指南

## 1. 实测导体光学常数（`pf.conductor(name)`）

裸金属优先使用 `ShaderNodeBsdfMetallic`：`fresnel_type='PHYSICAL_CONDUCTOR'` 直接填入 `IOR=eta`、`Extinction=k`；或 `fresnel_type='F82'` 填入 `Base Color=linear_f0`、`Edge Tint=edge_tint`。

| 金属 | `pf.conductor()` 别名 | `linear_f0` (R, G, B) | `edge_tint` (82°) | 典型工艺 Roughness |
|---|---|---|---|---|
| 钛 Titanium | `Ti` / `titanium` | `(0.619, 0.579, 0.543)` | `(0.854, 0.840, 0.824)` | 拉丝 `0.18–0.28` / 喷砂 `0.30–0.38` |
| 不锈钢/铁 | `Fe` / `steel` | `(0.530, 0.513, 0.494)` | `(0.806, 0.799, 0.788)` | 镜抛 `0.06–0.12` / 拉丝 `0.18–0.26` |
| 铝 Aluminum | `Al` / `aluminum` | `(0.907, 0.916, 0.922)` | `(0.946, 0.953, 0.961)` | CNC `0.12–0.22` / 喷砂 `0.28–0.36` |
| 铬 Chrome | `Cr` / `chrome` | `(0.550, 0.556, 0.554)` | `(0.818, 0.821, 0.822)` | 电镀镜面 `0.03–0.08` |
| 黄金 Gold | `Au` / `gold` | `(1.000, 0.728, 0.365)` | `(0.996, 0.892, 0.713)` | 18K 抛光 `0.04–0.10` / 拉丝 `0.18–0.25` |
| 紫铜 / 黄铜 / 青铜 | `Cu` / `brass` / `bronze` | 见 `pf.conductor(...)` | 自动精确计算 | 机械/建筑五金 `0.10–0.36` |
| 铂金 / 银 / 镍 / 锌 | `Pt` / `Ag` / `Ni` / `Zn` | 见 `pf.conductor(...)` | 自动精确计算 | 珠宝/电镀/精密五金 |

---

## 2. 介质真实底色、清漆解耦、光学 AR 与 2K 扫描分工

- **真实黑色介质（AgX 安全，不再人为抬灰！）**：
  - 光学消光内腔/镜头瞳孔：`0.001–0.003`（`Roughness 0.92, Specular 0.04`）
  - 熄屏 OLED 玻璃底层：`0.003–0.005`
  - **相机荔枝压纹黑饰皮（Vulcanite）**：`0.003–0.015`（`Roughness 0.42–0.50, Specular 0.34–0.38`，优先 `NG_LeatherGrain_Embossed` 浅浮雕 `0.08–0.14 mm`！）
  - 硫化炭黑轮胎橡胶：`0.012–0.014`（`Roughness 0.64, Specular 0.22`，用 `NG_VulcanizedRubber` 防浅灰地板反光洗白胎壁！）
  - 深色哑光注塑 ABS：`0.022–0.038`；普通介质上限 `0.85`。
- **何时用真实 2K CC0 扫描（`pf.fetch_scan()`）vs 何时用程序节点组**：
  - **优先 `pf.fetch_scan(query, resolution="2k")`**（Poly Haven 实拍摄影测量图 + 真实 `tile_size_m`）：旧化漆锈/斑驳金属、真皮、针织布料、天然实木、天然大理石/洞石、灰泥/石灰墙面与毛圈/羊毛织物。**切勿仅靠光滑程序噪声 + 斜线划痕硬凑旧漆锈或皮革！** 调色用 `HueSaturation`/`RGBCurve`，禁平色 `MULTIPLY` 洗掉局部对比。
  - **单槽多件先分岛**：给单材质槽机械/灯具（如 `Lantern_Metal_Body`、`Lamp_Metal`）上材前先按连通拓扑岛分离提手丝架、防护笼、黄铜旋钮、紧固件等裸金属零件，避免整机单色化。
  - **皮革三档精细选型（v2.1.0 全面解耦升级）**：
    1. **软粒全粒面真皮（小牛皮 / Togo 包 / 休闲鞋 / 沙发）**：优先 `pf.fetch_scan()` 或 **`NG_LeatherGrain_Soft`**（已弃用孤立疙瘩 `SMOOTH_F1`！改用尺度耦合扭曲连续咬合 `DISTANCE_TO_EDGE` 柔沟槽 + 宽柔鼓枕 `POWER(0.48)` + **色/粗/法线解耦**，浅中浮雕 **`0.10–0.18 mm`**，默认 `0.14 mm`）。
    2. **工业压纹革（相机饰皮 Vulcanite / 音响包覆 / 方向盘 / 仪表台）**：优先 **`NG_LeatherGrain_Embossed`**（`pf.quick_material("vulcanite")` / `"leather_embossed"`）：尺度耦合零均值反比例坐标扭曲 + `Voronoi(DISTANCE_TO_EDGE)` 经 `SMOOTHERSTEP(0..0.36)` + `POWER(0.65)` 倒圆，连贯微沟槽 + 饱满颗粒 + 浅浮雕 **`0.08–0.14 mm`**（默认 `0.11 mm`）。**只禁未扭曲/未倒圆的生硬多边形，绝不禁止正确扭曲+倒圆的 `DISTANCE_TO_EDGE`！**
    3. **窄皮带 / 相机肩带 / 表带 / 植鞣马具革 / 纳帕光面皮**：优先 `pf.fetch_scan()` 或 **`NG_LeatherGrain_Smooth`**（`pf.quick_material("strap_leather")` / `"saddle_leather"` / `"bridle"` / `"leather_smooth"`）：高密细咬合皮纹（`Scale=1350`, `0.74 mm` 细粒占 `0.55`）+ 毛囊微孔（`3.5×`, `0.28`）+ 柔和折痕起伏（`0.17`）+ 油蜡 Pull-up 与微清漆（`Coat=0.10, R=0.34`），精致浮雕 **`0.075 mm`**（`Str=0.48`，范围 `0.05–0.09 mm`），200–300% 放大仍清晰锐利且按部件宽度配尺度（窄带横向须容纳 `>= 10` 颗粒！）。
  - **优先专用几何/物理节点组（`pf.nodegroup()`）**：3K 亮光碳纤维（`NG_CarbonWeave_Clearcoat`）、三档皮革（`NG_LeatherGrain_Embossed` / `NG_LeatherGrain_Soft` / `NG_LeatherGrain_Smooth`）、工业声学音箱网（`NG_AcousticMesh`）、顺逆毛丝绒（`NG_CrushedVelvet` / `pf.quick_material("velvet")`）、均匀喷砂金属（`NG_BeadBlastedMetal`）、光学 AR 镜头（`NG_OpticalLens_AR`）、半透玛瑙体散射（`NG_TranslucentAgate`）、6 波段色散钻石（`NG_Dispersion_Glass_RGB`）、硫化炭黑轮胎（`NG_VulcanizedRubber`）。
- **清漆平整法则**：碳纤维/汽车漆/钢琴漆 `Coat Weight=1.0`, `Coat IOR=1.54`, `Coat Roughness=0.015–0.045`，**`Coat Normal` 严格保持断开（或纯 `Bevel Normal`）**，底层编织法线只连 `Base Normal`！
- **光学 AR 镀膜避坑**：单层 MgF₂ `104–124 nm @ IOR 1.38` 满足 `4*n*d ≈ 574–684 nm`，会抵消绿光导致表镜/镜头泛出刺眼**粉红色**！镜头与蓝宝石表镜优先直接用 **`NG_OpticalLens_AR`**（可控翠绿/冷蓝微弱镀膜反射）+ `pf.exclude_lens_glare(lens_objs)`；若必须用 `Thin Film`，请选绿膜 `85–95 nm` 或冷蓝 `125–138 nm`（严格避开 `4*n*d ∈ [560, 640] nm`）。
- **表盘与精密丝印图形**：用 `pf.make_dial_texture("dial.png", ...)` 生成 2048px 放射底盘 sRGB 图与配套 `Non-Color` 印字遮罩（将 `1 - mask` 连入 `Metallic`，让白色/金色丝印刻度呈 `Metallic=0.0` 清晰附着在金属放射表盘上）。

---

## 3. 23 个已验证 Blender 5.2.1 节点组（`pf.nodegroup(name)`，零警告）

### 新增 12 个摄影级品类节点组（v2.1.0）
| 节点组 | 核心用途 | 关键物理机制与输入/输出 |
|---|---|---|
| `NG_CarbonWeave_Clearcoat` *(别名 `NG_CarbonWeave`, v2.1.0)* | 3K 2×2 斜纹亮光/半哑碳纤维 | 真实米制 3K 束宽（**`Weave Scale=500` = `2.0 mm` 束宽**，适配 `PBR_AutoUV`/Object 米坐标！）+ 深邃石墨黑底色（`0.008 / 0.032`，防亮银锡纸反光）+ 交替经纬各向异性光泽 + 底层微凹凸（`<=0.06`），**`Coat Normal` 严格断开平整**；输出 `BSDF/Base Color/Base Normal/Twill Mask` |
| `NG_OpticalLens_AR` | 相机/手机多片光学镜组 + 蓝宝石表镜 | 无粉红陷阱的 `BsdfGlass` + 掠射翡翠绿/冷蓝微 AR 镀膜；自带 `Pupil Obsidian BSDF`（`0.002` 消光黑内腔） |
| `NG_TranslucentAgate` | 玛瑙/玉石/半透矿石戒面 | 域扭曲层纹 + 亮面蛋面清漆 + 真 **`VolumeScatter(D=18, Aniso=0.55) + VolumeAbsorption(D=160)`**，输出 `Surface BSDF` 与 `Volume` |
| `NG_AcousticMesh` | 工业音箱编织声学网布 | 精确米制正交经纬交错（`Pitch mm` 默认 `1.4`），双色丝线 + 深孔 `Gap AO Mask`（零波浪亚麻杂乱感！） |
| `NG_BeadBlastedMetal` | 喷砂铸铝/钛镁中框/电动工具金属壳 | `BsdfMetallic(F82)` + 双尺度均匀微珠（`0.20mm` `45µm` `str=0.48` + 细铸砂 `0.8mm` `35µm` `str=0.22`）+ `±0.055` 微粗糙闪烁（**零低频云雾黑斑！**） |
| `NG_LeatherGrain_Soft` *(v2.1.0 重写)* | 软粒面小牛皮 / Togo 包皮 / 沙发与鞋面 | **零孤立 `SMOOTH_F1` 疙瘩！** 尺度耦合扭曲连续咬合 `DISTANCE_TO_EDGE` 宽柔鼓枕（`SMOOTHERSTEP 0..0.44` + `POWER 0.48`）+ 独立宏观皮面油润色/粗噪声解耦（细沟槽仅微暗 `0.90`、粗糙差仅 `±0.035`），默认 `Scale=680, Dist 0.14mm, R=0.48` |
| `NG_LeatherGrain_Embossed` *(v2.1.0)* | 工业压纹革（相机饰皮 Vulcanite / 音响 / 方向盘 / 电子外壳） | 尺度耦合扭曲（`Noise Scale=0.12×Grain`, `Amp=Warp/Grain`）+ `DISTANCE_TO_EDGE` 经 `SMOOTHERSTEP(0..0.36)` + `POWER(0.65)` 圆润颗粒与连贯微沟槽 + `7.5×` 微毛孔，浅浮雕 **`0.11 mm`**（`0.08–0.14 mm`）+ `R=0.44`（脊 `0.38` / 谷 `0.54`）；支持 `pf.quick_material("vulcanite")` / `"leather_embossed"` |
| `NG_LeatherGrain_Smooth` *(v2.1.0 新增)* | 窄皮带 / 相机肩带 / 表带 / 植鞣马具革 / 纳帕光面皮 | 高密细咬合微粒（`Scale=1350`, `0.55`）+ 毛囊微孔（`4725`, `0.28`）+ 柔拉伸折痕起伏（`0.17`）合成清晰 **`0.075 mm`**（`Str=0.48`）微浮雕 + 解耦油蜡 Pull-up 色/粗（沟槽微差 `±0.03`）+ 温润微蜡感 `Coat(0.10 / R=0.34)`；支持 `pf.quick_material("strap_leather"/"saddle_leather"/"bridle"/"leather_smooth")` |
| `NG_VulcanizedRubber` | 轮胎橡胶 / 工业防滑 TPE 握把 | 深炭黑 `0.012` + 紧控镜面 `Spec 0.22`（防地板洗白胎壁）+ `R 0.64` + 沟槽 AO + `180µm` `str=0.35` 硫化微麻面 |
| `NG_NaturalMarble_Stratified` | 无扫描时的层状天然大理石 | 两级地质域扭曲 + 羽状脉络簇（**零 Voronoi 多边形！**），强净白/深脉对比 |
| `NG_KilnCeramic_Speckled` | 窑变粗陶 / 备前烧 / 铁点釉陶 | 3D 各向同性离散双尺度铁矿圆点（零斜拉脏条纹！）+ 底部素胎到上部釉面的柔和 Z 过渡 |
| `NG_CrushedVelvet` *(v2.1.0)* | 顺逆毛丝绒沙发 / 绒布软包 / 奢品绒盒 | 宏/中双尺度刷绒云团（`Nap Scale=3.0` + `4.2×`）同步驱动明暗刷痕（`0.76–1.16`）、`Sheen Roughness`（`0.26–0.52`）与 **AO 门控 `Sheen Weight`（`0.60–1.00`，深褶保持浓黑绒影）** + `LayerWeight(0.33)` 克制掠射玫瑰光晕（不洗白坐垫顶面！）+ 超细微纤维绒毛双级凹凸（`0.40mm` + `0.25mm`）+ `Specular=0.05`；支持 `pf.quick_material("velvet")` 1 行建材 |

### 基础 11 个通用物理与控效节点组
| 节点组 | 核心用途 | 关键输入 / 输出 |
|---|---|---|
| `NG_CAD_Curvature_AO_Mask` | CAD 安全 Bevel 法线 + 凹凸 AO 遮罩 | 输入 `Wear Strength`（新品设 `0`）；输出 `Bevel Normal`, `Concave Crevice Mask`, `Convex Wear Mask` |
| `NG_Aniso_Radial_Brushed` | 旋钮/表盘/CNC 轮毂径向与同心拉丝 | 输入 `Radial Axis`（0=X,1=Y,2=Z） |
| `NG_DualNormal_MetalFlakes` | 汽车金属漆/珠光漆双法线微粒 | 输出 `Flake Normal`（仅接底漆 `Normal`） |
| `NG_ThinFilm_Angle_NM` | 视角相关纳米级薄膜干涉厚度（回火钛/油膜） | 输出直接进 `Thin Film Thickness`（真实 nm） |
| `NG_Dispersion_Glass_RGB` | 6 波段柯西色散钻石/水晶玻璃 | `Dispersion Boost=1.0`，配合 `sample_clamp_indirect=28.0` |
| `NG_Parallax_Depth` | 清漆下纵深视差偏移 | 增强透明涂层/玉石层次感 |
| `NG_Triplanar_Normal_Reorient` | 无 UV 物体的重定向三平面法线混合 | 配合 `pbr_nodegroups.wire_triplanar_normal_map()` |
| `NG_AntiTile_NoiseBlend` | 大面积石材/灰泥/混凝土无旋去平铺 | 无方向旋转，双尺度低频混叠 |
| `NG_AntiTile_VoronoiUV` | 随机旋转去平铺 | **仅限非方向碎石/泥土；严禁用于织物/木纹/拉丝/碳纤！** |
| `NG_Surface_Dust_Layer` | 零镜面物理积灰层（顶面+凹缝） | 仅在明确要求旧化/落灰时接入，默认不启用 |
| `NG_Spatial_Hotspot_Mask` | 3D 球/胶囊/局部接触热点门控 | 将局部磨损/抛光/污渍严格限制在物理受力空间 |

---

## 4. 快捷组合与内置 25 张缺陷图索引

- **原生节点 + `pf.apply_factory_micro(mat, part_size_m=...)`**：任意手写 `Principled`/`BsdfMetallic` 1 行补齐 Bevel + 双频 3D 粗糙度呼吸 + 可选 µm 微纹 + 柔和缝隙 AO（零随机假划痕）。
- **1 行快速建材质 `pf.quick_material(name, family, variant, ...)`**：兼容 `automotive_paint`, `precision_metal`, `electronics_backplate`, `optical_glass_liquid`, `diamond_gemstone`, `leather_fabric`, `architecture_mineral_wood`, `subsurface_organic`。
- **内置 25 张 2K Non-Color CC0 微缺陷图（`assets/textures/imperfections/`，由 `assets/manifest.json` 索引）**：包含 `carbon_twill_normal`, `carbon_twill_mask`, `brushed_linear`, `perlage_rotation`, `fabric_weave_height`, `fabric_weave_normal`, `fabric_pilling_fuzz`, `leather_pores`, `scratch_leather_creases`, `wood_grain_pores`, `micro_scratches`, `fingerprints_smudges`, `edge_wear_grunge`, `dust_speckle` 等，通过 `pbr_core.resolve_imperfection_texture(slot)` 获取（**严禁将划痕图无门控接入新品！**）。
