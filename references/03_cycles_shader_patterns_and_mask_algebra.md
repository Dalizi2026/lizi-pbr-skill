# Blender 5.2.1 LTS Cycles 商业级着色模式与遮罩布尔代数

> 汇总商业产品级 Lookdev 的核心着色器工程方法论——遮罩布尔代数、三层复合结构、CAD 无 UV 曲率磨损、抗平铺架构、向内划痕极性、空间距离/热点遮罩、对称置换与 6 波段物理色散光学的 Blender 5.2.1 LTS Cycles 原生节点实现。

---

## 1. 核心跨品类写实通用法则（Cycles 5.2.1 工程实现）

### 1.1 遮罩布尔代数与 `Solo` 安全衰减律
- **布尔合并法则**：
  - **`Math(MULTIPLY)` 合并黑色特征**（底白 `1.0`、有效特征黑 `0.0`，例如合并两层黑边磨损 + 反转后的黑色划痕）。
  - **`Math(ADD)` / `Math(MAXIMUM)` 合并白色特征**（底黑 `0.0`、有效特征白 `1.0`，例如叠加多张白线划痕/污渍图）。
  - **图层互换省节点**：在 `MixShader` 中将磨损露出的底材放在 `Shader` (Slot 1)、完整顶漆放在 `Shader_001` (Slot 2)，即可直接接入“主体白、边缘黑”的曲率/AO 遮罩，省去一次 `Invert`。
- **`Solo` 安全衰减律**：上游 `TexImage` / `TexNoise` 始终保持 `0..1` 全量输出，以便通过 `ShaderNodeOutputAOV` 或临时直连 `Emission` 做 **Solo 诊断预览**时画面清晰明亮；一切微观幅度压缩统一放在下游 **`MapRange` / `Math(MULTIPLY)` / `Bump.Distance`** 中完成。
- **剔除平面灰雾铁律**：制作边缘磨损或腔体积灰遮罩时，必须用紧窄 `MapRange(SMOOTHERSTEP)` 或 `ValToRGB` 夹断中间灰——平直 Hero 主面必须保持纯黑（零脏灰残影），仅在真实棱边与接缝处干净浮现。

### 1.2 向内划痕极性律 & 镜距联动凹凸
- **白线划痕默认向上凸起成“浮雕条”！** 使用白划痕/黑底的贴图（如 `micro_scratches`、`heavy_wear_scratches`）驱动 `ShaderNodeBump` 时，**必须开启 `Bump.invert = True`**（或在进入 `Height` 前接入 `ShaderNodeInvert`），确保划痕在掠射侧光下**物理向内凹陷**。
- **相机距离联动缩放**：`Bump.Distance` 严格按米制随拍摄镜距与零件尺度 `part_size_m` 联动：
  - 极微距特写（镜头距表面 `<15 cm`）：`0.00001 – 0.00008 m`（10–80 µm），`Filter Width = 0.02–0.05` 保锐度；
  - 常规中景/全身（`0.5–2 m`）：`0.0001 – 0.0005 m`，`Filter Width = 0.1` 抗闪烁。
- **磨损-凹凸物理联动**：切忌只用磨损遮罩切换颜色/粗糙度！必须将最终磨损遮罩乘以 `0.0001–0.0005 m`（或缩放系数）同步叠加到**底材与顶漆双层 `Bump`** 上，使掉漆边界产生真实的物理漆膜凹陷台阶。

### 1.3 三层复合容器 vs 属性空间分层（决策律）
- **优先属性空间分层（单 `Principled BSDF`）**：当仅需混合同类基底的微斑驳色差、多频粗糙度起伏、双法线清漆或微弱油膜指纹时，在单个 `Principled BSDF` 上游用 `ShaderNodeMix` (`RGBA`/`FLOAT`/`VECTOR`) + 链式 `ShaderNodeBump` 完成——算力最省、能量守恒最干净。
- **异质物理基底升级为 `ShaderNodeMixShader` 三层复合栈**：
  1. **Layer 1 — 物理基底层**：真实光学参数 + 双色微斑驳 + 紧窄双频粗糙度。
  2. **Layer 2 — 磨损/工艺露底或贴花层**：漆面破损露裸金属/底漆、烫金金属层、局部丝印油墨。
  3. **Layer 3 — 干粉浮灰层（强制纯 `ShaderNodeBsdfDiffuse`！）**：真实灰尘无镜面反射，严禁使用默认 `Principled`（带 `4%` 镜面高光会发塑发油），必须用零镜面 `Diffuse BSDF`（`Roughness = 0.8–1.0`）配合极微颗粒噪声 `Bump`。
