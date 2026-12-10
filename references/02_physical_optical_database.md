# 真实物理光学数据库、混合实扫协议与联网调研规范

> 杜绝“凭感觉调塑料感参数”与“用假程序条纹冒充真实自然材质”——在创建任何 Hero 商业材质节点前，必须通过本协议核查物理光学常数、表面粗糙度公差、真实微结构尺度，并为有机/实扫基材按需拉取 Poly Haven CC0 摄影测量贴图集。

---

## 1. 双轨联网调研协议 + 混合资产实扫拉取规范（Phase 2 硬门控）

当面对具体产品型号、特殊工艺或**未在预置配方中完整覆盖的新材质**（例如：圈圈呢羊毛、比利时亚麻、丝绒/麂皮、侘寂粗陶、做旧黄铜/古雕金、复古相机皱纹漆、烟熏胡桃木/玫瑰木、声学透声布等）时，**严禁仅凭经验盲猜参数！** 必须在生成节点前强制执行 `search_web` **双轨联网调研**并按需拉取真实 CC0 实扫贴图集，将来源写入 `material_spec.json` 的 `research_sources` 字段：

### 1.1 轨 A：真实世界物理与光学常数检索（三级权威源）
1. **Tier 1 — 实测光学物理库（最高权威）**
   - **`refractiveindex.info`**：查询纯金属在 $R=650\,\text{nm}$、$G=550\,\text{nm}$、$B=450\,\text{nm}$ 的复折射率 $\eta(\lambda)=n+ik$（直接填入 `ShaderNodeBsdfMetallic(fresnel_type='PHYSICAL_CONDUCTOR')`）；查询光学玻璃、晶体与液体的主折射率 $n_d$ 与阿贝数 $V_d$。
   - **OpenPBR / Disney Principled v2 规范**：核查金属 F82 掠射色偏、电介质能量守恒与漫反射边界。
2. **Tier 2 — 实测转换 PBR 数据库**
   - **`physicallybased.info`**：交叉验证线性空间 $F_0$ / Albedo、`F82 Edge Tint`、IOR、Roughness、体吸收与 SSS 参数。
3. **Tier 3 — 工业表面工程标准与厂商官方实拍验真**
   - **表面工艺计量与微结构尺度**：ISO 1302 / ASME B46.1 粗糙度 $R_a\,(\mu\text{m})$、注塑模具抛光标准 SPI A1–D3、MIL-A-8625 Type II/III 阳极氧化、$\text{TiO}_2$ 电压-干涉膜厚曲线、ASTM 汽车清漆橘皮波长、真实纤维/织物纱线直径与经纬节距（mm）、木材导管孔径、釉面/皱纹漆颗粒尺度。
   - **厂商官网与真实微距摄影验真（「拼图式参考法」）**：优先用英文精准型号词检索官网与真实拆解/微距照片，剔除 AI 失真图；分开提取光感、微纹与配色。

### 1.2 轨 B：3D 渲染艺术家真实着色配方检索（防“参数正确但画面塑料”）
针对所有**未预置或高难度写实材质**，完成轨 A 后**必须追加检索真实 3D 艺术家在 Blender Cycles 与物理写实渲染社区公开的商业级节点技巧**：
- 织物/丝绒的 `Sheen Weight / Roughness / Tint`、`LayerWeight.Facing` 核心变暗倒毛（Optical Flop）、经纬缝微 AO 压暗；
- 消除塑料反光的 `Specular IOR Level` 压低区间（粗纺棉麻/羊毛 `0.12–0.22`，丝绒 `0.10`）与 `Diffuse Roughness`（Oren-Nayar `0.60–0.88`）；
- 苯胺真皮的毛孔凹腔微 AO 压暗与粗糙度反转（凹孔哑暗 vs 粒面温润）；
- **标准英文 `search_web` 检索模板示例**：
  - 物理轨：`"<material> refractive index IOR linear albedo roughness physicallybased.info"` / `"<material> yarn width weave pitch mm macro photography"`
  - 渲染轨：`"<material> photorealistic shader Blender Cycles Principled BSDF sheen roughness specular level"` / `"<material> realistic PBR material Cycles node setup"`
