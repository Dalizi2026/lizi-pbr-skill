# Blender 5.2.1 LTS Cycles PBR 节点 API 速查、3-Tier UV 矩阵与避坑红线

> **验证基线**：Blender `5.2.1 LTS` (`bpy.app.version >= (5, 2, 0)`) + Cycles (`OPTIX` / `CUDA` / `CPU`)。所有节点类名、`socket.identifier`、默认值、纯 `bmesh` 自动米制 UV 与自动化 Lint 守卫均经无头实机探测验证（`warnings.simplefilter('error', DeprecationWarning)` 零告警）。

---

## 1. Blender 5.2.1 LTS 十大 API 与渲染避坑红线（零容忍）

| # | 避坑红线 | 错误写法 / 静默故障现象 | Blender 5.2.1 LTS 正确工程写法 |
|---|---|---|---|
| **1** | **严禁访问 `.use_nodes`** | 对 Material/World/Light 读写 `mat.use_nodes` / `world.use_nodes` / `light.use_nodes` 触发 `DeprecationWarning`（Blender 6.0 将移除） | `bpy.data.materials.new()`、`worlds.new()`、`lights.new()` 在 5.2+ 默认自带 `node_tree`，直接读写 `.node_tree` |
| **2** | **严禁 `ShaderNodeBsdfGlossy`** | `bpy.types.ShaderNodeBsdfGlossy` 在 5.2.1 已移除，创建直接抛出 `RuntimeError` | 用 **`ShaderNodeBsdfAnisotropic`**（`Anisotropy = 0.0` 即纯各向同性 Glossy）或物理导体 **`ShaderNodeBsdfMetallic`** |
| **3** | **严禁 `ShaderNodeShaderToRGB`** | 在 Cycles 中**不报错，但静默输出纯白 `[1.0, 1.0, 1.0, 1.0]`**，彻底毁掉遮罩与着色 | 严禁将 BSDF 转回 RGB；所有遮罩、混合与 Remap 必须在 BSDF 上游标量/颜色/向量空间完成 |
| **4** | **Box 投影直连切线法线陷阱** | `TexImage(projection='BOX') → ShaderNodeNormalMap(space='TANGENT')` 在无 UV CAD 网格上会使 `+Z` 法线坍缩至 `Z=0.0`（黑块垃圾着色）；有 UV 网格亦破坏方向对称性 | `TexImage(projection='BOX')` **仅允许用于 `Albedo` / `Roughness` / `Height → ShaderNodeBump`**；切线法线必须走 **(a) 干净 UV (`TexCoord.UV` / `PBR_AutoUV → NormalMap`)**、**(b) `NG_Triplanar_Normal_Reorient`** 或 **(c) `Height(BOX) → Bump`** |
| **5** | **`Thin Film Thickness` 纳米单位陷阱** | Blender 5.2 `Thin Film Thickness` 单位为**原始纳米 (`nm`, `soft_max=10000`)**；将 `ValToRGB` `[0..1]` 直连会导致 `0–1 nm`（完全零干涉！） | 提取纯净标量（`SeparateXYZ.Z` 或 `LayerWeight.Facing`）后经 **`ShaderNodeMapRange`** / **`NG_ThinFilm_Angle_NM`** 映射至物理纳米区间（蓝宝石/镜头 AR `102–118 nm`、阳极钛 `25–250 nm`、炫彩 `150–550 nm`） |
| **6** | **重名 Socket `identifier` 与节点组零向量法线陷阱** | `node.inputs["A"]` 在 `ShaderNodeMix(RGBA)` 上静默命中禁用的 `A_Float`，且 **`Factor_Float` 默认=`1.0`**！未连线 `NodeGroupInput` Vector `Normal` 默认 `(0,0,0)` 会毁掉 `Bevel`/`Fresnel`/`LayerWeight` | 统一用 `sock_by_id(node.inputs, "A_Color")` 按 `identifier` 绑定并显式设 `Factor_Float`；节点组内可选 `Normal` 必经 `LENGTH(Normal) > 0.001 ? Normal : Geometry.Normal` 守卫 |
| **7** | **Python 线性色彩与 HDR 灰阶亮度陷阱** | Python 写入 `default_value = (r, g, b, 1.0)` 按 **Scene Linear** 解释；对 HDRI 用 `HueSaturation(Sat=0)` 会按 HSV `max(R,G,B)` 抬高暖光源亮度 | 颜色写入前强制执行 IEC 61966-2-1 `srgb_to_linear()`；零色偏灰阶 HDRI 必用 **`ShaderNodeRGBToBW`** 算精确 Rec.709 亮度 |
| **8** | **`ShaderNodeBump` 5.2 新增 `Filter Width` 与米制 `Distance`** | 5.2 在 `Bump` 第 2 号槽插入 `Filter Width`（默认 `0.1`），`Height` 移至 idx 3、`Normal` 移至 idx 4；且 `Distance` 为**真实米制高度**（默认 `0.001 m` = 1 mm） | 按 ID 绑定 `Height`/`Normal`；遵循**尺度感知微凹凸律**（暗哑 ABS 蚀纹 `8–18 µm`、`<15 cm` 精密笔/表壳喷砂 `<= 10 µm` / 钢琴漆橘皮 `<= 4 µm`），保持 `mat.cycles.use_bump_map_correction = True` |
| **9** | **`ShaderNodeRaycast` 必须加自相交偏移** | 5.2 新增 `ShaderNodeRaycast` 若 `Position` 悬空或直连 `Geometry.Position`，约 25% 射线命中自身产生噪点 | 强制喂入 `Position = Geometry.Position + Direction * 0.001`（0.5–1 mm 偏置）获得 100% 干净 `Hit Distance` |
| **10** | **贴图色彩空间、GLOSS 反转、置换 API 与方向性防平铺禁令** | 数据图漏设 `Non-Color` 致粗糙度/法线/旋转畸变；`GLOSS` 未反转入 `Roughness`；在织物/实木上误挂 `NG_AntiTile_VoronoiUV` 撕裂出方块拼布 | • 仅 `Base Color`/`Emission` 设 `'sRGB'`；其余数据/法线/旋转图锁 **`'Non-Color'`**；HDRI 锁 `'Linear Rec.709'`；`GLOSS` 反转入 `Roughness`；电介质删空 `Metallic`。<br>• 置换用 **`mat.displacement_method`**，`ShaderNodeDisplacement` 锁 **`Midlevel = 0.5`**。<br>• **严禁在方向性织物/实木/碳纤/拉丝金属上使用 `NG_AntiTile_VoronoiUV`！** |

