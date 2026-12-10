# 真实世界材质摩擦学与空间磨损区图谱（Tribology & Spatial Wear Zones，Skill `v1.3`）

> **商业 Lookdev 磨损铁律**：真实世界**不存在均匀遍布全模型的程序化划痕、水泥坑或脏迹**。旧化本质上是**材料摩擦学（Tribology）**与**人机结构空间叙事（Wear Storytelling）**的乘积——在连续 **3D 对象空间**（零 UV 缝一刀切！）的正确机械棱边与接触热点上施加物理方向正确、微米尺度克制的 `Roughness` 增减与极锐利薄唇掉漆，同时让**结构遮蔽区保持纯净对比**，才是照片级真实感的分水岭。

---

## 1. 材质级真实世界摩擦学与光学响应总表

### 1.1 反直觉物理铁律（严禁亮灰米粒划痕、宽黑烟灰边、UV 缝切口与平壁漆斑）
- **抛光打油 vs 真实暗色 ABS 微刮痕（v1.3 铁律）**：哑光塑胶（ABS/PC）与天然皮革在手指高频摩擦下形成 **Burnishing（打油发亮）**——**`Roughness` 显著下降（`-0.14..-0.28`）**、微颗粒凹凸衰减；而深炭黑 ABS（线性 `0.022–0.038`，模蚀纹 `8–18 µm`）的日常擦刮在真实光学中**绝不会产生漂浮在平墙上的亮灰/白色“米粒条”**！v1.3 对暗色 ABS 与 `Tier 0/1/2` 强制关闭漫反射发白（**`albedo lift = 0.0`**），刮痕以双旋转稀疏尺度严格门控于接触棱边/插口周（`clamp(edge*0.85 + contact_hotspot + 0.12*cluster)`），靠**掠射高光降糙（`-0.10..-0.16`, `>=0.10`）+ `8–20 µm` 内凹细沟**读出真实刮擦！
- **3D 连续打散 + 凸边门控 + 极细薄唇掉漆（v1.3 铁律）**：
  - `ALWAYS_3D_OBJECT_BOX_SLOTS = ("edge_wear_grunge", "impact_chips_dents", "chip_breakup")` **永远强制在 3D `OBJECT_BOX` 空间采样**（绝不走 2D UV，Linter 报 `WEAR_BREAKUP_UV_SEAM_RISK` ERROR），彻底根绝圆柱/旋转体上的垂直 UV 缝直线一刀切！
  - 凡 `wear_zones`（`proximity_part` / `hotspot_sphere`）带 `effect="edge_chip_metal"`，必须乘以 **`clamp(Raw_Convex_Edge * 1.45 + 0.22 * high_freq_chip_noise, 0, 1)`**，让掉漆严格沿着真实倒角与机械棱脊剥落，**绝不在平墙/光滑圆柱壁剥出大块油漆斑！**
  - 掉漆悬崖收紧至 **`0.485..0.515`**，边框压暗收紧为 **4 次方极细薄唇 `(4*m*(1-m))^4 * 0.35`**（喷粉 `×0.82` / 皱纹漆 `×0.72`），彻底根治圆倒角上的宽黑炭烟灰带！
- **微尺度真皮与古金双极对比**：苯胺真皮必须将毛孔凹腔压暗（`×0.72`）并反转粗糙度（凹孔 `0.63` vs 粒脊 `0.34`）；古雕金/青铜必须以凹腔 `AO` 驱动深棕氧化铜锈（`0.72`）对比抛亮凸脊（`0.14–0.22`）；**织物/丝绒/声学网布绝对禁止硬划痕与 `NG_AntiTile_VoronoiUV` 方块防平铺！**
- **旧化档位联动**：`Tier 0` 禁用全部磨损区；`Tier 1` 仅激活极轻掠射微痕（旗舰电子件 `smudge_strength <= 0.025` 零云雾斑）；`Tier 2` 激活核心人机热点与局部 `5–25 µm` 微划痕；`Tier 3` 全面展开 3D 连续凸边门控薄唇掉漆露底与重度缝隙包浆。

### 1.2 七大工业材质摩擦学与 25-Map 贴图栈对照表（v1.3 校准）

