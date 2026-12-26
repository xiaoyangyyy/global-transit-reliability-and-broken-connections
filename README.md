# Global Transit Reliability and Broken Connections

全球公共交通可靠性与换乘研究 · 2026 年 12 月城市数据覆盖核查

本次核查覆盖 2026-12-22 17:38:59 至 2026-12-26 04:43:30 UTC，共检查 823 份静态时刻表和 332,831 次新增或变化的实时快照。采集已停止。

| 名单 | 候选城市或市镇 | 有本地记录 | 有实时运行记录 | 位置和班次更新都有 | 至少一次同班匹配 | 较完整 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 千城普查 | 1,000 | 954 | 461 | 319 | 281 | 102 |
| 增补 | 644 | 624 | 326 | 312 | 278 | 62 |
| 合计 | 1,644 | 1,578 | 787 | 631 | 559 | 164 |

## 用 Python 自行采集

[采集脚本](src/collect.py) · [安装、配置与常见问题](COLLECT.md) · [依赖清单](requirements.txt)

使用 Python 3.11 或更高版本，在克隆的仓库根目录运行。先列出波士顿的 4 个来源，再单独获取一份车辆位置快照。

```sh
python -m pip install -r requirements.txt
python src/collect.py --city Boston --list
python src/collect.py --feed mdb-1602 --once
```

需要持续采集时运行 `python src/collect.py --city Boston --loop`，按 Ctrl+C 停止。默认写入本机的 `transit-data/`。脚本从启动时开始采集，不回补历史，也不会上传本地数据。

## 原始数据下载

[GitHub Releases 下载页](https://github.com/xiaoyangyyy/global-transit-reliability-and-broken-connections/releases/tag/archive-2026-12-26) 提供时刻表、采集日志和实时消息。请在 Assets 中下载相应文件。GitHub 自动生成的 Source code 只包含项目文件。

**公开原始数据共 88 个 ZIP，合计 18,233,310,696 字节**。按[文件清单](data/archive/assets.csv)下载后，可用 [SHA256SUMS](data/archive/SHA256SUMS) 核对完整性。文件清单不计 GitHub 自动生成的源码压缩包。

| 原始归档 | 本地核查 | 公开原件 | 仅索引或日志 |
| --- | ---: | ---: | ---: |
| GTFS 时刻表版本 | 823 | 570 | 253 |
| GTFS Realtime 新增或变化快照 | 332,831 | 328,234 | 4,597 |

[时刻表索引](data/archive/schedules.csv)按班表 ID 给出采集时间、原始哈希和下载包。公开部分覆盖 243 个班表来源。其余 151 个来源暂未确认允许公开分发历史版本。来源页面上的最新文件可能与采集版本不同。

[实时来源索引](data/archive/realtime.csv)覆盖 380 个接口，367 个至少保存过一次快照，362 个有公开的原始消息。5 个接口仅列日志。其中 Metro Transit 的 928 次快照暂无可核实的历史转发授权，[Sound Transit 的使用条款](https://www.soundtransit.org/help-contacts/business-information/open-transit-data-otd/transit-data-terms-use)要求使用最新数据，故未发布 3,669 次历史快照。另有 13 个接口在此次归档中没有新增或变化快照。

城市覆盖报告基于本地全量归档。可用仓库内的汇总表重建报告，但仅使用公开的原始消息重新计算时，结果可能不同。快照数按采集记录计算，重复内容可共享一个消息文件。

| 文件名 | 内容 |
| --- | --- |
| `GTFS-字母-编号.zip` | 多个独立的原始 GTFS 时刻表 ZIP，内附来源、许可、时间及 SHA-256 |
| `RT-日期-000.zip` | 当天完整采集日志 `observations.csv` 和原始分包的来源说明 `feeds.json` |
| `RT-日期-001.zip` 起 | 同一天的原始消息，按 SHA-256 去重，采用 Zstandard 压缩 |
| `RT-日期-900.zip` 和 901 起 | 补充来源的索引与消息。900 与 000 的采集日志相同，来源的 included 标志各自指向所属批次 |

日志时间为 UTC Unix 秒。`saved` 代表新增或发生变化的内容。`unchanged` 可以引用先前日期的消息。日志也包含请求失败记录和未公开原始消息的来源，使用前请查看各包内的许可和署名。历史消息并非实时服务。

各发布方保留其数据权利。BusOne 加工的数据适用 [BusOne 条款](https://proxy.busone.app/?lang=en#data-terms)及原数据方条款，其中部分仅限个人或非营利机构非商业使用。公开访问不代表所有数据均可自由商用。

将同一天的索引和所需数据包放在同一目录，运行下列命令可查看某个来源的归档记录。仅在导出消息时需要安装 Python 的 `zstandard` 包。导出前会核验解压后的 SHA-256。

```sh
python src/read_snapshot.py ./downloads 20261222 mdb-3169 --save-first first.pb
```

## 查看数据

- 下载[离线交互报告](reports/city_coverage.html)，保存后用浏览器打开。可按城市、国家、名单、站点告警和匹配情况筛选。
- [城市明细 CSV](data/city_coverage.csv) 每个地点一行。按文本导入 `hourly_utc`，避免表格软件把 84 位时间序列转换为数字。
- [千城普查 Excel](survey/Transit_availability_1000.xlsx) 和 [普查 CSV 压缩包](survey/Transit_metadata_CSV.zip) 记录采集前的接口可用性、访问条件和来源。实际采集情况以城市明细为准。

## 如何判断数据完整度

以 [GeoNames](https://www.geonames.org/) 地名和中心点为依据，每个候选地点只核对选定网络内距中心 3 公里以内的记录。同一网络范围重叠时归最近地点。多个市镇可共用同一网络。实时记录涉及 11 个国家或地区、159 个班表 ID。

同班匹配要求同一地点、网络、UTC 小时内的车辆位置与未来两小时内的明确到站预报具有相同的 `trip_id`。消息时间戳和采集时间相差不超过 15 分钟，车辆记录提供单独时间戳时也应用该限制。每个地点按 UTC 日期和匹配的班次 ID 统计班次日。

较完整样本须同时达到 30 个匹配小时、3 个匹配日期、50 个预报站点和 100 个匹配班次日。小时可以不连续。此标准用于选样，无法据此确认全市覆盖、实际到站、真实换乘失败或受影响人数。观察期跨圣诞节，日常运行情况还需更长时间验证。

## 字段与复核

- `category` 取值依次为 0 较完整、1 两项都有但未达门槛、2 仅班次更新、3 仅位置、4 实时仅站点告警、5 仅静态站点、6 未核实本地记录。`original_1000` 为 1 表示原始名单。
- `hourly_utc` 从 12 月 22 日 17 时开始，每小时一位。0 表示无运行记录，1 表示单项，2 表示双项，3 表示同班匹配。首尾小时仅覆盖部分时段。相同内容重复返回不增加小时数。
- `*_stops_min` 分别在 22–23 日、24–26 日两段内按站点 ID 去重后取较大值，属于保守下限。小时、日期和班次日按全期统计。
- 运行 `python src/build.py` 可用 Python 3.11 标准库从两段城市汇总和普查 CSV 重建交互报告与明细，执行时不会联网或启动采集。

`src/archive/` 保存采集程序与匹配核心源码供审阅。重建报告从汇总数据开始。仓库不含访问凭据、本机部署配置和调度任务。各来源的访问和再分发条件详见普查表与发布包，地名与中心点依据 GeoNames（CC BY 4.0）。