---

## 2. 色彩管理、Cycles 光线反弹、3-Tier UV 矩阵与商业校准棚基线

### 2.1 Blender 5.2.1 色彩管理验证项
- **Display Devices**：`sRGB`（默认）、`Display P3`、`Rec.1886`、`Rec.2020`、`Rec.2100-PQ`、`Rec.2100-HLG`。
- **View Transforms**：**`AgX`（本 Skill 默认）**、`ACES 2.0`、`ACES 1.3`、`Khronos PBR Neutral`、`Filmic`、`Standard`、`False Color`、`Raw`。
- **AgX Looks**：`AgX - Base Contrast`（Lookdev 校准默认）、`AgX - Punchy`、`AgX - Medium High Contrast`、`AgX - High Contrast`、`AgX - Low Contrast`、`AgX - Greyscale`、`None`。
- **Image `colorspace_settings.name`**：`'sRGB'`、`'Non-Color'`、`'Linear Rec.709'`、`'scene_linear'`、`'ACEScg'`、`'Display P3'`。

### 2.2 Cycles 光线反弹与降噪基线（按材质复杂度分层）

| 场景类别 | `max_bounces` | `diffuse` | `glossy` | `transmission` | `volume` | `transparent_max` | `sample_clamp_indirect` | 降噪与说明 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| **常规不透明产品（金属/塑胶/皮革）** | `12` | `4` | `8` | `12` | `2` | `12` | `10.0` | `OPENIMAGEDENOISE` + `RGB_ALBEDO_NORMAL` + `use_light_tree=True` |
| **液体瓶体 / SSS 玉石 / 哑光透明件（`optics_glass`）** | `16` | `6` | `12` | `16` | `4` | `16` | `10.0` | **必须 `volume >= 2`（默认 `4`）**；`beverage_backlit` 自动升级本档 |
| **多片光学镜头 / 车灯总成** | `24` | `8` | `12–16` | `16–24` | `2–4` | `16` | `10.0–50.0` | 防止嵌套镜片与反光碗内部光线提前终止发黑 |
| **钻石 / 棱镜彩虹色散与火彩（`jewelry_caustics`）** | `24` | `6–8` | `12–16` | `16–24` | `4` | `16` | **`0.0`**（不截断） | 开启 `caustics_reflective=True`、`caustics_refractive=True`，锁 **`blur_glossy = 0.05`** + 2 盏 `0.032–0.06 m` 针尖盘灯 + `Roughness=0.42` 丝缎暗台面 |

