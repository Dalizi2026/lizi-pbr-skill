# 01 · Blender 5.2.1 Cycles API、12 套解耦影棚与 21 项 Anti-CG 自检

## 1. Blender 5.2.1 LTS 硬性 API 规范（零 `DeprecationWarning`）

1. **禁止 `.use_nodes`**：`Material`、`World`、`Light` 在 5.x 新建时已自带 `node_tree`，访问 `.use_nodes` 会抛出 `DeprecationWarning`（6.0 移除）。直接操作 `mat.node_tree` / `world.node_tree` / `light.node_tree`。
2. **移除与失效节点**：
   - `ShaderNodeBsdfGlossy` 已移除 -> 改用 `ShaderNodeBsdfMetallic`（金属）或 `ShaderNodeBsdfAnisotropic`（各向异性镜面）。
   - `ShaderNodeMixRGB` 已移除 -> 改用 `ShaderNodeMix`（`data_type='RGBA'`）并通过 `pbr_core.add_mix()` / `mix_sockets()` 连接。
   - `ShaderNodeShaderToRGB` 在 Cycles 中静默输出纯白 -> 严禁使用。
3. **`ShaderNodeTexSky` 5.2.1 破坏性变更**：
   - `'NISHITA'` 已从 `sky_type` 移除！合法枚举仅为 `('SINGLE_SCATTERING', 'MULTIPLE_SCATTERING', 'PREETHAM', 'HOSEK_WILKIE')`。
   - `dust_density` 已重命名为 **`aerosol_density`**。物理日光请用 `sky_type = 'MULTIPLE_SCATTERING'` 或直接调 `pf.studio("arch_daylight")`。
4. **重名插槽必须按 `.identifier` 访问**：`ShaderNodeMix`（`Factor_Float` / `A_Color` / `B_Color` / `Result_Color`）、`ShaderNodeMath`（`Value` / `Value_001`）、`ShaderNodeMixShader`（`Shader` / `Shader_001`）均须用 `pbr_core.sock_by_id()`。切记 5.2.1 新建 `ShaderNodeMix` 的 `Factor_Float` 默认为 `1.0`！
5. **Cycles Light Linking（5.2.1 实测 API）**：
   - `CollectionObject` 无 `.name` / `.object` 属性，须通过 `zip(ll_col.objects, ll_col.collection_objects)` 索引。镜头防眩直接用 `pf.exclude_lens_glare(lens_objects)`，自定义定向隔离用 `pf.link_light_targets(...)`。
6. **Bump 与法线安全**：`Distance` 须用米制微尺度（`0.00001–0.001 m`）；`Filter Width` 设 `0.08–0.15`；凹痕（划痕/导管/接缝）设 `invert=True`；严禁 `TexImage(projection='BOX')` 直连切线空间 `NormalMap`（应走 `PBR_AutoUV` `FLAT` 或 `wire_triplanar_normal_map()`）。

---

## 2. Cycles 光追弹射层级、默认采样与 `AgX` 色管

| `optical_tier` | `max` | `diffuse` | `glossy` | `transmission` | `volume` | `blur_glossy` / 钳制 | 适用场景 |
|---|---:|---:|---:|---:|---:|---|---|
| `standard` | 12 | 4 | 8 | 12 | 2 | `blur_glossy=0.25`, `clamp_indirect=10.0` | 常规金属/塑料/木石/织物（默认 `112 spp`） |
| `optics_glass` | 16 | 6 | 12 | 16 | 4 | `blur_glossy=0.25`, `clamp_indirect=10.0` | 玻璃瓶、相机镜头、酒液、半透护肤罐 |
| `diamond_caustics` | 24 | 6 | 14 | 24 | 4 | `blur_glossy=0.05`, **`clamp_indirect=28.0`** | 钻石色散、宝石焦散（抑制 6 波段彩噪火flies） |

- **采样策略**：`pf.studio(...)` 默认 `samples=112`（确保细指针、拉丝与微纹在 OIDN 降噪后保持锐利）；快速试拍传 `preview=True` 自动降为 `48 spp`。
- **单卡渲染互斥**：批渲染或预览请使用 `pf.render_preview()` 或 `pbr_core.GpuCyclesMutex`。

---

## 3. 12 套解耦摄影影棚（`pf.studio(rig=...)`）与地面肌理预设

所有面光均采用 Blender 5.2.1 实测精确立体角公式：`cone_factor = max(0.025, 1.0 - cos(spread/2))`, `energy = gain * 2 * pi * dist^2 * cone_factor`，根治宽辅光功率膨胀问题，确保全部核心影棚真实 **Key:Fill 瓦特比 `>= 4.0:1`、辐照度比 `>= 5.5:1`**，且漫射补光严格 `visible_glossy=False`、轮廓丝带光严格 `visible_diffuse=False`！微距紧构图阈值提升至 `radius < 0.12 m`（含带表带腕表，85 mm 镜头自动占画幅 65–78%）。

地面支持 4 套多尺度程序肌理（`surface="clean_paper" | "warm_limestone" | "mineral_plaster" | "dark_slate"`）：