- **严禁 `AddShader` 混合不透明材质**：`AddShader` 仅限能量和严格等于 `(1, 1, 1)` 的物理光谱色散分离或体积/自发光叠加；混合不透明着色器必破坏能量守恒导致亮斑萤火虫。

### 1.4 混合贴图策略与显存卫生（Photogrammetry vs Procedural vs Baked UV）
- **有机/自然基材（实木、织物、亚麻、丝绒、真皮、粗陶/石材）**：优先通过 `fetch_cc0_assets.py` 按需拉取 Poly Haven CC0 实扫 PBR 贴图集 + 无损 `Multiply` 调色，并配 `PBR_AutoUV` 真实米制展开。
- **刚性工业表面（阳极金属、喷粉钢壳、注塑 ABS、车漆、玻璃液体、橡胶胎纹）**：优先程序化 / `Box` 三平面 + 内置 25 张 CC0 微缺陷包（免拆 UV、无限放大锐度、秒级改色、显存极低）。
- **选用烘焙 UV 贴图（`16-bit Non-Color`）**：适用于必须精准贴合真实缝线的皮具压痕、高精度品牌丝印/烫金/盲压酒标、复杂双壁压花玻璃（仅限外壁 UV 岛防内壁穿帮）。
- **强制贴图卫生**：
  - 外部 **`GLOSS` 光泽度图**必须经 `ShaderNodeInvert` 或 `MapRange(1→0)` 反转入 `Roughness`；
  - 所有单通道数据图、法线图与 `Anisotropic Rotation` 旋转图一律锁定 **`Non-Color`**；
  - 删除电介质上全黑/空白的 `Metallic` 图像节点并直接置 `Metallic = 0.0`；
  - 导入实扫路面/岩石/灰泥时**默认剥离烘焙 `AO` 叠乘**，避免 GI 暗部发脏发灰；
  - **相机距离裁剪**：远离镜头或处于深暗阴影中的次要零件自动裁撤高开销的 `Bevel`/`AO`/三层磨损子网络。

---

## 2. 16 大 Cycles 5.2.1 核心商业着色模式总表