> **Cycles `Shadow Caustics (MNEE)` vs 6 波段物理 Cauchy 色散/钻石火彩分轨铁律（v1.3）**：
> - **单色平滑折射焦散（酒瓶/水杯）**：关闭 `Is Shadow Ray` 阴影旁路，开启 MNEE（`is_caustics_caster` / `is_caustics_receiver` / `is_caustics_light`）。
> - **6 波段物理 Cauchy `ShaderNodeBsdfGlass` 色散钻石 / 棱镜火彩**：MNEE 不支持多路 `AddShader` 色散！必须启用 **`studio_rig="jewelry_caustics"`**（或 `enable_caustics=True`）走纯 Path Tracing（`blur_glossy=0.05`, `sample_clamp_indirect=0.0`, `Fast Shadow Bypass=0.0`），让每条波长独立全内反射并在丝缎台面实机投影璀璨白光+光谱焦散！

### 2.3 Phase 0 网格着色卫生、CAD 保护与商业校准棚（`studio_rig`）
- **Phase 0 空间遥测与几何/着色自动检测**（`pbr_scene_audit.py`）：
  1. 输出每对象 `bbox_min` / `bbox_max` / `bbox_center` / `dims`、`adjacent_parts`（`gap_m`, `contact_center`）及多槽分槽 `poly_count` / `bbox_center` / `avg_normal` 与 `EMPTY_MATERIAL_SLOT_ZERO_POLYGONS`；
  2. `EXTREME_DIMENSIONS_MM_SUSPECT`（基于 `combined_bounds_m` 拦截 `>10.0 m` 或 `<0.001 m`）；
  3. **`CAD_DISTORTED_UV_SUSPECT`**（v1.2 收紧至 **`uv_stretch_p90 > 3.5`**，与 `NO_UV_MAP` 一并路由至下节 3-Tier UV 矩阵）；
  4. `FLAT_SHADED_CURVED_SURFACE`（跳过 `<300` 面平刻面宝石）、`UNBEVELED_SHARP_EDGES`、`SMOOTH_SHADING_PILLOW_RISK` 与高密 NURBS 保护 `CAD_CUSTOM_NORMALS_DETECTED`（普通硬表面调 `pbr_core.apply_lookdev_shading_hygiene(...)`）。