| `rig` | 核心布光与负补光结构 | 默认台面/背墙与场景定位 | 默认 HDRI |
|---|---|---|---|
| `neutral_commercial` *(默认首选)* | **5500K 中性解耦商业棚**：`0.18×` 低底光 + 漫射主辅（`4.5:1`, `visG=False`）+ 3 盏纯镜面 V 渐变丝带（`visD=False`, 排除地面）+ **2 块哑黑负补光旗（`0.005`）** | `dark_slate`（深缎面环氧板岩 `0.013, R=0.28, Spec=0.22` + 柔和径向暗角，强接触反射与落影）；零橙色偏，通吃相机/手机/腕表/汽车/金属硬件 | `neutral_softbox` |
| `editorial_bright` | **重建明调窗光棚**：`0.20×` 克制底光 + 定向窗主光 vs 漫射冷天光（`4.4:1`, `visG=False`）+ 2 盏轻镜面丝带（`visD=False`）+ **2 块必配哑黑负补光旗（`0.006`）** | `warm_limestone`（暖灰洞石 `0.32`, `180 µm` 颗粒，可切 `clean_paper`/`dark_slate`）；护金/银/黑件深暗反差 | `soft_wrap` |
| `wabi_mineral` *(新增)* | **侘寂自然侧窗棚**：`0.15×` 低底光 + 54° 侧窗主光 vs 漫射影部辅光（`4.2:1`, `visG=False`）+ **2 块哑黑负补光旗（`0.005`）** | `mineral_plaster`（暗调灰泥 `0.12`, `220 µm` 粗砂）+ 相机可见肌理矿墙 `Calib_Wabi_BackdropWall`；专攻陶瓷/木器/手工艺 | `soft_wrap` |
| `cold_warm_contour` | **修复冷暖 11 灯暗室**：`0.095×` 底光 + `>=5:1` Key/Falloff + **9 盏冷蓝/暖铜轮廓条全部锁定 `visible_diffuse=False`**（仅勾光泽轮廓，绝不染黄黑机/轮胎！）+ 2 块黑旗 | 绒黑暗台（`0.017, Spec=0.06`）+ Light Linking 排除全部 9 盏轮廓灯 | `high_contrast_strip` |
| `textile_raking` | **修复真掠射织物棚**：`0.18×` 底光 + 34° 掠射主光 vs 漫射冷辅（`4.4:1`, `visG=False`）+ 纯镜面背绒/高掠条 + **2 块哑黑负补光旗（`0.006`）** | 暖石台（`0.18`, 可传 `studio_mood="luxury_dark"`） | `soft_wrap` |
| `beverage_backlit` | **暖/冷双氛围背光玻璃棚**：`mood="warm"`（默认暖琥珀轮廓+暖背光屏+相机暖暗晕）或 `mood="cool"`（冰蓝冷冽）+ 无镜面标签补光 + 前黑消光旗，`blur_glossy=0.25` | 暗台 + 透射背光屏（专攻威士忌/香水/玻璃瓶） | `commercial_beauty` |
| `arch_interior` | **柔光实景室内角棚（v2.1.0）**：开放侧窗光 + 漫射天光（`visG=False`）+ **距主体 `~2.3×` 景深的柔光摄影后房间**（暖白灰泥后墙 `0.45`、落地阳光柔光纱帘窗 `SheerCurtainWindow`、柔和暖灰褐壁柱 `CornerPilaster` `0.26`、暖橡木后地板 `RearFloor`，零生硬黑条/蒙德里安色块！） | `add_cyclorama=False`；`Hero34` 室内 32 mm 象限机位，检测到镜面物体时自动开启柔和景深 `f/4.5`（主体锐利、远景镜中房柔焦自然） | 物理天空 + 柔光纱帘背墙 |
| `jewelry_caustics` | 2 盏 28–32° 聚光火彩灯 + V 渐变柔辅 + 2 块哑黑负补光旗；`blur_glossy=0.05`, **`sample_clamp_indirect=28.0`** | 细砂绒石台（`0.034 / R=0.42`），保留火彩焦散 | `high_contrast_strip` |
| `metal_darkroom` / `luxury_dark` | V 渐变镜面丝带（`visD=False`）+ 负补光黑旗 + 绒黑无眩光台面 | 深色金属与高端深车漆展示 | `high_contrast_strip` |
| `arch_daylight` / `neutral` | `MULTIPLE_SCATTERING` 物理日光室外棚（`add_cyclorama=False`）/ Rec.709 去色校色棚 | 建筑外立面 / 固有色校色 | 物理天空 / `neutral_softbox` |