- **硬性落盘门控**：每个材质槽位的 `research_sources` 必须至少记录 **1 条物理/实拍源 + 1 条 3D 着色参考或实扫资产来源**，方可进入 Phase 4 构建节点！

### 1.3 混合资产架构与 Poly Haven CC0 实扫 PBR 按需拉取协议（Skill `v1.2`）

- **架构分工（零膨胀、离线可用、自然材质零妥协）**：
  - **GitHub 仓库内置离线核心（`~73 MB`）**：4 套 Poly Haven CC0 棚拍 HDRI（`assets/hdri/`）+ 25 张通用 2K CC0 微缺陷/微结构贴图（`assets/textures/imperfections/`），离线即可完整运行所有金属/车漆/塑胶/玻璃/旧化流程；
  - **运行时按需实扫缓存（`assets/textures/cache/<asset_id>/`，已 `.gitignore`）**：遇到真实自然/有机基材（胡桃木、橡木、玫瑰木、胶合板面皮、比利时亚麻、声学织布、丝绒、头层真皮、粗陶/灰泥、石材、混凝土）时，Phase 2 自动调用 `scripts/fetch_cc0_assets.py` 从 Poly Haven 公共 CC0 API 检索并下载完整 1K/2K/4K 实扫 PBR 集（`Diffuse` `sRGB`、`nor_gl` OpenGL `+Y` `Non-Color`、`Rough` `Non-Color`、`Displacement` `Non-Color` + 记录真实 `tile_size_m` 与 MD5 的 `meta.json`），后续构建秒级零网络命中缓存。
- **反假程序化硬红线（Hard Anti-Fake-Procedural Rule）**：
  - **凡 Poly Haven CC0 实扫贴图可用时，严禁用裸 `ShaderNodeTexWave` 斑马条纹冒充实木/胶合板，或用平滑噪声冒充编织织物！**（`pbr_lint_and_solo.py` 自动对无贴图实木的 `ShaderNodeTexWave` 报 `WOOD_PROCEDURAL_WAVE_CARTOON` 告警。）
- **标准调用方式**：
  - **CLI**：
    - `python scripts/fetch_cc0_assets.py --search "walnut wood" [--category wood] [--limit 8] [--json]`
    - `python scripts/fetch_cc0_assets.py --fetch-pbr smoked_walnut_veneer --res 2k [--fmt jpg]`
    - `python scripts/fetch_cc0_assets.py --auto-fetch "linen fabric" --res 2k --category fabric`
  - **Python / Blender 5.2.1**：`search_polyhaven_textures(...)`、`fetch_polyhaven_pbr_set(...)`、`auto_fetch_material_textures(...)` 及 `pbr_core.resolve_polyhaven_pbr_set(...)`。
  - **`material_spec.json` 集成与无损改色**：在材质条目中声明 `"polyhaven_texture_id": "<id>"`（或 `"polyhaven_search": "<query>"`）+ `"polyhaven_res": "2k"`，同时指定 `base_color_linear`/`base_color_srgb` 时自动经 **`HueSaturation` + `Mix(RGBA, MULTIPLY)`** 无损调色（100% 保留实扫木导管、织纹与纤维微阴影），并按 `meta.json` 的真实 `tile_size_m` 锁死米制平铺尺度！

---

## 2. 硬性物理边界与换算公式