| 材质类别与工艺 | 主导摩擦学磨损机制（Real-World Tribology） | `Roughness` 变化与幅度 | Albedo / 光学偏移 | 微观物理尺度（µm / mm） | 25-Map 库推荐组合栈（`assets/manifest.json`） |
|---|---|---|---|---|---|
| **哑光工程塑料**<br>ABS / PC / PBT（按键圈、键帽、手柄握把） | **皮脂微抛光 Burnishing（打油发亮）**：皮脂作第三体介质压平 SPI D1/D2 微峰并填谷，散射转镜面反射 | **显著下降 $\downarrow$**<br>`-0.14 .. -0.28`<br>（下限钳位 `>= 0.08`） | 保持深炭黑 `0.022–0.038` 并略深（`×0.88..0.94`） | **原模蚀纹 `8–18 µm`** 被压平至 `< 5 µm`；热点 `8–35 mm` | `fingerprints_smudges` + `surface_roughness_var`（主面弱化原始微粒 Bump） |
| **工程塑料外棱边**<br>ABS / PC 壳体转角、USB 口周、摇杆环 | **真实接触棱边微刮沟（Edge-Gated Sleek Groove）**：仅在接触棱/口周产生极细掠射光滑划沟，**暗 ABS 零亮灰粉笔条！** | **掠射降糙 $\downarrow$**<br>`-0.10 .. -0.16`（`>=0.10`）；仅浅色硬撞略升 | **暗 ABS 与 T0–T2 漫反射发白强制 `= 0.0`**（彻底消灭米粒灰印章！） | **蚀纹 `8–18 µm`**；稀疏内凹细沟 **`8–20 µm`**；`pitting_strength` T1=`0.08`/T2=`0.18` | 双旋转稀疏边缘门控 `scratch_plastic_scuffs` (`invert=True`) + 克制 `pitting_micro_dents` + `micro_scratches` |
| **类肤涂层 / 弹性体**<br>Soft-Touch PU / TPE 手柄、旋钮 | **水解剥落（Hydrolysis Peeling）**：湿热/汗酸断链先发粘变亮，随后棱边起皮露偏深硬塑底材 | 发粘区 **$\downarrow -0.15$**<br>毛边 **$\uparrow +0.18$**<br>裸底 **$\downarrow$** | 剥落处显露偏深高光 ABS 基底 | 涂层厚 `15–40 µm`；剥落斑 `1–12 mm` | `edge_wear_grunge`（3D BOX）+ `oil_grime_streaks` + `fingerprints_smudges` |
| **阳极氧化 / 喷粉 / 皱纹漆 / 铸造金属** | **3D 连续打散 + 凸边门控锐利崩漆（Brittle Edge Spalling）** + **极细薄唇** + **缝隙腐蚀** | 露拉丝金属 **$\downarrow$**（`0.14–0.22`）<br>腐蚀/铜锈 **$\uparrow$**（`0.55–0.72`） | **`(4*m*(1-m))^4 * 0.35` 极细薄唇**（喷粉 `×0.82` / 皱纹漆 `×0.72`，零宽黑烟灰！）；裸金属现线性 $F_0$ | **`0.485..0.515` 锐利悬崖**；台阶 `0.00015 m`；划痕 `5–25 µm` | **3D `OBJECT_BOX`** `edge_wear_grunge` + `brushed_linear` + `micro_scratches` / `heavy_wear_scratches` + `pitting_micro_dents` + `oxidized_patina_mottle` |
| **精密钟表、古雕金与奢华金属**<br>316L/钛/18K 金/古金/钢笔 | **桌面微丝（Desk Diving）**、**套盖环（Posting Ring）**与**凹腔铜锈包浆**：表扣平行微丝；古雕凹缝暗棕氧化对比凸脊抛亮 | 金属微丝 **$\uparrow +0.08..0.18$**<br>古金凹腔 **$\uparrow 0.72$** vs 凸脊 `0.14–0.22` | 古金凹腔 `AO` 压至深棕（`Albedo ×0.14`, `Metallic 0.25`） | 桌面丝宽 `5–25 µm`；鱼鳞纹 **`2.2 mm`**；`<15 cm` 喷砂 `<= 10 µm` | `micro_scratches` + `impact_chips_dents` + `brushed_linear` + `wipe_marks_directional` + `fingerprints_smudges` |
| **汽车多层清漆与外饰**<br>20–50 µm 清漆、保险杠、下裙边 | **洗车太阳纹（Swirls）** + **拉手杯指甲弧** + **碎石崩漆** + **下裙边路泥喷砂** | 太阳纹/指甲 **$\uparrow +0.04..0.12$**<br>水渍/路泥 **$\uparrow +0.20..0.45$** | 崩漆露灰底漆/裸铁；水渍边缘泛矿物质白环 | 太阳纹深 `<1–3 µm`；指甲痕 `3–15 µm`；崩漆 `0.5–4 mm` | `swirl_marks_normal` (入 `Coat Normal`) + `micro_scratches` + `impact_chips_dents` + `water_spots_mineral` + `oil_grime_streaks` + `dust_speckle` |
| **软包织物 / 丝绒 / 圈圈呢 / 声学网布** | **马丁代尔磨损（Martindale）**：坐区/前缘**绒毛压倒（Nap Compression）**、**起球（Pilling）**与经纬缝微 AO 阴影；**绝对零硬划痕、禁用 Voronoi 方块防平铺！** | 倒毛区 **$\downarrow -0.05..-0.12$**<br>起球区 **$\uparrow +0.08..0.15$** | 丝绒 `Facing^1.8` `0.42×` 深宝石核；织物经纬缝微 AO 压暗（`0.58..1.0`） | 纱线 `0.2–1.2 mm`；丝绒微绒 `0.20 mm`；起球 `0.5–3.0 mm` | Poly Haven 实扫 PBR + `fabric_weave_height`/`normal` + `fabric_pilling_fuzz` + `dust_speckle`（**禁用任何 scratch 图！**） |
| **苯胺真皮 / 油蜡皮与头层皮** | **毛孔凹腔对比 + 双极包浆**：毛孔谷哑暗 vs 粒面温润；凸边弯折 **Pull-up 暖蜡泛浅**；高频手触 **Burnished 深色包浆** | **毛孔谷 `0.58–0.68`** vs **粒脊 `0.30–0.40`**；包浆 **$\downarrow -0.15..-0.25$** | 毛孔微 AO `×0.72..1.0`；弯折凸脊提亮泛暖；手触区深润 | 毛孔 `80–200 µm`；折纹 `0.2–1.5 mm`；包浆带 `2–15 cm` | `leather_pores` + `scratch_leather_creases` + `fingerprints_smudges` + `surface_roughness_var` + `dust_speckle` |
| **光学玻璃 / 蓝宝石与日化玻璃瓶** | **疏油层磨耗** + **极稀疏微丝（ISO 10110-7 Sleeks）**；酒/香瓶流水线**瓶肩与瓶跟环形擦伤（`height_band`）** | 油污 **$\uparrow +0.06..0.16$**<br>瓶肩/跟磨环 **$\uparrow +0.25..0.45$** | 蓝宝石 AR 克制 `102–118 nm`；瓶环半透白霜（自动禁金属露底与反照率发灰） | 光学微丝 **`2–6 µm`**；瓶环带宽 `4–18 mm` | `scratch_glass_sleeks` (`invert=True`) + `fingerprints_smudges` + `wipe_marks_directional` + `water_spots_mineral` |
| **实木清漆 / 胶合板与侘寂粗陶** | **木器**：优先 Poly Haven 实扫 + 扶手清漆磨穿/水环；**胶合板边**：交替纤维 + 暗酚醛胶缝；**粗陶**：底足磨痕 + 聚团窑灰斑 | 木漆磨穿/水雾 **$\uparrow +0.18..0.35$**<br>粗陶拉坯齿 `0.75–0.88` | 木漆白环乳白雾化；粗陶聚团窑灰（**禁均匀 Voronoi 波点！**） | 胶合板单层 `1.5–2.5 mm`；粗陶拉坯环 `60–120 µm` | Poly Haven 实扫木材 + `wood_grain_pores` + `water_spots_mineral` + `impact_chips_dents` + `dust_speckle` |

