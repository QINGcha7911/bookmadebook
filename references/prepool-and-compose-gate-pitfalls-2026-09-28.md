# 常驻池门禁 + 合成用稿 + dry-run 预检（2026-09-28《厨房》备稿班实测固化）

> 背景：本书是**第一本**在 `compose_book.py` 加了 `--pool-gate enforce`（2026-09-26）之后，
> 且**素材不在常驻池**的书。四处静默坑全部踩到，全部已在本班次根治。**下一本照此走，可省 1 次全天返工。**

---

## 坑 1：`pool_certify.py` 只扫 `<目录>/video/*.mp4`

```python
clips = sorted(POOL.rglob("*/video/*.mp4"))     # 只认这一层
```
- 从别的池**借素材**时，如果直接 `ln` 成 `<新目录>/01.mp4`（散放），体检**只会扫到新抓的那部分**，
  日志看起来「跑完了」，实际漏了全部借入段 —— **静默漏检**。
- 《厨房》实测：341 段池子只体检了 67 段（全是新抓的 `dir/video/*.mp4`）。
- ✅ 做法：借入的段落一律落到 `<目录>/video/NN.mp4`（`ln` 后 `rm` 原文件即可，同盘硬链接零成本）。

## 坑 2：`compose_book.py` 默认 `--pool-gate enforce`，只认**常驻池台账**，且**要求文件物理存在于 `pool_common_china` 下**

```python
_pg = _pgmod.PoolGate()          # 无参 → ledger=pool_common_china/_qc_pool_certify.json
```
`PoolGate.filter_available(verify_disk=True)` 三重 fail-closed：
① 键不在台账 → 丢；② verdict ≠ clean → 丢；③ `pool_common_china/<目录>/video/<文件>` 磁盘不存在 → 丢。

⚠️ **`--pool-gate-report` 参数虽然存在，但 compose 从不使用它**（只用于 `_dump_gate_report` 写报告），
所以**不能靠传参指向本书台账**。

⇒ **每本书的素材必须「并入常驻池 + 并入常驻台账 + 并入干净清单」**，缺任一项 = 生产班
`❌ 门禁后这些章节无任何干净候选目录 → exit 3`。

三步（《厨房》实做，脚本：`/root/.hermes/scripts/chufang_merge_pool.py`，可改名复用）：
1. **先查目录重名**（`book_<书名>` 与 `pool_common_china` 求交集）→ 重名的改名（加 `jp_` 前缀），
   **绝不覆盖常驻池同名目录/台账键**。
2. `ln` 硬链接并入 `pool_common_china/<目录>/video/`。
3. **只增不改**地并入两份常驻文件（动前必须 `cp` 备份，带时间戳）：
   - `_qc_pool_certify.json`：`{ "<目录>/video/<文件>": 判定条目 }`
   - `_clean_clips_v6guard.json`：`[ "<目录>/video/<文件>", ... ]`（**必须先查这个文件是否存在**：
     `pool_gate` 有它时 `clean_list` **只读它**，不读台账的 verdict）
4. 验真（**必须**）：
   ```python
   from pool_gate import PoolGate
   g = PoolGate(); g.stats()
   # 断言：自己判 clean 的段，g.is_clean(键) 必须全为 True
   ```
   《厨房》实测：181 段 clean 全部被 PoolGate 认到；漏 1 段是因为目录改名后键没跟着改（**改名后必须补键**）。

**跨题材口径**：常驻台账本是 `PC_REGION=中国` 判的；当代日本题材要用 `PC_REGION=日本` 重跑体检，
再把日本的 clean 键并进去（依据：口径「跨题材不共用阈值 —— 当代题材的现代物件轴按『非本国现代元素』判」）。
并在 scene_map 里写一行 `pool_gate_note` 说明口径，供复核者审计。

## 坑 3：合成器按**单井号**切章，`## 开场` 必须显式存在