### 2.1 AgX 线性反照率硬红线（Scene Linear）
- **常规电介质 Albedo 严格约束在 `[0.020, 0.85]`（Scene Linear）**——严禁 `0.0` 纯黑（吞噬全部 GI 与结构线条）与 `1.0` 纯白（破坏能量守恒并引发萤火虫噪点）！
  - 常规深色电介质（炭黑橡胶、深炭黑哑光 ABS、黑丝绒、哑黑阳极）：**`0.020 – 0.045` Linear**（$\approx$ sRGB `#262626`–`#3C3C3C`；暗色 ABS 严禁洗灰至 `> 0.09` Linear！）。
  - **两类 Linter 放行的物理超黑特例（v1.2）**：
    1. **复古黑皱纹烤漆（`crinkle_enamel`）**：允许低至 **`0.014 – 0.022` Linear**（配合紧致亮脊 `Roughness 0.24` 呈深邃漆黑，杜绝发灰像混凝土）。
    2. **光学镜头内消光黑筒（`optical_black_baffle`）**：允许低至 **`0.008 – 0.015` Linear**（`Roughness 0.55–0.70`, `Specular IOR Level 0.12`），令多片 AR 镀膜镜片在绝对深黑背景前清澈浮现。
  - 最亮实拍电介质（白瓷、钛白漆、铜版纸、白织物）：**`0.72 – 0.85` Linear**（$\approx$ sRGB `#DCDCDC`–`#EEEEEE`）。
  - *透明材质例外*：无色透明玻璃/水晶/清水的表面 `Base Color` 可设为 `0.95 – 1.0`，发色由 **`Volume Absorption`（Beer-Lambert 定律）** 物理驱动。
- **纯金属二元律**：导体 `Metallic = 1.0`、电介质 `0.0`；中间值仅允许出现在遮罩过渡带、金属薄片漆、古金凹腔氧化锈或丝绸金属 AG 磨砂玻璃（`0.25–0.45`）中。纯金属反射率绝不设为 `0.0` 或 `1.0`。
- **IEC 61966-2-1 sRGB → Scene Linear 转换**：
  $$C_{\text{lin}} = \begin{cases} C_s / 12.92, & C_s \le 0.04045 \\ \left(\frac{C_s + 0.055}{1.055}\right)^{2.4}, & C_s > 0.04045 \end{cases}$$

### 2.2 IOR ↔ $F_0$ ↔ `Specular IOR Level` 换算
$$F_0 = \left(\frac{n - 1}{n + 1}\right)^2, \qquad \text{Specular IOR Level} = \frac{F_0}{0.08}$$
- Blender 5.2 `Principled BSDF` 默认 `IOR = 1.50` + `Specular IOR Level = 0.50` 对应 $F_0 = 0.04$。优先填写真实物理 `IOR`，仅在织物/丝绒（`0.10–0.22`）、光学消光黑筒（`0.12`）或微凹腔反射衰减时下调 `Specular IOR Level`。

### 2.3 阿贝数 $V_d$ → 6 波段物理 Cauchy 光谱色散模型（`NG_Dispersion_Glass_RGB`, Skill `v1.3`）
$$\Delta_{FC} = \frac{n_d - 1}{V_d} \cdot B_{\text{disp}}, \qquad n(\lambda_k) = n_d + c_k \cdot \Delta_{FC}$$
v1.3 摒弃会丢失内部全反射与撕裂出假红蓝边的粗暴 3 路 `BsdfRefraction`，升级为**精确能量守恒 6 波段物理 Cauchy `ShaderNodeBsdfGlass`（`MULTI_GGX`）棱镜**（$\sum R = \sum G = \sum B = 1.00$，每条波长独立拥有真实 Fresnel 与全内反射 TIR 临界角；**钻石默认 `n_d = 2.4175`, `V_d = 55.3`, `Dispersion Boost = 1.0`**，$\Delta_{FC} = 0.025633$，Linter 对 `> 1.35` 报 `DIAMOND_DISPERSION_BOOST_HIGH`）：