### 1.3 细分基材摩擦学差异（防“同类材料错套机制”）
- **ABS vs PBT vs PC 聚合物差异**：无定形 **ABS** 硬度低、易打油发亮，但模蚀纹本身极其细腻（`8–18 µm`），绝不可调出粗粝石膏质感；半结晶 **PBT** 抗打油耐磨，`burnish_shine` 权重降至 ABS 的 `30%–45%`；透明/高韧 **PC** 易留细云雾擦痕。
- **Type II 阳极氧化 vs 喷粉/皱纹漆**：Type II 阳极膜仅 `5–25 µm`；热固性喷粉与相机/显微镜皱纹漆（`40–120 µm`）呈**`0.04` 极锐利阶梯式脆性掉块**，必须配 `Chip Primer Border` 暗底漆边界与 `0.00015 m` 物理台阶 `Bump`。
- **苯胺/油蜡 Pull-up 皮 vs 涂饰修面皮**：苯胺真皮靠毛孔微 AO + 粗糙度反转 + 弯折暖浅 + 手触深色包浆建立真实感；汽车涂饰修面皮先磨光变亮，长期磨损后才局部掉漆露浅灰皮坯。
- **合成蓝宝石（Mohs 9）vs 钠钙玻璃瓶（Mohs 5.5）**：蓝宝石表镜几乎免疫划痕，仅留疏油层微油膜与极克制 `102–118 nm` AR 蓝晕；玻璃瓶用 **`height_band`** 建瓶肩/瓶跟双霜环。
- **丝绒/羊毛织物 vs 声学透声网布**：丝绒受压呈方向性倒毛色差与深宝石核心；声学网布属非抓握件，以 `PBR_AutoUV(cylinder)` 无缝实扫编织 + 经纬缝微 AO 为主，严禁加皮脂油光、硬划痕或 Voronoi 防平铺！

### 1.4 25-Map 缺陷贴图库按物理角色速查（`assets/textures/imperfections/`）

| 物理角色分类 | 精准贴图槽位名（全部 `Non-Color`） | 接入通道与 Cycles 5.2.1 强制规范 |
|---|---|---|
| **划痕与磨擦带** | `micro_scratches`、`heavy_wear_scratches`、`scratch_plastic_scuffs`、`scratch_glass_sleeks` | 入 `Bump.Height`（**必须 `Bump.invert = True`** 保白线向内凹陷）并联动调制 `Roughness` |
| **撞缺、微坑与掉漆遮罩** | `impact_chips_dents`、`pitting_micro_dents`、`edge_wear_grunge` | 前两者 `Bump.invert = True`（暗 ABS 上 `pitting_strength <= 0.18` 且 `<= 18 µm`）；`edge_wear_grunge` 驱动 `0.04` 锐利掉漆与 `Chip Primer Border` |
| **皮脂、水渍、擦痕与浮灰** | `fingerprints_smudges`、`wipe_marks_directional`、`water_spots_mineral`、`oil_grime_streaks`、`dust_speckle`、`oxidized_patina_mottle`、`surface_roughness_var` | 仅调制 `Roughness` / `Albedo` / `Diffuse BSDF` 浮灰权重；`surface_roughness_var` 严禁在方向性织物上呈粗块覆盖 |
| **皮革与织物微肌理/起球** | `leather_pores`、`scratch_leather_creases`、`fabric_weave_height`、`fabric_weave_normal`、`fabric_pilling_fuzz` | `fabric_weave_normal` 必走 UV / `PBR_AutoUV` 或 `NG_Triplanar_Normal_Reorient`；**`scratch_leather_creases` 仅用于真皮** |
| **木材与精密金属/碳纤基底** | `wood_grain_pores`、`brushed_linear`、`perlage_rotation`、`carbon_twill_mask`、`carbon_twill_normal` | `perlage_rotation` 锁 **`Linear` + `2.2 mm`（`0.0088 m`）** 且**仅入 `Anisotropic Rotation`**；`carbon_twill_normal` 解耦 `Coat Normal` |
| **汽车清漆太阳纹法线** | `swirl_marks_normal` | 仅限 `Tier 2+` 接 **`Coat Normal`**（链式保留橘皮） |