| # | 商业着色能力 | Blender 5.2.1 LTS Cycles 精准节点拓扑 | 关键参数与避坑点 |
|---|---|---|---|
| **1** | **CAD 凸边掉漆 + 凹缝积灰双距曲率** | **CAD 通用无 UV 曲率 + 凹凸 AO 独立测距（`NG_CAD_Curvature_AO_Mask` v1.3）**：<br>复用 **1 个 `ShaderNodeBevel`** 同时给圆角法线与曲率，**彻底拆分两个独立 AO 距离**：<br>• **`Convex AO Distance`**（紧窄边缘默认 `min(0.004, bevel_radius*2.5)`）× 连续 **3D `OBJECT_BOX`** 碎裂 `Breakup_Noise` × `edge_wear_grunge` 经 **`0.485..0.515` 锐利悬崖**输出二值碎裂掉漆块 + **`Raw Convex Edge`** 凸边门控 + `(4*m*(1-m))^4 * 0.35` 极细薄唇 + `Wear Bump Height = 1.0 - Convex Wear Mask`；<br>• **`Concave AO Distance`**（宽幅凹缝默认 `part_size_m * 0.10`）驱动 **`NG_Surface_Dust_Layer`** 零镜面干粉浮灰！ | 露底裸金属 BSDF **必须与顶漆法线解耦**（仅接干净 `Bevel Normal` + 定向拉丝微凹凸）；所有磨损打散图强制 3D `OBJECT_BOX` 防 UV 接缝直线切！ |
| **2** | **腔体环境光遮蔽（AO）** | `ShaderNodeAmbientOcclusion` (`inside=False`, `samples=8–16`, `only_local=True/False`) → `MapRange(SMOOTHERSTEP)` | 用 3D `Noise` 调制 `AO.Distance` 打破机械均匀黑边；独立小零件开 `only_local=True` 防地板遮蔽发黑。 |
| **3** | **空间距离与人体工学热点遮罩** | **四档空间距离/热点遮罩**：<br>• **有机空间热点椭球（`NG_Spatial_Hotspot_Mask`）**：世界/物体空间 `Center` + `Radius XYZ` + `Noise Warp` + `Normal Z Bias` + `Z Min/Max` 造手握/坐区/拇指滑动有机热点；<br>• **零件邻接几何接近（`pbr_core.add_wear_proximity_attribute()`）**：Blender 5.2 Geometry Nodes `ObjectInfo[RELATIVE] → JoinGeometry → Proximity[FACES] → MapRange → StoreNamedAttribute(POINT, FLOAT)` → `ShaderNodeAttribute` 精准圈出按键环/USB 口/旋钮周磨损带；<br>• **定向射线探测（5.2 新增）**：`ShaderNodeRaycast`（**强制 `Position = Geometry.Position + Direction * 0.001`** 防自相交噪点）→ `Hit Distance`；<br>• **轴向高度渐变 / 高度带**：`TexCoord(Object/World)` → `SeparateXYZ.Z` → `MapRange` | 跨物体按键环打油（`burnish_shine`）、接口刮痕（`linear_scratches`）与水面弯月面亮边优先用 `add_wear_proximity_attribute()`，并通过 `OutputAOV("Wear_Zones_Mask")` 做 Solo 验收！ |
| **4** | **视角渐变与菲涅尔** | 艺术视角渐变：`ShaderNodeLayerWeight.Facing` → `FloatCurve` / `ValToRGB`；严格物理电介质菲涅尔：`ShaderNodeFresnel(IOR)` | 车漆视角变色严格约束在**同色相近明度**内防塑料感；丝绒用 `Facing^1.8` 做正视压深 `0.42×` 光学倒毛；单面薄片用 `Geometry.Backfacing` 防背面 `IOR` 翻转。 |
| **5** | **同质分层 vs 异质复合混合** | 同质微调：单 `Principled BSDF` + `ShaderNodeMix` (`RGBA`/`FLOAT`/`VECTOR`)；异质多层：嵌套 **`ShaderNodeMixShader`** | `ShaderNodeMix` 必按 `identifier` 绑定且显式设 `Factor_Float`（5.2 默认=`1.0`！）；图层互换省 `Invert`。 |
| **6** | **无 UV 三平面 Box 投影与法线重定向** | • **非切线法线通道（Albedo/Roughness/Height→Bump）**：`TexCoord.Object` → `Mapping` → `TexImage(projection='BOX', projection_blend=0.25)`<br>• **切线空间法线图（严禁裸 `BOX → NormalMap`！）**：有 UV 用 `TexCoord.UV → NormalMap`，无 UV 用三轴切空间重定向节点组 **`NG_Triplanar_Normal_Reorient`**（方向性木/布优先 `PBR_AutoUV`）<br>• 3D 程序化纹理（`Noise`/`Voronoi`/`Gabor 3D`）原生无接缝免 Triplanar | 必须先确保对象 `scale == (1, 1, 1)`；`projection_blend = 0.2–0.35`（`0` 出硬缝、`1.0` 糊影）。 |
| **7** | **各向同性大面抗平铺体系** | **三层抗重复体系（仅限各向同性石材/灰泥/混凝土！）**：<br>1. **高对比噪声不透明度叠层（`NG_AntiTile_NoiseBlend`）**：多缩放/旋转版本经高对比 3D `Noise` 驱动 `Mix` 淡入淡出；<br>2. **Voronoi/Hex 随机 UV（`NG_AntiTile_VoronoiUV`）**：单 UV 偏移旋转锁步驱动四通道 + 低频 `Noise` 扭曲破网格；<br>3. **零成本多件随机**：`ObjectInfo.Random` / `Geometry.Random Per Island` 驱动 `Mapping.Location` 与 `±3%` 明度微差 | **硬禁令**：方向性编织织物、实木、碳纤与拉丝金属**严禁使用 `NG_AntiTile_VoronoiUV`**（触发 `DIRECTIONAL_VORONOI_ANTITILE_BANNED` ERROR），仅用低频 3D `Noise(Scale=3.0)` 赋予自然色度呼吸感！ |
| **8** | **双法线金属薄片车漆** | **双法线解耦（`NG_DualNormal_MetalFlakes`）**：3D `Voronoi(F1, Random=1.0).Color` 映射 `[-1,1]` → 与 `Geometry.Normal` 轻混（`Fac=0.06–0.14`）→ **`VectorMath(NORMALIZE)`** → 底材 **`Normal`**；清漆橘皮独立进 **`Coat Normal`** | 严禁遗漏 `NORMALIZE`；严禁把薄片法线混进 `Coat Normal`。 |
| **9** | **清漆太阳纹（微米旋纹）** | 密集发丝级切线法线图 `swirl_marks_normal`（走 UV 或 `NG_Triplanar_Normal_Reorient`，默认 `swirl_strength=0.07`）与 `OrangePeel_CoatBump` **链式共存**入 **`Coat Normal`** + `Coat Roughness = 0.04–0.07` + `Coat IOR = 1.75` + 小半径强光 | 仅限写实/日常使用（`Tier 2+` 或显式 `enable_swirls=True`），全新首图档（Tier 0）禁止启用！ |
| **10** | **物理纳米薄膜干涉（AR / 烤蓝）** | 5.2 原生支持 **`Principled` / `BsdfMetallic` / `BsdfGlass`** 的 `Thin Film Thickness`（**单位：nm**）与 `Thin Film IOR`，视角干涉封装为 **`NG_ThinFilm_Angle_NM`** | 视角驱动时用 `SeparateXYZ.Z` 或 `LayerWeight.Facing` 经 **`MapRange(0..1 → 150..550 nm)`** 再接入，绝不直连 `[0..1]`！ |
| **11** | **微纤维绒光（Sheen）** | `Principled BSDF` 原生 `Sheen Weight/Roughness/Tint` 或 `ShaderNodeBsdfSheen(distribution='MICROFIBER')` | `Sheen Roughness 0.25–0.40` 为紧致丝绒边；`0.60–0.85` 配合 `World Normal.Z` 做柔雾浮尘。 |
| **12** | **次表面散射（Random Walk SSS / 薄壳）** | 实心水密体：`Principled(subsurface_method='RANDOM_WALK')` + 真实米制 `Subsurface Scale (0.002–0.015 m)` + `Anisotropy`；单面薄壳（气球/花瓣/纸/纱）：**5.2 原生 `Principled.Thin Wall = True`** 或混 `BsdfTranslucent` | 非水密薄壳做体 SSS 必出黑斑；5.2 默认 `Subsurface Scale = 0.005 m` 需按壁厚缩放。 |
| **13** | **6 波段物理 Cauchy 色散与焦散** | **能量守恒 6 波段物理 Cauchy 色散（`NG_Dispersion_Glass_RGB` v1.3）**：6 路独立 `ShaderNodeBsdfGlass(MULTI_GGX)`（`656–420 nm` 红/黄/绿/青/蓝/紫，RGB 权重和严格为 `(1,1,1)`，每波长各自拥有物理 Fresnel 与全内反射临界角，默认 `n_d=2.4175`, `V_d=55.3`, `dispersion_boost=1.0`）经 `AddShader` 相加；隐形焦散代理用 `LightPath(NOT(Is Camera OR Is Shadow))` 控 `MixShader(Transparent, Glass)` | 单色平滑折射焦散可用 `Shadow Caustics (MNEE)`；**6 波段色散钻石与火彩焦散必须走纯 Path Tracing**（`studio_rig="jewelry_caustics"`: `blur_glossy=0.05`, `sample_clamp_indirect=0.0`, `max_bounces=24`, `transmission_bounces=16`）。 |
| **14** | **三轴径向拉丝与直线拉丝** | 直线：`ShaderNodeTexGabor(2D, Aniso=0.9)` + `Tangent(UV_MAP)`；三轴径向（表盘/镜头环/笔环）：**`NG_Aniso_Radial_Brushed`** 原生支持 **`RADIAL_Z (0)` / `RADIAL_X (1)` / `RADIAL_Y (2)`** + `ShaderNodeRadialTiling` / `Wave(RINGS)`（免双球面拼缝！） | `TexGabor` 必须按 `id="Orientation 2D"` / `"Orientation 3D"` 绑定；金属上 `Coat Weight <= 0.30` 防淹没拉丝；横向笔环选 `RADIAL_X`，手机背部镜头环选 `RADIAL_Y`。 |
| **15** | **重复槽纹（长虹玻璃）、平面视差与色键** | • **长虹玻璃**：`Object → SeparateXYZ(X/Y) → Math(MULTIPLY, N) → Math(MODULO, 1.0) → MapRange/FloatCurve(线性点) → Bump/Disp`<br>• **平面视差景深（`NG_Parallax_Depth`）**：用 `Geometry.Incoming` 沿切线空间偏移 UV 分 3–4 深度层叠混<br>• **非破坏调色 / 贴花键控**：`SeparateColor(HSV)` 或 PNG `Alpha` 控遮罩 + `Mix(RGBA, MULTIPLY)` 非破坏换色 | `ShaderNodeDisplacement` 强制 `Midlevel = 0.5` + `mat.displacement_method = 'BOTH'`；缩放纹理平铺时等比缩放 `Displacement.Scale`。 |
| **16** | **原生灯光链接（Light Linking）** | Blender 5.2 原生 **`Light Linking`**（在光源 `Object Properties → Shading → Light Linking` 集合中指定仅照亮或排除的物体） | 精准雕刻玻璃瓶、珠宝、钻石冠部与花瓶轮廓光，绝不污染背景墙或产生杂乱副阴影；常规校准保持 `glossy_clamp=1.0`，AR 镜片遇高光绿噪点时可按需开启 `glossy_clamp=0.35` 覆写。 |