| 光谱波段 | 中心波长 | Cauchy 系数 $c_k$ | 钻石实算折射率 $n(\lambda_k)$ | 能量守恒 RGB 权重 |
|---|---:|---:|---:|---|
| Band 1 (Red, C-line) | `656 nm` | `-0.30` | `2.4098` | `(0.50, 0.00, 0.00)` |
| Band 2 (Yellow, d-line) | `588 nm` | ` 0.00` | `2.4175` | `(0.35, 0.35, 0.00)` |
| Band 3 (Green) | `532 nm` | `+0.33` | `2.4260` | `(0.00, 0.45, 0.00)` |
| Band 4 (Cyan, F-line) | `486 nm` | `+0.70` | `2.4354` | `(0.00, 0.20, 0.25)` |
| Band 5 (Blue) | `450 nm` | `+1.06` | `2.4447` | `(0.00, 0.00, 0.55)` |
| Band 6 (Violet) | `420 nm` | `+1.43` | `2.4542` | `(0.15, 0.00, 0.20)` |

- **重火石水晶**（$n_d=1.62, V_d=36$）：$\Delta_{FC} \approx 0.0172$。
- **冕牌/钠钙玻璃**（$n_d=1.52, V_d=60$）：$\Delta_{FC} \approx 0.0087$。

---

## 3. 工业表面粗糙度 $R_a\,(\mu\text{m})$ → Cycles GGX 感知粗糙度 $r$ 对照表

> Cycles `Principled` / `Metallic` BSDF 使用 Disney 感知重映射 $\alpha_{\text{GGX}} = r^2$。商业写实材质**严禁静态单一标量**，均需叠加宏观与微观双频粗糙度呼吸感。

| 工业工艺 / 表面标准 | 实测 $R_a\,(\mu\text{m})$ | Cycles 感知 `Roughness` ($r$) | 典型微结构与各向异性要点 |
|---|---:|---:|---|
| **光学级抛光 / 钻石研磨 (SPI A1)** | `0.01 – 0.05` | `0.01 – 0.05` | 近镜面；仅允许 `±0.008` 极微雾感或掠射擦拭微痕 |
| **电镀镜面铬 / 抛光珠宝 (SPI A2–A3)** | `0.05 – 0.15` | `0.04 – 0.10` | 配 `studio_rig="metal_darkroom"` V-渐变柔光条与黑旗雕出三区明暗 |
| **极细直线拉丝金属 (不锈钢/铝/钛)** | `0.2 – 0.8` | `0.16 – 0.28` | `Anisotropic = 0.55–0.85` + `TexGabor(2D)` 沿拉丝方向 |
| **粗拉丝 / 缎面拉丝金属** | `0.8 – 1.6` | `0.26 – 0.38` | `Anisotropic = 0.45–0.75` + 微凹凸 `Distance = 30–80 µm` |
| **精密喷砂阳极氧化（笔杆/手机/腕表）** | `0.6 – 1.4` | `0.24 – 0.34` | **尺度感知律**：`<15 cm` 精密件颗粒 `0.08–0.18 mm`、`Bump <= 10 µm`，深黑阳极 `0.015–0.028` |
| **工业喷粉烤漆（机箱/器械）** | `1.2 – 2.5` | `0.30 – 0.36` | 细绸面喷粉齿感（`0.4 mm`, `Bump 15 µm`），杜绝塑料蜡光 |
| **复古黑皱纹烤漆（`crinkle_enamel`）** | 脊 `0.3–0.8` / 谷 `2.5+` | 脊 `0.22–0.30` / 谷 `0.55` | 真漆黑 `0.014–0.022`、`0.4–0.7 mm` 紧致细脊（倒 `Voronoi DISTANCE_TO_EDGE`） |
| **CNC 机加工刀纹 / 鱼鳞纹** | `0.8 – 3.2` | `0.22 – 0.38` | `RadialTiling` + `Tangent(RADIAL)`；鱼鳞纹锁真实 **`2.2 mm`** 圆径 |
| **高光注塑件 / 钢琴漆 (SPI A2–B1)** | `0.03 – 0.15` | `0.012 – 0.12` | `<15 cm` 笔杆橘皮 `<= 4 µm`；Tier 1+ 叠加掠射微指纹 |
| **半哑光 / 缎面注塑 ABS (SPI B3–D2)** | `0.4 – 1.6` | `0.32 – 0.48` | **严控超细模蚀纹 `8–18 µm`**（`0.8–1.2 mm` 频距），深炭黑 `0.022–0.038`，严禁做成粗糙水泥！ |