---

## 2. 产品结构空间磨损热点图谱（Spatial Wear-Zone Atlas）

### 2.1 五大真实空间分布律
1. **人机接触热点（Ergonomic Contact）**：手掌、拇指、臀腿、手腕重复施压区 → **优先发生 `burnish_shine` / 皮脂压实 / 皮革深色包浆**。
2. **插拔与运动零件边界（Active Part Interface）**：按键孔环、USB-C/充电口、旋钮根部、表带生耳、脚架孔、笔帽卡口 → **窄带环状磨损（`proximity_part`，`4–25 mm`）**。
3. **高曲率暴露外棱（Convex Turning Edges）**：易与桌面/包袋/拉链发生线接触 → **`plastic_scuff_whiten` / `edge_chip_metal` / 磕碰凹缺**。
4. **重力与滞水顶面（Gravity Upward Surfaces）**：水平朝上面（`Normal.Z > 0.6`）→ **零镜面浮灰（`Diffuse BSDF`）、矿物质水渍、洗车太阳纹**。
5. **底缘接触与结构遮蔽留白（Ground Contact vs Pristine Recess）**：靠地/流水线底缘产生高度渐变或窄环磨损；**平直非手触主面、凹陷铭牌槽、内侧死角必须保持相对纯净**，以反衬磨损热点的真实可信度！

### 2.2 九大商业产品原型「高频磨损热点 vs 结构遮蔽纯净区」地图

| 产品原型 | 高频磨损热点（High-Wear Hotspots & 对应物理机制） | 结构遮蔽纯净区（Protected Pristine Zones） |
|---|---|---|
| **1. 游戏手柄 / 键盘 / 鼠标** | • **按键周围塑胶圈 & 键帽高频键**：`burnish_shine` 打油发亮 + 键缝皮脂积垢<br>• **摇杆限位环**：克制 `plastic_scuff_whiten` 环状磨痕<br>• **左右握把掌心区 & 扳机指腹**：非对称宽幅 `burnish_shine` + `fingerprints_smudges`<br>• **外轮廓分模棱边**：克制 `plastic_scuff_whiten`；合模缝 `crevice_dust_grime` | • 上壳中央平坦 Logo 区与指示灯周边<br>• 背面电池盖凹陷区与深螺丝孔内壁<br>• 扳机键内侧手指够不到的阴影凹腔 |
| **2. 专业相机 / 镜头 / 笔电 / 工业机箱** | • **USB-C / 前置接口周边倒角 & 脚架孔**：插拔微刮痕 `linear_scratches`（`8–20 µm`）+ 金属边框 `edge_chip_metal`<br>• **背带挂耳 & 喷粉外棱**：`0.04` 极锐利暗底漆掉漆露拉丝铝/黄铜<br>• **对焦滚花棱峰 & 拇指托**：边缘抛亮 + `burnish_shine` | • 热靴插槽内部底面、USB 面板平坦非接触区（保持深炭黑 `0.022–0.038` 与 `8–18 µm` 细蚀纹！）<br>• 镜头消光内筒（`optical_black_baffle`）与镜片中心 |
| **3. 机械腕表与高档钢笔** | • **腕表表扣 & 6 点位表带节**：定向平行 `linear_scratches`<br>• **外圈倒角 & 护肩表冠棱**：`impact_chips_dents` 微磕缺与抛亮<br>• **钢笔笔尾套盖环（`height_band`）& 握笔区**：笔帽唇口雾环 + 指腹 `burnish_shine` | • 表耳内侧背面、蓝宝石表镜内侧与表盘、12 点位近表耳上节<br>• 钢笔笔帽覆盖的笔杆中段与螺纹内槽 |
| **4. 汽车整车外观与内饰** | • **车门拉手杯凹槽**：弧形指甲刮痕；**机盖前缘**：碎石崩漆坑<br>• **水平车顶/引擎盖**：洗车太阳纹与水渍；**下裙边/轮拱**：`height_gradient` 路泥喷砂<br>• **方向盘 9/3 点位**：`burnish_shine`；座椅侧翼 `scratch_leather_creases` | • 车门中部垂直大平面（高光最干净）<br>• 门框密封胶条遮挡内侧与高位侧窗中心 |
| **5. 软包沙发 / 椅子与皮具箱包** | • **坐垫前缘瀑布边 & 中心坐区**：织物 `fabric_nap_pilling` 倒毛起球；皮革 Pull-up 泛浅<br>• **扶手顶面 & 头枕**：皮革深色 `burnish_shine` 包浆或织物微暗压平<br>• **滚边与缝线凹谷**：`crevice_dust_grime` 积尘 | • 沙发背靠下半部、坐垫底面与外侧立面<br>• 翻盖扣下方遮盖的原始皮面<br>• **全织物区严禁任何硬划痕** |
| **6. 玻璃瓶罐与高奢美妆包装** | • **瓶肩最宽圈 & 瓶跟倒角圈**：流水线双水平环形霜化擦伤（**`height_band`**）<br>• **瓶口螺纹/压泵颈部**：`proximity_part` 拧开微痕；**瓶身手握区**：掠射 `fingerprints_smudges` | • 瓶底内凹区（Punt）与内凹贴标腰身段（受凸肩跟保护保持晶透）<br>• 瓶盖顶面非旋转边缘 |
| **7. 木质家具与陶瓷/粗陶器皿** | • **木椅前缘与扶手顶**：清漆磨穿露哑原木；**水平桌面**：杯底水环；**桌腿底部 `0–12 cm`**：`height_gradient` 踢痕<br>• **陶瓷无釉底足圈**：底缘磨痕；**口沿**：极稀疏微崩釉 | • 桌面底面、椅背内侧横撑与榫卯遮蔽面<br>• 瓷器中腹光洁釉面 |
| **8. 铸造工业器械 / 复古显微镜** | • **外露皱纹漆棱边 & 调焦旋钮棱**：`0.04` 极锐利暗底漆 `edge_chip_metal` 露拉丝黄铜 + `5–25 µm` 细划痕<br>• **螺栓/物镜接缝**：`proximity_part` 氧化斑与油泥<br>• **朝上载物台边缘**：零镜面浮灰 + 手触油光 | • 下沉式铭牌凹腔、朝下遮蔽底座<br>• 皱纹漆平坦背腹区（保持纯正漆黑 `0.014–0.022` 与 `0.55 mm` 紧致绸面细脊！） |
| **9. 头戴耳机与声学织网音箱** | • **耳罩内侧真皮折皱**：汗油包浆 + 细折痕；**按键外圈**：`burnish_shine`<br>• **金属滑轨与转轴**：定向 `linear_scratches` | • **声学网布中心面**（实扫编织 + `PBR_AutoUV(cylinder)` + 经纬缝微 AO，**严禁划痕/掉漆/Voronoi 方块！**） |