```python
hs = [i for i,l in enumerate(lines) if l.startswith("#") and len(l)>1 and l[1] != "#"]
if len(hs) != len(scene_map): print(f"❌ 标题数 {len(hs)} ≠ scene_map 章数 {len(scene_map)}"); exit(2)
```
- compose 吃的是**「合成用稿」**：书名/钩子行 `##`（不朗读、不计数），**各章 `# 第X章`**（计数）。
- 转换器 `/root/.hermes/scripts/whkl_make_compose_src.py <书名>` 只把
  `## 开场|## 第X章|## 尾声` 降级成 `# …`。
  ⇒ 讲书稿里开篇段若写 `## 厨房`（书名）而不是 **`## 开场`**，转换后**少一章** → 生产班直接 exit 2。
- ✅ 派 004 时就把结构钉死：`# 书名`（如需）/ **`## 开场`** / `## 第X章 …` / `## 尾声 …`；
  交稿后**自己转一遍合成用稿**（`讲书稿_<书名>_合成用.txt`）落在 `bookmadebook-output/`，明早班即取即用。

## 坑 4：交稿前必须跑 `--dry-run`（秒级，成本 0，挡掉全部结构错）

```bash
python3 scripts/compose_book.py --script bookmadebook-output/讲书稿_<书名>_合成用.txt \
  --scene-map assets/scenes/book_<书名>_scene_map.json --audio <时长相近的探活 mp3> \
  --book <书名> --author <作者> --exclude assets/scenes/book_<书名>_excluded.json \
  --output /tmp/dry.mp4 --dry-run
```
- 没有真音频时用 ffmpeg 造一个同长静音 mp3（文件名**必须含书名**，否则撞源名护栏）：
  `ffmpeg -y -f lavfi -i anullsrc=r=44100:cl=mono -t 600 -c:a libmp3lame "/tmp/<书名>_探活.mp3"`
- 必须看到 **`DRY-RUN 结论：✅ 五项全部通过` + EXIT 0**：
  ① 标题切章数 == scene_map 章数 ② 时间窗 7 章对齐 ③ 相邻不重复 ④ 白名单越界 0 / 命中排除 0 段
  ⑤ 台账门禁拦截 0 段（全 clean）
- 同时看 `🔒 全局唯一分配自检：N 镜 | 素材去重 N/N ✅ 零同源复用` 与 `/tmp/qc_dups_unresolved.json` **不存在**。
- ⚠️ **动手前先 `cp` 备份 scene_map / excluded / 讲书稿到 `/tmp`**（门禁/打包脚本会在检查时重写留档）。

## 坑 5（相邻惯例）：`available` 该列「全量」还是「仅 clean」

- `scene_map.available` **只列 `verdict==clean`** 的段最稳（与 enforce 实际可选取交集为满集，
  门禁报告显示「拦截 0 段」，生产班不会被临时换段/自愈搅乱）。
- 全量（含 modern/non_japan）另存 `book_<书名>_available.json`，并在 `_qc_decisions.json` 里
  写明「记录，不拦截」—— **口径留档与生产输入分离**，两边都不丢。

---

## 本班次实测读数（可作下一本的对标基线）

| 项 | 读数 |
|---|---|
| 抓取 | Pexels 单任务实测极慢（HD 竖版 ~12min/段级），24+14 词只出 ~70 段；**借已认证日本池 112 段**是当天最有效的一笔 |
| 池 | 341 段 / 102 目录 → face 隔离 27 → 可用 314 → **clean 181 / 71 目录** |
| 体检 | `pool_certify.py <池> 8` 341 段 ≈ 6 分钟（flash 召回单跑，¥0.32） |
| 判决校验 | `qc_gate_audit.py` —— ⚠️ 它只 glob `_qc_*report*.json` / `_qc_person_hits.json`，
  **不认 `_qc_pool_certify.json`** ⇒ 直接用会「未发现可疑项 exit 0」= **空跑假通过**。
  必须先把体检非 clean 项导成 `_qc_pool_certify_report.json`（`{键: {"verdict":"suspect","axes":[...]}}`）再跑。 |
| 成片结构 | 7 章（开场+5+尾声）、78 镜、净池 162 段 |
| 时长口径 | 口播汉字 ÷ 4.4 = 标称；**实测成片 ≈ 标称 × 1.28**（停顿+声明），故 2375 汉字 → 实长约 11 分钟 |