---

## 4. 预验证真实物理光学常数库

### Table A：纯金属与商业合金（`refractiveindex.info` & `physicallybased.info` 实测校验）

| 金属 / 合金 | 线性 $F_0$ (`Base Color`) | `F82 Edge Tint` (`Specular Tint`) | 复折射率 $n$ `(650, 550, 450 nm)` | 消光系数 $k$ `(650, 550, 450 nm)` | 常用商业 `Roughness` & 备注 |
|---|---|---|---|---|---|
| **铝 Aluminum (Al)** | `(0.913, 0.921, 0.925)` | `(0.960, 0.970, 0.980)` | `(1.342, 0.965, 0.585)` | `(7.474, 6.400, 5.187)` | `0.15–0.36`（拉丝/阳极） |
| **银 Silver (Ag)** | `(0.972, 0.960, 0.915)` | `(0.990, 0.990, 0.980)` | `(0.158, 0.055, 0.057)` | `(4.152, 3.614, 2.923)` | `0.03–0.18`（高反射暖白） |
| **黄金 Gold (Au, 24K)** | `(1.000, 0.782, 0.344)` | `(1.000, 0.910, 0.680)` | `(0.183, 0.422, 1.432)` | `(3.424, 2.346, 1.791)` | `0.03–0.22`（古雕金凸脊 `0.14–0.22` + 凹腔 `AO` 暗棕锈 `0.72`） |
| **玫瑰金 Rose Gold (18K)** | `(0.965, 0.725, 0.560)` | `(0.990, 0.870, 0.780)` | — | — | `0.04–0.20`（配 F82 模型极佳） |
| **紫铜 Copper (Cu)** | `(0.955, 0.638, 0.538)` | `(0.985, 0.850, 0.790)` | `(0.271, 0.677, 1.334)` | `(3.609, 2.625, 2.296)` | `0.08–0.35` |
| **黄铜 Brass (Cu-Zn)** | `(0.887, 0.789, 0.434)` | `(0.960, 0.920, 0.750)` | `(0.444, 0.527, 1.094)` | `(3.695, 2.765, 2.189)` | `0.10–0.35`（复古显微镜/旋钮/齿轮） |
| **钛金属 Titanium (Grade 5)** | `(0.542, 0.497, 0.449)` | `(0.695, 0.726, 0.770)` | `(2.740, 2.540, 2.270)` | `(3.810, 3.430, 3.040)` | `0.18–0.38`（自带微暖香槟底；阳极开 Thin Film） |
| **电镀铬 Chromium (Cr)** | `(0.550, 0.556, 0.554)` | `(0.760, 0.790, 0.820)` | `(3.330, 2.310, 1.670)` | `(4.350, 3.510, 2.910)` | `0.02–0.10`（硬质电镀镜面） |
| **316L 不锈钢 Stainless** | `(0.630, 0.620, 0.600)` | `(0.820, 0.830, 0.850)` | `(2.485, 2.250, 1.980)` | `(3.850, 3.450, 3.050)` | `0.05–0.30`（表壳抛光/拉丝） |
| **铂金 Platinum (Pt)** | `(0.673, 0.637, 0.585)` | `(0.840, 0.830, 0.810)` | `(2.380, 2.090, 1.840)` | `(4.260, 3.710, 3.160)` | `0.04–0.20`（冷润高奢金属） |

### Table B：电介质、光学晶体、高分子与织物

