# 扫描贴图缓存

仓库只分发这份说明。按需检索和下载的材质保存在本地。请在 Skill 根目录运行下面的命令，先看候选名称、实际覆盖尺寸及来源。

```bash
python scripts/pbr_skill.py fetch-scan "walnut wood" --no-download
```

`--no-download` 会查询目录，可能联网并缓存索引。确定合适的 `asset_id` 后，使用 `python scripts/pbr_skill.py fetch-scan "所选ID" --resolution 2k` 获取贴图。无网络时优先用已缓存的准确 ID 或本地文件。返回 `offline_or_unavailable` 时请检查缓存、网络和 ID。

交付前打包贴图，另存并重开工程，检查外部资源。不要把个人缓存、工程或自备贴图上传到仓库。