### 2.3 惯用不对称律与 `wear_tier (0–3)` 空间强度标定
- **人类习惯不对称（Asymmetry of Habit）**：配置对称 `hotspot_sphere` 时应刻意引入 **`1.0 : 0.60–0.80`** 权重差或轻微位置偏移，打破 CG 对称感。
- **分档位 `wear_zones` 激活纪律**：

| `wear_tier` | 允许激活的 `zone_type` & `effect` | 建议 `strength` 区间 | 留白纯净面积下限 |
|---:|---|---|---:|
| **`0` (`pristine`)** | **全部关闭**（`wear_zones: []`）；仅保留工艺微纹与 `Bevel` 高光 | `0.0` | `100%` |
| **`1` (`studio_handling`)** | 仅主手触 `hotspot_sphere` / `proximity_part` 的克制 `burnish_shine` 与浅 `concave_crevice` | `0.15 – 0.35` | `>= 80%` |
| **`2` (`authentic_used`)** | 完整人机 `proximity_part` + `hotspot_sphere` + 局部 `convex_edge` / `linear_scratches` / `fabric_nap_pilling` / `height_band` / `gravity_up` | `0.35 – 0.72` | `55% – 75%` |
| **`3` (`heavy_weathered`)** | 全套 7 类空间原语协同（含 `0.04` 锐利 `edge_chip_metal` + 暗底漆圈、重度 `crevice_dust_grime`、`height_gradient`/`height_band`） | `0.60 – 0.95` | `30% – 50%` |

---

## 3. Phase 1.5：AI 自主空间磨损分析清单（Autonomous Spatial Analysis）

### 3.1 读取 `audit_scene()` 空间遥测的 5 步自主决策流
1. **读取包围盒与尺度（`bbox_min` / `bbox_max` / `bbox_center` / `dims`）**：确定产品朝向与真实米制尺寸，所有 `hotspot_sphere.center`、`height_gradient` 与 `height_band` 必须由 `bbox` 精确推算。
2. **解析零件邻接关系（`adjacent_parts` 与 `gap_m` / `contact_center`）**：凡按键、摇杆、旋钮、USB/充电口、拉手、表冠、脚架孔、挂耳、螺栓贴合主壳，立即规划 **`proximity_part`**（稀疏 N-gon 面板改用 `hotspot_sphere`）。
3. **叠加人机工学与重力热点（`hotspot_sphere` / `gravity_up` / `height_gradient` / `height_band`）**：结合第 2 节原型图谱并施加非对称权重。
4. **匹配 `scratch_profile` 与 `effect` 物理方向**：确认每个区 `Roughness` 方向（降糙 `burnish_shine` vs 升糙刮擦/积尘），核查材质禁忌（如 `fabric_wear` 零硬划痕、暗 ABS `Bump <= 18 µm`）。
5. **留白验证（Pristine Contrast Check）**：Phase 5 用 `render_solo_mask(..., mask_keyword="Wear_Zones_Mask")` 审查 `Wear_Zones_Mask` AOV！