| 材质 | IOR ($n_d$) | 阿贝数 ($V_d$) | 线性 Albedo 区间 | 典型 `Roughness` | 关键次级层与物理特征（v1.3 更新） |
|---|---:|---:|---|---|---|
| **钠钙玻璃 Soda-Lime** | `1.52` | `59–60` | 表面 `0.98–1.0` | `0.00–0.02` | 厚底微绿 `Volume Absorption`；酒瓶配 `studio_rig="beverage_backlit"` |
| **硼硅 / 光学镜片玻璃** | `1.47–1.55` | `64–66` | 表面 `0.99–1.0` | `0.00–0.01` | $\text{MgF}_2$ AR 镀膜：`Thin Film 102–118 nm`, `IOR = 1.38` + `optical_black_baffle` 内筒 |
| **蓝宝石表镜 Sapphire** | `1.77` | `72.2` | 表面 `0.99–1.0` | `0.00–0.01` | 高镜面反光 ($F_0=7.7\%$) + **克制蓝宝石 AR（`102–118 nm`, 默认 `108 nm`, 混匀防霓虹紫！）** |
| **钻石 Diamond** | `2.4175` | `55.3` | `1.0` | `0.00` | $F_0=17.2\%$；**6 波段物理 Cauchy `ShaderNodeBsdfGlass`（`dispersion_boost=1.0`）** + `studio_rig="jewelry_caustics"` 真实台面焦散 |
| **晶质条纹玛瑙 / 玉髓** | `1.54` | `~60` | 深矿脉 `0.03–0.42` | `0.03–0.07` | 6 阶域扭曲晶质层理 + `Transmission 0.45–0.72` + `Volume Absorption` + 克制 `SSS 0.25–0.45` |
| **清水 / 酒精 / 葡萄酒** | `1.333–1.36` | `55–58` | `1.0` | `0.00–0.01` | Beer-Lambert `Volume Absorption`；气泡强制 `IOR = 1.0` |
| **酸蚀微晶 AG 磨砂玻璃（手机背板）** | `1.52` | — | `0.15–0.55` | 底 `0.22–0.28`（`0.25±0.025`）+ `Coat 0.16` | `Metallic 0.28–0.38`（`0.34`）+ **`etch_scale 3200–5200`（`0.18–0.30 mm` 微距可辨酸蚀微晶）& `flake_scale 5500–8000`（`strength 0.09–0.14`）** + T0=`0.0`/T1<=`0.025` 极净油膜 |
| **深炭黑哑光 ABS（电子外壳）** | `1.54` | — | **`0.022–0.038`**（禁洗灰 `>0.09`） | `0.40–0.50` | `Diffuse Roughness 0.25` + `8–18 µm` SPI D1/D2 细蚀纹；**划痕漫反射发白 `= 0.0`**（掠射降糙 `-0.10..-0.16` + `8–20 µm` 凹沟） |
| **硫化橡胶（轮胎/手柄）** | `1.52` | — | `0.022–0.040` | 侧壁 `0.38–0.50`；胎面 `0.68–0.82` | `Diffuse Roughness = 0.45` + 沟槽零镜面 `Diffuse BSDF` 浮灰 |
| **全粒面苯胺真皮 (`aniline_leather`)** | `1.48–1.52` | — | `0.025–0.35` | 粒脊 `0.30–0.40` / 毛孔 `0.58–0.68` | **毛孔凹腔微 AO（`×0.72..1.0`）+ 粗糙度反转** + 凸边暖蜡泛浅 Pull-up |
| **侘寂无釉粗陶 (`unglazed_wabi_sabi`)** | `1.50–1.54` | — | 暖窑变 `0.25–0.58` | `0.75–0.88` | **2 八度 `0.15–0.55 mm` 粗砂长石微孔齿感（`distance=0.00028 m`, `strength=0.75–0.82`）+ 暖信乐烧窑变 + 域扭曲聚团铁斑** + `34°` 抬高掠射光 |
| **平纹亚麻 / 圈圈呢 (`woven_linen` / `boucle_wool`)** | `1.45–1.53` | — | `0.04–0.78` | `0.78–0.92` | 优先 Poly Haven 实扫 + **经纬缝微 AO 压暗（`0.58..1.0`）** + `Specular IOR Level 0.12–0.22` + `Sheen(MICROFIBER)` |
| **丝绒 / 麂皮 (`velvet_suede`)** | `1.45–1.50` | — | `0.025–0.55` | `0.78–0.88` | **光学倒毛（`Facing^1.8`, `0.42×` 深宝石核）** + `Sheen 1.0 (Rough 0.38)` + `Specular IOR Level 0.10` + `0.20 mm` 微绒 |
| **声学网布 (`acoustic_mesh`)** | `1.48–1.53` | — | `0.03–0.65` | `0.68–0.80` | Poly Haven 实扫 + `PBR_AutoUV(cylinder)` + 经纬缝微 AO（`0.44..1.0`）— **禁用 Voronoi 方块防平铺！** |