- **HDRI 软肩防爆炸与 5 大 `studio_rig` 模式（Skill `v1.3`）**（`pbr_calib_studio.py`）：
  - HDRI 对比度采用**仅压暗阴影（`L < 1.0`）+ 高光软肩压缩（`>12.0` 渐近封顶 `<30.0`）**，严禁无界 `ShaderNodeGamma > 1` 冲爆 18-EV 柔光箱；
  - `activate_calib_studio(..., studio_rig="standard"|"metal_darkroom"|"jewelry_caustics"|"textile_raking"|"beverage_backlit", enable_caustics=False)`：
    - `metal_darkroom`：`0.18×` HDRI（`contrast=1.45`）+ 2 盏 V-渐变条形柔光面灯（`ShaderNodeNewGeometry.Parametric → SeparateXYZ → ValToRGB`，零 `.use_nodes`！）+ 顶发丝光带 + 3 块离镜哑黑负补光卡；可选 `enable_caustics=True` 叠加 2 盏针尖焦散灯与非截断路径追踪参数；
    - **`jewelry_caustics`（v1.3 新增）**：自动锁 `max_bounces=24`, `transmission_bounces=16`, `glossy_bounces=12`, `caustics_reflective=True`, `caustics_refractive=True`, `blur_glossy=0.05`, `sample_clamp_indirect=0.0` + 2 盏 `0.032–0.06 m` 针尖盘灯（`28°–32°` 窄光束）+ 柔 V-渐变补光 + 2 块黑旗 + **`Roughness=0.42` 半哑丝缎暗台面**，专攻璀璨白光与真实台面焦散投影；
    - **`textile_raking`（v1.3 抬高升级）**：`0.35×` HDRI（`contrast=1.18`）+ **`34°`（`32°–36°`）抬高掠射主光**（`spread=60°`）+ `1:5` 冷中性阴影补光 + 背面微绒光 + **`45°` 高俯角微轮廓光（`Calib_Textile_HighMicroRim`）**，清晰照亮粗陶瓶肩颈与曲面织物；
    - `beverage_backlit`：`0.16×` HDRI（`contrast=1.35`, 自动 `optics_glass`）+ 瓶后窄幅背光灯箱（`visible_transmission=True`, `visible_camera/glossy=False`）+ 2 盏 `1:9` 竖向勾边条灯 + 瓶前中心离镜哑黑旗。

### 2.4 3-Tier 自动 UV 与投影决策矩阵（Skill `v1.3`）

| 决策层级 | 几何与材质条件 | 执行方案（`pbr_core.py` / `pbr_builders.py`） | 关键保障与硬性禁令 |
|---|---|---|---|
| **Tier 1** | 已有干净 UV（理想 `uv_stretch_p90 < 2.5`，审核上限 `<= 3.5`） | `coord_mode="UV"` → 基础贴图走 `TexCoord.UV` + `NormalMap(space='TANGENT')` | 1:1 尊重手工展 UV；**`ALWAYS_3D_OBJECT_BOX_SLOTS = ("edge_wear_grunge", "impact_chips_dents", "chip_breakup")` 强制保持连续 3D `OBJECT_BOX` 采样，杜绝圆柱 UV 缝一刀切！** |
| **Tier 2A** | 无 UV 或拉伸 `> 3.5:1`，且为**各向同性/无方向纹理 CAD** | `coord_mode="OBJECT_BOX"` + `NG_Triplanar_Normal_Reorient` | 切线法线走三轴白化重定向（绝不直连 `TexImage(BOX) → NormalMap`） |
| **Tier 2B** | 无 UV 或拉伸 `> 3.5:1`，且为**方向性编织布、实木纹、斜纹碳纤或拉丝金属** | **`coord_mode="AUTO_UV_METRIC"`**（别名 `AUTO_UV_CYLINDER` / `AUTO_UV_BOX_PCA` / `AUTO_UV_SMART`，或手动调 `auto_fix_uv_real_world_scale(obj, mode="auto"\|"cylinder"\|"box_pca"\|"smart", uv_layer_name="PBR_AutoUV", axis_override=None)`） | • **100% 无损**：创建独立 `PBR_AutoUV` 层（精确 **`1.0 UV = 1.0 m`**），保留原激活/渲染 UV！<br>• 纯 `bmesh`+`numpy` 无头安全：`cylinder` `+Y` 背面无缝展开、`box_pca` 面积加权 PCA 最长结构轴严格对齐 `U`（木纹顺椅腿/边梁）、`smart` 法线分块米制展开。<br>• **硬性禁令**：方向性材质严禁使用 `NG_AntiTile_VoronoiUV`（触发 `DIRECTIONAL_VORONOI_ANTITILE_BANNED` ERROR）！ |

### 2.5 Phase 5 自动化反 CG Linter 哨兵代码表（`pbr_lint_and_solo.py` v1.3）