**`adjacent_parts` 零件语义 → 空间磨损区自动映射表**：

| `adjacent_parts` 语义关键词 / 零件角色 | 目标承载体 | 推荐 `zone_type` + `effect` | 建议 `max_dist_m` |
|---|---|---|---|
| `Btn / Key / Trigger / DPad / Switch`（按键开关） | 塑胶/金属主壳 | `proximity_part` + `burnish_shine`（兼 `crevice_dust_grime`） | `0.006 – 0.012 m` |
| `Stick / Joystick / Thumbstick`（摇杆限位环） | 塑胶面板 | `proximity_part` + `plastic_scuff_whiten` | `0.004 – 0.008 m` |
| `USB / Port / Charge / Jack / Tripod / Mount`（插口/脚架） | 阳极金属/ABS 面板 | `proximity_part` + `linear_scratches`（金属 `Tier 3` 叠 `edge_chip_metal`） | `0.005 – 0.014 m` |
| `Knob / Dial / Crown / Lug / Handle / Clip / Cap`（旋钮/挂耳/拉手/笔帽） | 机身/表壳/门板/笔杆 | `proximity_part` + `linear_scratches` 或 `edge_chip_metal` | `0.012 – 0.028 m` |
| `Screw / Bolt / Rivet / Fastener`（异种金属紧固件） | 铸造/工业金属壳 | `proximity_part` + `crevice_dust_grime`（叠氧化斑/油泥） | `0.004 – 0.010 m` |

### 3.2 七大空间遮罩原语（`zone_type`）与参数规范

| `zone_type` | 底层 Cycles 5.2.1 驱动原语 | 关键参数与真实米制参考值 | 典型应用场景 |
|---|---|---|---|
| `convex_edge` | `NG_CAD_Curvature_AO_Mask`（`v1.3`）紧致 `Convex AO Distance` + `Raw Convex Edge` + `0.485..0.515` 悬崖 + 4 次方极细 `Chip Primer Border` | `strength` (`0.25–0.85`)；依赖真实米制 `bevel_radius_m`；磨损打散强制 **3D `OBJECT_BOX`** | 机壳外转角微擦伤、喷粉/阳极/皱纹漆棱边薄唇掉漆、表圈棱边 |
| `concave_crevice` | `NG_CAD_Curvature_AO_Mask` 宽域 `Concave AO Distance` + `dust_speckle`/`oil_grime_streaks` | `strength` (`0.20–0.80`)；仅收敛于夹角 `< 90°` 内缝 | 合模缝皮脂污垢、按键凹槽、螺栓根部、沙发滚边缝 |
| `proximity_part` | `pbr_core.add_wear_proximity_attribute()`（GeoNodes `Proximity(FACES)` → `StoreNamedAttribute`，自动防双向 Depsgraph 环） | `source_objects`（邻接零件名列表）、`max_dist_m`：按键/USB/螺丝 `0.004–0.012 m`；旋钮/拉手/挂耳 `0.015–0.030 m` | 按键环打油、USB-C 插拔刮痕、脚架孔/挂耳磨损、笔帽套环、螺栓锈圈 |
| `hotspot_sphere` | `NG_Spatial_Hotspot_Mask`（3D 噪声扭曲有机椭球，**必开 `Noise Warp > 0` 防死板正圆！**） | `center` `[x,y,z]`、`radius_xyz` `[rx,ry,rz]`（由 `bbox` 推导）、`use_object_space`/`noise_scale`/`noise_warp`/`sharpness`/`normal_z_bias` | 手柄握把、屏幕拇指滑区、车门拉手杯、表扣 6 点位、沙发坐区/扶手顶 |
| `height_gradient` | 世界/物体空间单向 Z 高度渐变 + 有机噪点打散 | `z_min`、`z_max`（参考 `bbox_min[2]..bbox_max[2]`） | 汽车下裙边路泥、椅腿底踢痕、陶瓷底足圈 |
| **`height_band`** | 世界/物体空间**双向衰减窄带水平环**（或 `height_gradient` 设 `band: true`）+ 有机打散 | `z_min`、`z_max`（精准限定环形上下界） | 玻璃瓶肩/瓶跟双流水线磨环、钢笔笔尾套盖环 |
| `gravity_up` | `Geometry.Normal.Z` 向上法线偏置 + 有机噪声衰减 | `strength` (`0.15–0.70`)；严禁覆盖垂直面与朝下面 | 桌面杯底水环、车顶太阳纹与水渍、工业顶面零镜面浮灰 |

### 3.3 六大物理磨损效果（`effect`）调制逻辑与红线（v1.3 更新）