### Table C：薄膜干涉厚度速查（Blender 5.2 `Thin Film Thickness` 原始纳米 `nm`）

| 薄膜应用场景 | 薄膜材质 | `Thin Film IOR` | `Thin Film Thickness` (`nm`) | 视觉干涉色表现 |
|---|---|---:|---:|---|
| **蓝宝石表镜 / 相机 AR 镀膜** | $\text{MgF}_2$ | `1.38` | **`102 – 118`**（默认 `108`） | 极克制蓝宝石深蓝微晕（与无膜玻璃混匀，严禁荧光霓虹紫！） |
| **阳极氧化钛（按电压）** | $\text{TiO}_2$ | `2.45` | `25` 棕 / `45` 紫 / `60` 蓝 / `90` 金 / `145` 绿 / `220` 粉紫 | 金属原生彩虹阳极氧化 |
| **汽车珠光漆 / 幻彩背板** | 介电珠光膜 | `1.25 – 1.45` | `200 – 520`（经 `NG_ThinFilm_Angle_NM` / `MapRange`） | 掠射角柔彩变色珠光 |
| **油膜 / 肥皂泡 / 退火排气管** | 油脂/氧化膜 | `1.33 – 1.50` | `180 – 650` | 高饱和流动彩虹干涉带 |

---

## 5. 防 CG 塑料感：真实物理微结构尺度表（米制严格对齐，v1.3）

> 任何程序化纹理缩放或 `Bump.Distance` 必须结合 `part_size_m` 与拍摄镜距计算——**`<15 cm` 精密件与微距特写必须启用尺度感知微凹凸收紧！**