| Lint Code | 级别 | 自动检测目标与触发条件 | 修复指引 |
|---|---|---|---|
| `DIRECTIONAL_VORONOI_ANTITILE_BANNED` | **ERROR** | 织物、实木/胶合板、斜纹碳纤或拉丝金属节点树中出现 `NG_AntiTile_VoronoiUV` | 移除 Voronoi 随机旋转格块，改用低频 3D `Noise(Scale=3.0–3.5)` 柔和呼吸感 |
| `WEAR_BREAKUP_UV_SEAM_RISK` *(v1.3)* | **ERROR** | `edge_wear_grunge`、`impact_chips_dents` 或 `chip_breakup` 磨损打散贴图使用了 `projection != 'BOX'`（如 2D `FLAT` UV 采样） | 强制切换至连续 3D `OBJECT_BOX`（`TexCoord.Object` + `projection='BOX'`），消除圆柱/旋转体 UV 接缝直线切口 |
| `WOOD_PROCEDURAL_WAVE_CARTOON` | **WARN** | `wood_hardwood` / 实木材质使用程序化 `ShaderNodeTexWave` 且无实扫 Albedo 图像 | 通过 `polyhaven_texture_id` / `polyhaven_search` 拉取 Poly Haven 实扫木纹（或改用 `cathedral` 多阶程序兜底） |
| `DARK_ABS_BUMP_TOO_COARSE` | **WARN** | 暗色哑光 ABS/塑胶的 `ShaderNodeBump.Distance > 0.00003 m`（`30 µm`，不含掉漆台阶） | 收紧 SPI D1/D2 模蚀纹与刮痕凹凸至 `8–18 µm`（`0.000008–0.000018 m`） |
| `DARK_ABS_ALBEDO_WASHED_OUT` | **WARN** | 暗/黑色 ABS 线性 Albedo `> 0.09`（发灰褪色） | 压回深炭黑线性区间 `0.022–0.038`，并保持漫反射划痕发白 `= 0.0` |
| `CERAMIC_UNWARPED_VORONOI_POLKADOTS` | **WARN** | 陶瓷/粗陶材质将未域扭曲的 `TexVoronoi` 直连进 `ValToRGB` | 在 `Voronoi.Vector` 上游叠加 `TexNoise` 域扭曲并用低频窑灰聚团遮罩门控 |
| `DIAMOND_DISPERSION_BOOST_HIGH` *(v1.3)* | **WARN** | `NG_Dispersion_Glass_RGB` 的 `Dispersion Boost > 1.35`（引发过饱和假红蓝彩边） | 保持真实物理钻石 `Dispersion Boost = 1.0`（`n_d=2.4175`, `V_d=55.3` 6 波段 Cauchy 色散） |

> 注：Linter 对特殊物理黑体自动放行真实低反照率下限：`optical_black_baffle` 放行至 `0.008` linear，`crinkle_enamel` 放行至 `0.014` linear；其余普通电介质仍严守 `[0.020, 0.85]`。

---

## 3. 已验证核心着色器节点与 Socket 精准速查（Blender 5.2.1）

### 3.1 BSDF 与体积节点

