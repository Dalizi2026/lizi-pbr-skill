# 03 · Mode A：单张参考照片材质反推指南（v2.1.0）

> 零 `study.json`、零 SHA-256 指纹锁、零强制多文件报告。用 4 步物理拆解 + `pf.photo()` 三簇色域/表面光泽/氛围诊断，把单张实拍照片精准翻译为 Blender 5.2.1 分层 PBR 着色器。

## 1. 四步反推流程

### Step 1｜三簇色域、表面光泽、布光氛围与周期量测（`pf.photo()`）
在纯 Python 或 Blender 内直接运行，自动剔除高光溢出（`>=249`）与死黑阴影（`<12`）：
```python
import pbr_skill as pf

rep = pf.photo(
    "ref.jpg",
    regions={"main_body": [0.25, 0.30, 0.55, 0.60], "trim": [0.60, 0.40, 0.72, 0.55]},
    periodic=True,  # 开启 2D FFT 提取编织/滚花/斜纹周期与主轴角
)
```
关键读数与防失真门控：
- **`color_clusters`（3 簇 k-means 主/次/点缀色 + 面积占比）与 `chroma_guard`**：
  - 按面积降序返回 `base`、`secondary`、`sparse_accent` 的 `area_pct`、`hex`、`approx_linear_rgb` 与 `saturation`，彻底杜绝「单一平均色把窑变陶/大理石/双色皮糊成灰棕泥」的问题！
  - 若 `chroma_guard == "neutral_low_chroma_do_not_hallucinate_vivid_veins"`（`max_saturation < 0.25`），**严禁凭空臆造鲜橙/亮金/高饱和脉纹或色斑**，严格停留在实测簇色域内。
- **`surface_finish_hint`（区分平整清漆 vs 哑面）**：
  - 若读数为 **`clearcoat_smooth_over_pattern`**（纹理底色上出现窄尖锐镜面高光峰，如亮光碳纤维/清漆实木/釉面陶），必须启用光滑清漆层（`Coat Weight=1.0, Coat Roughness=0.02–0.05`）且**保持 `Coat Normal` 完全平整断开**！
  - `glossy_specular` / `satin_sheen` / `matte_diffuse` 直接对应目标粗糙度与镜面强度区间。
- **`scene_mood`（参考图氛围、满幅材质色卡识别与起步影棚建议）**：
  - 返回 `is_material_swatch`、`backdrop_tone`（`bright`/`mid`/`dark`）、`color_temp`（`warm`/`neutral`/`cool`）、`suggested_rig` 与 `suggested_surface`。
  - **满幅色卡识别（v2.1.0）**：若原图是铺满画面的平拍材质样本（`is_material_swatch == True`，如浅原木橡木、浅色石材/织物），当平均亮度 `>= 112` 时自动建议 `editorial_bright`（`warm_limestone` / `clean_paper`），**严禁给浅色原木/浅陶强行套暗黑灰炭台面！**
  - **绝对禁止场景氛围错配**：暖调粗陶/手工艺用 `wabi_mineral` 或 `editorial_bright`，白桌全黑相机用 `editorial_bright`（绝不塞进黑棚！），暖调皮革绝不配冷死黑暗室。
- **`local_signal` 与 `surface_contrast_hint`**：
  - 若读数为 **`smooth_patina_low_noise`**，严禁堆砌中频斑驳噪点（干可可粉/砂纸感）——保住大块平静色区 + 连续手握/脊面抛光高光带（`R 0.28–0.42`）与凹缝死哑（`R 0.78–0.92`）。
- **`pattern_hints`（`axis_deg`, `period_px`）**：务必在原图裁片上肉眼确认 `axis_deg` 确实对应真实编织/滚花行向。

### Step 2｜剥离光照、反光与固有色（并优先查 2K 扫描）
- **绝对禁令**：严禁把原参考照片直接投影映射为 `Base Color`，也严禁把柔光箱高光条或环境阴影烘进贴图。
- **旧化漆锈 / 真皮 / 针织 / 木石优先真 2K 扫描（v2.1.0 铁律）**：参考图若是旧化剥落漆锈（如绿漆锈钢）、真皮、针织布、大理石、实木或灰泥，**务必第一步调用 `pf.fetch_scan(query)` 拉取真实 2K 摄影测量扫描集**，再用 `HueSaturation` / `RGB Curves` 精准对齐 `color_clusters`（**严禁仅靠光滑程序噪声 + 斜线贴纸划痕硬凑漆锈或皮革**，禁平色 `MULTIPLY` 洗白对比，禁大理石用 Voronoi 多边形或皮革用未扭曲未倒圆的生硬 `DISTANCE_TO_EDGE`！工业压纹相机饰皮请用 `NG_LeatherGrain_Embossed` 浅浮雕 `0.08–0.14mm`）。
- **重度旧化烤漆 / 鼓包漆锈与五金年龄一致（v2.1.0）**：面对重度风化油漆钢件、鼓包烤漆或剥落锈蚀（如老旧绿漆提灯），必须同时做到三点：
  1. **真 2K 扫描 + 足够深度的物理浮雕**：用 `pf.fetch_scan()` 取实拍锈漆贴图并配 **`Bump Distance = 0.0006–0.0012 m`, `Strength = 0.60–0.75`** 叠加污垢/包浆粗糙度起伏（**严禁过度压扁成 `0.2 mm` 平滑涂装！**）。
  2. **侧向掠射主光**：用 `textile_raking` 或侧向掠射硬柔主光，让掠射投影把每一块鼓漆、锈脊和坑洼立体雕刻出来。
  3. **全机子零件包浆年龄一致**：若主体壳体已重度锈蚀，分槽出来的提手丝架、灯盖、领环、黄铜旋钮与紧固件**必须同步做暗哑氧化包浆与积垢**（`Roughness 0.42–0.65` + `oxidized_patina_mottle` 或同款锈漆），**严禁把崭新刺眼的亮金黄铜五金装在斑驳老旧的锈蚀机身上！**