| 表面微结构现象 | 真实物理波长 / 节距 | 推荐 `Bump.Distance`（米） | Cycles 5.2.1 推荐生成器 / 通道 |
|---|---|---|---|
| **汽车金属薄片 Flakes** | `10 – 50 µm`（1080p 放至 `50–150 µm`） | 仅扰动法线（混合权重 `0.06–0.14`） | `NG_DualNormal_MetalFlakes` → 底材 `Normal` |
| **手机酸蚀微晶 AG 玻璃 (`frosted_ag_glass`)** | **`0.18 – 0.30 mm`** 宏微距可辨酸蚀微晶（`etch_scale 3200–5200`, `flake_scale 5500–8000`） | 驱动 `Coat Normal`（`strength 0.09–0.14`）+ `0.58×` 次表层 `Base Normal` | `NG_DualNormal_MetalFlakes` + 精细 `Noise/Voronoi`（防 OIDN 糊成光滑塑料，且 T0/T1 极净无云雾） |
| **车漆 / 钢笔清漆橘皮 Orange Peel** | `0.5 – 3.0 mm` | 车身 `10–30 µm`；**`<15 cm` 笔杆 `<= 4 µm`** | 3D `TexNoise(Detail=1.5)` → **`Coat Normal`** |
| **精密喷砂阳极 (`anodized_beadblast`)** | 常规 `30–120 µm`；`<15 cm` 笔/表 `80–180 µm` | 常规 `20–50 µm`；**`<15 cm` 精密件 `<= 10 µm`** | 3D `Noise`/`Voronoi`（`scale >= 5000` 对象米制） |
| **哑光暗色 ABS 蚀纹与接触刮痕 (SPI D1/D2)** | 蚀纹 `0.8–1.2 mm`；稀疏刮痕仅限接触棱边 | **蚀纹 `8–18 µm`；刮沟 `8–20 µm`**（Linter 拦截 `> 30 µm`） | `Voronoi(SMOOTH_F1)` + 边缘门控双尺度旋转划痕（**漫反射发白 `= 0.0`**，靠掠射降糙 `-0.10..-0.16` 读出！） |
| **工业喷粉微齿 (`powder_coat_grain`)** | `0.4 mm` 细绸面微粒 | **`0.000015 m`（15 µm）** | `Noise` 凹凸 + `Roughness 0.30–0.36` + `0.485..0.515` 锐利薄唇掉漆（`×0.82` 零黑烟灰！） |
| **复古黑皱纹漆 (`crinkle_enamel`)** | **`0.4 – 0.7 mm`**（默认 `0.55 mm`） | `0.00009 – 0.00016 m` | 域扭曲反转 `Voronoi DISTANCE_TO_EDGE` + 连续 **3D `OBJECT_BOX`** 磨损打散 + `Raw Convex Edge` 凸边门控（薄唇 `×0.72`） |
| **瑞士鱼鳞纹 (`perlage`)** | **`2.2 mm` 单圆径**（`0.0088 m` 4×4 平铺） | **严禁接 `Bump`**（仅入 `Anisotropic Rotation`！） | `perlage_rotation`（锁 `Linear` 插值）+ `Anisotropic 0.88` |
| **外科手术级微划痕 (`scratch_*`)** | 宽 `10–40 µm`、长 `3–30 mm` | **`0.000005 – 0.000025 m`（5–25 µm）** | `micro_scratches` + `Bump.invert=True` + 门控在接触热点区 |
| **胶合板切边叠层 (`plywood_edge`)** | 单层 **`1.5 – 2.5 mm`** + 极薄酚醛胶缝 | `0.00006 – 0.00015 m` | 交替顺纹/端面木纤维 + 暗胶线 + 1D `WhiteNoise` 逐层明糙差 |
| **丝绒微绒毛 (`velvet_suede`)** | **`0.20 mm`** 微绒点阵 | **`0.00018 m`**（极柔和微颗粒） | 3D 细噪微绒 + `Facing^1.8` `0.42×` 核心变暗 + `Sheen 1.0` |
| **织物经纬纱线（亚麻/声学布）** | 纱径 `0.2 – 1.2 mm` | `0.00015 – 0.0004 m` | Poly Haven 实扫 + `PBR_AutoUV` + **经纬缝微 AO 压暗** |
| **粗陶粗砂微孔与拉坯环 (`unglazed_wabi_sabi`)** | **2 八度粗砂微孔 `0.15–0.55 mm`**（`2000`/`5400`）+ Z 轴拉坯环 `1.5–4 mm` | **粗砂 `0.00028 m`（`strength 0.75–0.82`）**；拉坯环 `0.00006–0.00012 m` | 双八度原生砂质微凹凸 + 暖信乐烧窑变 + 域扭曲聚团铁斑 + `34°` 掠射光 & `45°` 微轮廓光 |
| **全粒面真皮毛孔与荔枝纹** | 颗粒 `0.6–2.0 mm`、毛孔 `50–150 µm` | `0.00018 – 0.00045 m` | `leather_pores` 驱动**毛孔凹腔微 AO（`0.72..1.0`）+ 粗糙度反转** |
| **斜纹碳纤维织束** | 束宽 `1.5 – 3.0 mm` | `0.0001 – 0.0003 m`（位于光滑树脂之下） | `carbon_twill_mask` + `carbon_twill_normal`；`Coat Normal` 保持平整 |