| `effect` | 物理着色器调制方向（`pbr_builders.py` 实现规范） | 适用材质 | 绝对禁忌 |
|---|---|---|---|
| `burnish_shine` | 遮罩 × `fingerprints_smudges`/噪点 → **`Roughness` 降低（`-0.14..-0.28`, `>=0.08`）**、Albedo 略深（`×0.88..0.94`）、衰减该区微颗粒 Bump | 哑光塑料（ABS/PC）、软触层、天然皮革、木扶手 | 禁用于镜面玻璃与金属镜面（本已低糙） |
| `plastic_scuff_whiten` | 严格门控于接触棱边/插口周：**暗 ABS 与 Tier 0/1/2 漫反射发白强制 `= 0.0`（零亮灰米粒划痕！）**，通过**掠射高光降糙（`-0.10..-0.16`, `>=0.10`）+ `8–20 µm` 稀疏内凹细沟（`Bump.invert=True`）**读出真实刮擦 | ABS/PC/PBT 外壳棱边、摇杆环、USB 口周 | 禁用于裸金属、透明玻璃与织物；严禁全平面均匀撒亮灰米粒条！ |
| `edge_chip_metal` | **3D `OBJECT_BOX` 连续打散** + 区域自动经 **`Raw Convex Edge` 凸边门控（`zone * clamp(Raw_Convex_Edge*1.45 + 0.22*noise, 0, 1)`，零平壁漆斑！）** + **`0.485..0.515` 悬崖 + `(4*m*(1-m))^4 * 0.35` 极细薄唇（喷粉 `×0.82` / 皱纹漆 `×0.72`，零黑烟灰带！）** + `0.00015 m` 物理台阶露拉丝金属 | 阳极氧化铝、烤漆/喷粉/皱纹漆金属、车漆碎石崩口 | 禁用于均质未涂漆塑料、玻璃、皮革与织物；严禁 2D UV 采样磨损图、平壁剥大块漆或宽黑烟灰边框！ |
| `linear_scratches` | 将 `micro_scratches` / `heavy_wear_scratches` / `scratch_glass_sleeks`（`Bump.invert=True`, `5–25 µm`）严格门控在目标区内，主面保持零划痕 | 端口周边、表扣/表带、拉手杯、脚架孔、玻璃瓶环/极细微丝 | **严禁用于织物/丝绒/圈圈呢/声学网布！** |
| `crevice_dust_grime` | 凹缝内定向叠加零镜面 `Diffuse BSDF` 浮灰（`dust_speckle`）或深色油泥/氧化斑（`oil_grime_streaks` / `oxidized_patina_mottle`） | 所有多零件合模缝、按键孔缝、滚边、螺栓缝、顶面浮灰 | 浮灰层严禁走高光通道（必用零镜面 `Diffuse BSDF`） |
| `fabric_nap_pilling` | 门控 `fabric_pilling_fuzz` 驱动微粗糙度、绒毛 `Sheen` 衰减与倒毛压平明暗对比 | 沙发织物、丝绒、圈圈呢、毛毡、声学织网 | 严禁混入硬划痕、高镜面油光或 `NG_AntiTile_VoronoiUV` |

### 3.4 多产品 `material_spec.json -> wear_zones` 标杆范例（`wear_tier = 2`）

**案例 A — 深炭黑哑光 ABS 游戏手柄主壳**（按键环打油 + 摇杆环克制擦伤 + 非对称双握把 + 外棱微擦伤 + 合模缝积垢）：
```json
"wear_zones": [
  { "zone_type": "proximity_part", "effect": "burnish_shine", "strength": 0.72,
    "source_objects": ["Btn_A", "Btn_B", "Btn_X", "Btn_Y", "DPad"], "max_dist_m": 0.010 },
  { "zone_type": "proximity_part", "effect": "plastic_scuff_whiten", "strength": 0.50,
    "source_objects": ["Stick_L", "Stick_R"], "max_dist_m": 0.006 },
  { "zone_type": "hotspot_sphere", "effect": "burnish_shine", "strength": 0.68,
    "center": [0.058, -0.022, 0.018], "radius_xyz": [0.024, 0.038, 0.022] },
  { "zone_type": "hotspot_sphere", "effect": "burnish_shine", "strength": 0.50,
    "center": [-0.058, -0.024, 0.018], "radius_xyz": [0.023, 0.036, 0.022] },
  { "zone_type": "convex_edge", "effect": "plastic_scuff_whiten", "strength": 0.42 },
  { "zone_type": "concave_crevice", "effect": "crevice_dust_grime", "strength": 0.50 }
]
```

**案例 B — 喷粉烤漆/阳极铝机箱与相机机身**（接口/挂耳刮痕 + 外棱暗底漆锐利露铝 + 拇指区微油膜 + 缝隙微尘）：
```json
"wear_zones": [
  { "zone_type": "proximity_part", "effect": "linear_scratches", "strength": 0.65,
    "source_objects": ["Port_USBC", "Tripod_Mount", "Strap_Lug_L", "Strap_Lug_R"], "max_dist_m": 0.012 },
  { "zone_type": "convex_edge", "effect": "edge_chip_metal", "strength": 0.55 },
  { "zone_type": "hotspot_sphere", "effect": "burnish_shine", "strength": 0.35,
    "center": [0.042, -0.018, 0.055], "radius_xyz": [0.018, 0.012, 0.016] },
  { "zone_type": "concave_crevice", "effect": "crevice_dust_grime", "strength": 0.40 }
]
```