| 节点 `bl_idname` | 关键属性与枚举（`*` 为默认） | 核心输入 Socket（`idx: name [id]` 与默认值） | 5.2.1 工程要点 |
|---|---|---|---|
| **`ShaderNodeBsdfPrincipled`** | `distribution`: `MULTI_GGX*`, `GGX`<br>`subsurface_method`: `RANDOM_WALK*`, `BURLEY`, `RANDOM_WALK_SKIN`, `RANDOM_WALK_LEGACY` | `0: Base Color`, `1: Metallic`, `2: Roughness` (`0.5`), `3: IOR` (`1.5`), `4: Alpha` (`1.0`), **`5: Thin Wall` (BOOL, `False`)**, `6: Normal`, `8: Diffuse Roughness` (`0.0`), `9: Subsurface Weight`, `10: Subsurface Radius` `(1,0.2,0.1)`, `11: Subsurface Scale` (`0.005` m), `12: Subsurface IOR`, `13: Subsurface Anisotropy`, `14: Specular IOR Level` (`0.5`), `15: Specular Tint`（导体下即 **F82 Edge Tint**）, `16: Anisotropic`, `17: Anisotropic Rotation`, `18: Tangent`, `19: Transmission Weight`, `20: Coat Weight`, `21: Coat Roughness` (`0.03`), `22: Coat IOR` (`1.5`), `23: Coat Tint`, `24: Coat Normal`, `25: Sheen Weight`, `26: Sheen Roughness` (`0.5`), `27: Sheen Tint`, `28: Emission Color`, `29: Emission Strength`, **`30: Thin Film Thickness` (`0.0` nm)**, **`31: Thin Film IOR` (`1.33`)** | • **`Thin Wall = True`** 实测支持薄壁透射与薄壳 SSS。<br>• `Thin Film` 同时支持电介质与金属。<br>• `Coat Normal` 与 `Normal` 彻底解耦（车漆橘皮/太阳纹、碳纤清漆、AG 微闪核心）。 |
| **`ShaderNodeBsdfMetallic`** | `distribution`: `MULTI_GGX*`, `GGX`, `BECKMANN`<br>`fresnel_type`: `F82*`, `PHYSICAL_CONDUCTOR` | `F82`: `0: Base Color`, `1: Edge Tint`<br>`PHYSICAL_CONDUCTOR`: `2: IOR` (VEC $n_{RGB}$), `3: Extinction` (VEC $k_{RGB}$)<br>共享: `4: Roughness`, `5: Anisotropy`, `6: Rotation`, `7: Normal`, `8: Tangent`, `10: Thin Film Thickness` (nm), `11: Thin Film IOR` | 商业纯金属首选！`PHYSICAL_CONDUCTOR` 可直接填入实测 RGB 复折射率 $(n, k)$，且原生支持金属薄膜干涉。 |
| **`ShaderNodeBsdfGlass`** | `distribution`: `MULTI_GGX*`, `GGX`, `BECKMANN` | `0: Color`, `1: Roughness` (`0.0`), `2: IOR` (`1.5`), `3: Normal`, `5: Thin Film Thickness` (nm), `6: Thin Film IOR` | 原生支持 `Thin Film`（AR 镜头/蓝宝石）与每波长独立 Fresnel + TIR 全内反射（v1.3 **`NG_Dispersion_Glass_RGB` 6 波段物理 Cauchy 钻石棱镜主力节点**）。 |
| **`ShaderNodeBsdfAnisotropic`** | `distribution`: `MULTI_GGX*`, `GGX`, `BECKMANN`, `ASHIKHMIN_SHIRLEY` | `0: Color`, `1: Roughness`, `2: Anisotropy`, `3: Rotation`, `4: Normal`, `5: Tangent` | 替代已移除的 `BsdfGlossy`（`Anisotropy=0`）；金属拉丝与白镜面反射层主力。 |
| **`ShaderNodeBsdfRefraction`** | `distribution`: `BECKMANN*`, `GGX` | `0: Color`, `1: Roughness`, `2: IOR` (`1.45`), `3: Normal` | 单纯折射节点（不含 Fresnel/TIR 内部反射；**钻石色散现改用 6 路 `ShaderNodeBsdfGlass` 实现完整 per-wavelength TIR**）。 |
| **`ShaderNodeBsdfDiffuse`** | — | `0: Color`, `1: Roughness` (`0.0` Oren-Nayar), `2: Normal` | **干粉浮灰层（Layer 3 Dust）强制指定节点**——绝对零镜面高光。 |
| **`ShaderNodeBsdfSheen`** | `distribution`: `MICROFIBER*`, `ASHIKHMIN` | `0: Color`, `1: Roughness` (`0.5`), `2: Normal` | 独立微纤维绒毛/丝绒/浮尘层。 |
| **`ShaderNodeVolumeAbsorption`** / **`VolumeScatter`** / **`VolumeCoefficients`** | `phase`: `HENYEY_GREENSTEIN*`, `FOURNIER_FORAND`, `DRAINE`, `RAYLEIGH`, `MIE` | Absorption: `Color`, `Density`<br>Scatter: `Color`, `Density`, `Anisotropy`<br>Coefficients: `Absorption/Scatter/Emission Coefficients` | 玻璃/液体/宝石/晶质玛瑙 Beer-Lambert 厚薄透色核心。 |
| **`ShaderNodeOutputMaterial`** | `target`: `ALL*`, `EEVEE`, `CYCLES` | `0: Surface`, `1: Volume`, `2: Displacement`, `3: Thickness` | `Displacement` 与 `mat.displacement_method` 联动生效。 |