- **单槽多件拓扑先分岛**：遇到单材质槽的机械/灯具白模（如 `Lantern_Metal_Body`、`Lamp_Metal`），先检查连通网格孤岛并把提手丝架、护笼、旋钮、紧固件分槽为匹配的旧化金属/氧化铜，绝不整机刷成同一套涂装。
- **相机镜头与高反金属**：光学镜头一律用 `NG_OpticalLens_AR` + `pf.exclude_lens_glare(lenses)`；金属反光发白或死黑时用 `pf.probe_reflection(u, v)` + `pf.place_reflection_card(prb, mode="shade"|"strip"|"lens")` 精确调反射环境。
- **多区域留出复核**：调整主区域色相/粗糙度时同步核查邻接配件，避免修 A 坏 B。

### Step 3｜按真实物理尺度与相机 Nyquist 设定纹距（`pf.pitch()`）
先用 `pf.inspect()` 取得目标零件毫米尺寸与相机 `mm_per_px`：
```python
p = pf.pitch(span_mm=42.0, periods=36, direction_mm_per_px=0.14, circumference=True)
# 若 p["under_nyquist"] 为 True，单个纹路 < 2 px，应呈现集合粗糙度而非错误放大物理纹距！
```
方向性纹理统一采用 `pf.fix_uv()` 的 `1.0 UV = 1.0 m` 物理比例按真实 repeat 换算。

### Step 4｜循证痕迹（零臆造）
- 保住大面积完好主面和 `factory_micro` 工艺微公差。
- 仅当照片明确可见局部磨损、锈蚀或握持打油，且符合受力逻辑时，才用 `pf.add_contact_wear()` / `pbr_wear` 落位；照片没有的痕迹一律不加。

---

## 2. 首图对照参考：单轴快速纠偏表

| 肉眼偏差 | 根因 | 精准单轴修正 |
|---|---|---|
| 碳纤/车漆表面坑洼像裸布 | 编织法线误连进 `Coat Normal` | 断开 `Coat Normal`（改用 `NG_CarbonWeave_Clearcoat`），底纹只连 `Base Normal` |
| 镜头泛灰雾或泛粉红 | 未排除顶灯眩光、内瞳太亮或 `4*n*d ≈ 607nm` | 换 `NG_OpticalLens_AR`（内瞳 `0.002`）+ `pf.exclude_lens_glare(lenses)` |
| 黑色机身/轮胎发棕或发灰 | 暖色漫射灯污染或底色被人为抬高到 `>0.02` | 切 `neutral_commercial`；黑皮 `0.003–0.012`、轮胎 `NG_VulcanizedRubber(0.016)` |
| 皮革起孤立疙瘩、泡棉鼓包或肩带纹过粗 | 用了孤立 `SMOOTH_F1`、三通道锁死颗粒遮罩、浮雕超 16% 颗粒距或窄带横向 `<10` 颗 | 软粒包鞋换 `NG_LeatherGrain_Soft`（`0.10–0.18mm` 连续咬合解耦）；相机压纹换 `NG_LeatherGrain_Embossed`（`0.08–0.14mm`）；肩带/表带/马具革换 `NG_LeatherGrain_Smooth`（`Scale 1400–2400`, `0.03–0.07mm`） |
| 大理石像长颈鹿斑或冒橙纹 | 用了 Voronoi 多边形或忽略 `chroma_guard` | 优先 `pf.fetch_scan()` 或换 `NG_NaturalMarble_Stratified`，严格锁在 `color_clusters` 内 |
| 陶瓷脏灰/斜拉涂抹感 | 单一均值色 + 拉伸噪声 + 过亮平光棚 | 切 `wabi_mineral` + `NG_KilnCeramic_Speckled`（离散圆点铁斑 + 釉面分层） |
| 金属像淡米色塑料没黑银反差 | 明棚缺少哑黑负补光旗或环境 HDRI 过高 | 确认 2 块哑黑负补光旗就位，或用 `pf.place_reflection_card(prb, mode="shade")` |
| 丝绒发平像哑光布或顶面泛粉白 | 缺少顺逆毛刷痕、`Specular` 过高或掠射过度洗白 | 直接用 `NG_CrushedVelvet`（`pf.quick_material("velvet")`）：`Spec=0.05` + 双尺度刷绒 + AO 深褶锁暗 + `LayerWeight(0.33)` 克制掠射 |
| 重度锈漆显得太光滑崭新或五金跳戏 | Bump 压扁至 `<=0.2mm`、正平光缺阴影、配件用了崭新亮黄铜 | 2K 真扫描 + `Bump Dist 0.0006–0.0012m / Str 0.60–0.75` + 掠射主光 + 全机配件统一氧化包浆（`R 0.42–0.65`） |