**案例 C — 亚麻/丝绒软包沙发坐垫**（坐区绒毛压扁起球 + 滚边缝积灰；**严格零硬划痕、禁 Voronoi 防平铺**）：
```json
"wear_zones": [
  { "zone_type": "hotspot_sphere", "effect": "fabric_nap_pilling", "strength": 0.62,
    "center": [0.0, -0.08, 0.44], "radius_xyz": [0.32, 0.24, 0.10] },
  { "zone_type": "concave_crevice", "effect": "crevice_dust_grime", "strength": 0.38 }
]
```

**案例 D — 日化/酒类玻璃瓶**（由 `bbox_min[2]..bbox_max[2]` 推导瓶跟与瓶肩双窄带 **`height_band`** 擦伤环 + 瓶口邻接微痕 + 瓶肩轻尘；凹腰贴标区晶透留白，配合 `studio_rig="beverage_backlit"` 验收）：
```json
"wear_zones": [
  { "zone_type": "height_band", "effect": "linear_scratches", "strength": 0.42,
    "z_min": 0.008, "z_max": 0.024 },
  { "zone_type": "height_band", "effect": "linear_scratches", "strength": 0.38,
    "z_min": 0.148, "z_max": 0.166 },
  { "zone_type": "proximity_part", "effect": "linear_scratches", "strength": 0.30,
    "source_objects": ["Bottle_Cap"], "max_dist_m": 0.008 },
  { "zone_type": "gravity_up", "effect": "crevice_dust_grime", "strength": 0.25 }
]
```

### 3.5 Phase 5 `Wear_Zones_Mask` Solo 验收门控与 8 大反模式否决红线（v1.3）
在 Phase 5 必须调用 `render_solo_mask(mat, mask_keyword="Wear_Zones_Mask")` 与 `mask_keyword="Convex Wear Mask"` 输出黑白 AOV 遮罩并用 `read_file` 肉眼审查，**命中以下任意一条立即退回 Phase 1.5/4 返工**：
1. ❌ **全模型均匀灰蒙或遍布划痕**：平直遮蔽主面未保持纯黑留白，丧失空间叙事反差。
2. ❌ **哑光塑料/皮革手触区粗糙度反向飙升**：按键圈/握把/扶手误用增糙划痕代替 `burnish_shine` 打油降糙。
3. ❌ **出现死板几何正球/硬圆切边**：`hotspot_sphere` 未开启充分 `Noise Warp` 或 `Sharpness` 过硬。
4. ❌ **织物/丝绒/声学网布出现硬划痕、掉漆或 Voronoi 方块拼布**：违规接入 `linear_scratches` / `edge_chip_metal` / `NG_AntiTile_VoronoiUV`。
5. ❌ **浮灰层在掠射角泛塑料反光**：积灰误走 `Principled` 默认高光通道，未隔离至零镜面 `Diffuse BSDF`。
6. ❌ **暗色 ABS 呈灰水泥颗粒或亮灰米粒划痕印章**：`Bump.Distance > 30 µm`、反照率洗灰 `> 0.09`、未门控平墙划痕或漫反射发白 `> 0.0`。
7. ❌ **喷粉/皱纹漆掉漆现宽黑烟灰带或喷枪银雾**：`Chip Primer Border` 未收紧至 4 次方极细薄唇（`0.485..0.515`, `0.82`/`0.72`）或缺少 `0.00015 m` 台阶。
8. ❌ **圆柱/旋转体掉漆现笔直垂直 UV 缝一刀切，或平墙剥出大块油漆斑**：磨损打散图未走 3D `OBJECT_BOX`（触发 `WEAR_BREAKUP_UV_SEAM_RISK` ERROR），或 `edge_chip_metal` 区域未走 `Raw Convex Edge` 凸边门控！

---

## 4. 权威摩擦学与工业标准参考源
1. **聚合物打油与应力发白摩擦学**：ABS/PBT 键帽微抛光（Micro-Burnishing & Asperity Flattening）与皮脂第三体介质研究；SPI D1/D2 模面细蚀纹计量与 PC/ABS 银纹空化（Crazing）及环境应力开裂（ESC）研究。
2. **阳极氧化与涂层失效**：**MIL-A-8625** Type II/III 硫酸阳极氧化 $\text{Al}_2\text{O}_3$（`5–25 µm`）边缘脆性微剥落（Edge Spalling / Brassing）；热固性喷粉与复古皱纹漆脆裂阶梯与底漆边界失效机理；聚酯型 PU 类肤涂层湿热水解断链机制。
3. **汽车清漆与光学计量标准**：Factory Automotive Clearcoat（`20–50 µm`）微米级损伤计量；**ISO 10110-7 / -8** 光学玻璃与蓝宝石表面微丝（Sleeks `µm`）及微粗糙度公差；**ASTM F735** 疏油氟硅烷涂层耐磨测试。
4. **玻璃包装、织物、皮革与木陶实证**：Corning / Emhart Glass / Solenis 玻璃瓶流水线瓶肩与瓶跟环形擦伤（Shoulder & Heel Scuffing）；**ISO 12947 Martindale** 织物耐磨/起球/绒毛压扁评估；油蜡 Pull-up 苯胺皮毛孔对比与包浆机理；清漆水环发白（Moisture Blush）与无釉陶瓷底足圈磨损机制；Allegorithmic / Adobe Substance PBR 空间叙事磨损方法论。