### 3.2 几何探测、凹凸、置换与程序化纹理节点

| 节点 `bl_idname` | 关键属性与默认 | 关键接口与 5.2.1 特性 |
|---|---|---|
| **`ShaderNodeBevel`** | `samples` (`4`) | In: `Radius` (`0.05` m), `Normal` → Out: `Normal`。一节点两用：圆角法线 + `DOT(Geometry.Normal, Bevel.Normal)` CAD 曲率遮罩。 |
| **`ShaderNodeAmbientOcclusion`** | `samples` (`16`), `inside` (`False`), `only_local` (`False`) | In: `Color`, `Distance` (`1.0` m), `Normal` → Out: `Color`, `AO`。`inside=False` 测凹缝积灰/古金凹腔铜锈；`inside=True` 测凸边磨损。 |
| **`ShaderNodeRaycast`** *(5.2 新增)* | `only_local` (`False`) | In: `Position`, `Direction`, `Length` (`1.0` m) → Out: `Is Hit`, `Self Hit`, `Hit Distance`, `Hit Position`, `Hit Normal`。**必加偏置 `Position = Geometry.Position + Direction * 0.001`**！ |
| **`ShaderNodeBump`** | `invert` (`False`) | In: `0: Strength`, `1: Distance` (`0.001` m), `2: Filter Width` (`0.1`), `3: Height`, `4: Normal` → Out: `Normal`。白线划痕/微坑必须 **`invert = True`**！ |
| **`ShaderNodeNormalMap`** | `space`: `TANGENT*`/`OBJECT`/`WORLD`<br>`convention`: **`OPENGL*` / `DIRECTX`**<br>`uv_map`: 显式绑定 `"PBR_AutoUV"` | 5.2 原生 `convention='DIRECTX'` 免手动反绿通道；图像必设 `Non-Color`；`AUTO_UV_METRIC` 模式须显式填 `uv_map="PBR_AutoUV"`；严禁接裸 `TexImage(BOX)`。 |
| **`ShaderNodeUVMap`** | `uv_map` | 绑定 `PBR_AutoUV` 等指定 UV 层，确保不破坏对象默认 UV 槽。 |
| **`ShaderNodeDisplacement`** | `space`: `OBJECT*`/`WORLD` | In: `Height`, **`Midlevel` (`0.5`)**, `Scale` (`0.01` m), `Normal` → Out: `Displacement`。始终保 `Midlevel = 0.5`。 |
| **`ShaderNodeTexGabor`** *(5.2 新增)* | `gabor_type`: `2D*`, `3D` | In: `Vector`, `Scale`, `Frequency`, `Anisotropy`, **`Orientation 2D` (id)**, **`Orientation 3D` (id)** → Out: `Value`, `Phase`, `Intensity`。抗摩尔纹定向拉丝、织物经纬、木纤维神器！ |
| **`ShaderNodeRadialTiling`** *(5.2 新增)* | `normalize` (`False`) | In: `Vector`, `Sides`, `Roundness` → Out: `Segment Coordinates`, `Segment ID`, `Segment Width`, `Segment Rotation`。径向旋钮/表圈/镜头滚花免极点缝隙。 |
| **`ShaderNodeTexNoise`** | `noise_type`: `FBM*`, `MULTIFRACTAL`, `RIDGED_MULTIFRACTAL`, `HYBRID_MULTIFRACTAL`, `HETERO_TERRAIN` | 高八度 `FBM (Detail=10–15)` 做晶质玛瑙/矿石微晶；低频 `Scale=3.0–3.5` 做方向织物/实木呼吸感；也用于 `Voronoi` 域扭曲防波点麻疹！ |
| **`ShaderNodeTexVoronoi`** | `feature`: `F1*`, `F2`, `SMOOTH_F1`, `DISTANCE_TO_EDGE`, `N_SPHERE_RADIUS` | `F1.Color` 做金属漆微薄片；反转域扭曲 `DISTANCE_TO_EDGE` 做 `0.55 mm` 皱纹漆紧致细脊；陶瓷斑点必须先域扭曲再聚团门控！ |
| **`ShaderNodeTexImage`** | `projection`: `FLAT*`/`BOX`/`SPHERE`/`TUBE`, `projection_blend`, `interpolation`: `Linear*`/`Cubic`, `extension`: `REPEAT*`/`CLIP` | 8-bit 高度图用 `Cubic` 去阶梯；`perlage_rotation` 锁 **`Linear`**；贴花设 `extension='CLIP'`；`BOX` 仅限非切线法线通道。 |
| **`ShaderNodeTangent`** | `direction_type`: `RADIAL*` (`axis='Z'`) / `UV_MAP` | 控制直线拉丝 (`UV_MAP`) 与径向表盘/镜头环 (`RADIAL`) 各向异性高光轴向。 |
| **`ShaderNodeOutputAOV`** | `aov_name` | 将 `Convex Wear Mask` / `Wear_Zones_Mask` / `Dust Mask` 等输出为 View Layer AOV，配合 `Solo Mode` 诊断。 |