- **情境背墙按需扫描（严禁在通用影棚硬编码水泥墙）**：独立商业单品（腕表、相机、球鞋、汽车）保持干净影棚置景；当主体本身自带真实建筑/安装语境（如壁灯背墙、玄关镜框墙、台面器物静物）时，用 `pf.fetch_scan()` 拉取与主体匹配的 2K 真实扫描贴附于该背景面，替代平滑程序板。
- **1 行镜头防眩隔离**：`pf.exclude_lens_glare(["Lens_Glass"])` 自动为场景所有非星芒灯光添加 per-light Light Linking `EXCLUDE`（完整保留原地面排除设置），仅留 `GlassCatch`/`LensCatch` 制造 1 点 crisp 高光，让相机/手机镜组呈 85%+ 深邃黑曜石。
- **反射探针与精准补/遮光卡**：`prb = pf.probe_reflection(u, v)` + `pf.place_reflection_card(prb, mode="shade"|"strip"|"lens")`。

---

## 4. 三级 UV 策略（`pf.fix_uv()`）

| 情况 | 策略 | 说明 |
|---|---|---|
| 方向纹（碳纤/织物/木纹/拉丝）或 UV 拉伸 `p90 > 2.5` | `pf.fix_uv(mode="auto", uv_layer="PBR_AutoUV")` | 写入独立 `PBR_AutoUV`（`1.0 UV = 1.0 m`），**永不覆盖原 `UVMap`**；自动跳过高面数/已平滑/已有修饰器网格防破面 |
| 圆柱/回转体（音箱织网/瓶身标签/镜头环） | `pf.fix_uv(obj, mode="cylinder", axis="Z")` | 连续柱面展开，消除接缝错位（亦兼容别名 `"cylindrical"`） |
| 无方向纯体块（铸铝/塑料/磨砂玻璃/石材） | Object 3D 坐标 + `BOX` 投影（非切线法线） | 零 UV 接缝；如需切线法线图则切 `PBR_AutoUV` |

---

## 5. 21 项 Anti-CG 与 5.2.1 静态 Lint 码（`pf.lint()`）

- **ERROR（必须归零后才能出图）**：`BANNED_SHADER_TO_RGB`、`REMOVED_BSDF_GLOSSY`、`REMOVED_MIX_RGB`、**`CARBON_COAT_NORMAL_BUMPED`**（碳纤清漆将编织/贴图/粗糙 Bump 连入 `Coat Normal`）、`SCRATCH_TO_METALLIC_BYPASS`、`DIRECTIONAL_VORONOI_ANTITILE_BANNED`、`BOX_TO_TANGENT_NORMAL`、`MISSING_IMAGE_FILE`、`DATA_IMAGE_WRONG_COLORSPACE`、`WEAR_BREAKUP_UV_SEAM_RISK`、`IMPLAUSIBLE_BUMP_DISTANCE`、`DIELECTRIC_ALBEDO_OUT_OF_BOUNDS`（仅上限 `> 0.855`；下限放开至 `0.0005` 以合法支持 `0.001` 光学黑瞳与 `0.015` 炭黑轮胎！）、`THIN_FILM_UNIT_TRAP`、`MISSING_NODE_TREE`。
- **WARN（人工核查）**：**`VORONOI_SHARP_EDGE_ORGANIC`**（大理石/石材任何 `DISTANCE_TO_EDGE` 或未扭曲 `F1`；皮革**仅在未做坐标扭曲或未经 `MapRange/ColorRamp/Power` 倒圆直连 Bump/BSDF 时触发**——三档皮革节点组及同结构原生压纹革均 `0E/0W` 放行！）、**`LEATHER_BUMP_ASPECT_EXCESSIVE`**（物理高宽比 `(Bump_Dist_mm * 0.001) * Grain_Scale > 0.16`，即浮雕深超颗粒距 16% 时预警，全尺度防泡棉/孤立疙瘩）、**`LEATHER_GRAIN_TOO_COARSE_FOR_PART`**（窄皮带/相机肩带/表带等宽度 `< 45mm` 的部件横向容纳颗粒 `< 10` 个时预警，推荐 `NG_LeatherGrain_Smooth` `Scale 1400–2400` / `0.03–0.07mm` 或 2K 真扫描）、**`OPTICAL_THINFILM_MAGENTA_TRAP`**（透明玻璃 `4 * tfIOR * thickness_nm` 落入 `560–640 nm` 绿消光粉红区）、`DIELECTRIC_ALBEDO_ZERO`（仅当 `max(rgb) < 0.0005` 纯死零时提醒）、`OPTICAL_GLASS_TOO_ROUGH`（`>0.03` 发雾）、`HAZY_CLEARCOAT_SUSPECT`、`UNMASKED_SCRATCH_TEXTURE`、`DARK_ABS_BUMP_TOO_COARSE`、`DARK_ABS_ALBEDO_WASHED_OUT`、`WOOD_PROCEDURAL_WAVE_CARTOON`、`CERAMIC_UNWARPED_VORONOI_POLKADOTS`、`DIAMOND_DISPERSION_BOOST_HIGH`、`UNLINKED_MIX_FACTOR_ONE`。
- **INFO（非阻断提示，`rep["info"]`）**：`PARTIAL_METALLIC_NONPHYSICAL`（仅对无清漆、未命名标记的 `0.25–0.75` 半金属轻提醒，不再误拦黑烤漆/阳极铝/表盘丝印）。