### 3.3 重名 Socket `identifier` 强制映射表

```python
def sock_by_id(sockets, identifier: str):
    for s in sockets:
        if s.identifier == identifier:
            return s
    raise KeyError(f"Socket id '{identifier}' not found in {[s.identifier for s in sockets]}")
```

| 节点 `bl_idname` | 重名陷阱说明 | 必须使用的 `socket.identifier` |
|---|---|---|
| **`ShaderNodeMix`** | `data_type` 仅支持 `'FLOAT'` / `'VECTOR'` / `'RGBA'`；**`Factor_Float` 默认=`1.0`！** | • `FLOAT`: `Factor_Float`, `A_Float`, `B_Float` → `Result_Float`<br>• `VECTOR`: `Factor_Float` / `Factor_Vector`, `A_Vector`, `B_Vector` → `Result_Vector`<br>• `RGBA`: `Factor_Float`, `A_Color`, `B_Color` → `Result_Color` |
| **`ShaderNodeMapRange`** | Float 与 Vector 模式共享部分名称 | • `FLOAT`: `Value`, `From Min`, `From Max`, `To Min`, `To Max`, `Steps` → `Result`<br>• `FLOAT_VECTOR`: `Vector`, `From_Min_FLOAT3`, `From_Max_FLOAT3`, `To_Min_FLOAT3`, `To_Max_FLOAT3`, `Steps_FLOAT3` → `Vector` |
| **`ShaderNodeTexGabor`** | 两个输入都叫 `"Orientation"` | `Orientation 2D`（float）、`Orientation 3D`（vector） |
| **`ShaderNodeMath`** | 三个输入都叫 `"Value"` | `Value` (0)、`Value_001` (1)、`Value_002` (2) → `Value` |
| **`ShaderNodeVectorMath`** | 三个输入都叫 `"Vector"` | `Vector` (0)、`Vector_001` (1)、`Vector_002` (2)、`Scale` (3) → `Vector` / `Value`（点积/距离/长度输出在 `Value`！） |
| **`ShaderNodeMixShader`** / **`AddShader`** | 两个着色器输入都叫 `"Shader"` | `Fac`（仅 `MixShader`）、`Shader` (slot 1)、`Shader_001` (slot 2) → `Shader` |
| **`ShaderNodeFresnel`** / **`ValToRGB`** | 输出/输入短 ID | `Fresnel` 输出 `id="Fac"`；`ValToRGB` 输入 `id="Fac"` |
