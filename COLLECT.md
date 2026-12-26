# 自行采集 GTFS 和 GTFS Realtime

使用 Python 3.11+。完整克隆仓库，脚本会从随仓库提供的普查表和城市索引读取源地址。无需下载 GitHub Releases 的历史归档，也无需注册 GitHub 令牌。

## 1. 安装和预览

```sh
git clone https://github.com/xiaoyangyyy/global-transit-reliability-and-broken-connections.git
cd global-transit-reliability-and-broken-connections
python -m venv .venv
```

Windows PowerShell 可用 `.\.venv\Scripts\Activate.ps1` 激活虚拟环境。若不方便激活，可把后续命令中的 `python` 换成 `.\.venv\Scripts\python.exe`。macOS 和 Linux 可用 `source .venv/bin/activate`，首次创建环境时可将 `python` 换成 `python3`。

```sh
python -m pip install -r requirements.txt
python src/collect.py --city Boston --list
```

`--list` 只读取本地目录，不访问运营商或创建输出目录。每行给出来源 ID、类型、发布方、建议间隔秒数、本地配置状态和来源链接。标记 `ready` 表示配置齐备，不保证当前服务在线。请先核对来源页面的许可、使用条件和访问额度。

| 波士顿来源 | 含义 | 默认请求间隔 |
| --- | --- | ---: |
| mdb-437 | GTFS 计划时刻表 | 24 小时 |
| mdb-1602 | VP 车辆位置 | 90 秒 |
| mdb-1603 | SA 服务告警 | 300 秒 |
| mdb-1604 | TU 班次及到离站更新 | 90 秒 |

## 2. 选择采集范围

先用单个数据源试跑。下面两条命令分别采集车辆位置和班次更新，输出在同一目录中。

```sh
python src/collect.py --feed mdb-1602 --once
python src/collect.py --feed mdb-1604 --once
```

如需同时保存时刻表和实时消息，可按城市或网络运行。选择一个命令即可。

```sh
python src/collect.py --city Boston --loop --output ./transit-data/boston --reserve-gb 10
python src/collect.py --network mdb-437 --once
python src/collect.py --feed mdb-1602 --feed mdb-1604 --loop
```

- `--city` 精确匹配[城市索引](data/city_coverage.csv)中的原文名或已收录的中文名。重名时改用 `--network` 和表中 `schedule_id`。城市选择会下载关联网络的整个源，包含的市镇可能不止一个。
- `--network` 选择一个班表及其关联实时源。`--feed` 只选指定来源，可重复使用。仅采集时刻表可用 `--feed mdb-437`。
- `--all --list` 查看原研究配置的 395 个时刻表和 380 个实时接口。只有明确使用 `--all` 且不带 `--list` 时才会尝试批量采集所有配置齐备的源。整批请求会占用较多流量和存储空间。
- `--once` 是默认模式，每个到期来源尝试一次。重复运行会尊重本地冷却记录。`--loop` 会在前台轮询，按 Ctrl+C 停止。也可以在输出目录中创建空文件 `PAUSE.txt`，程序会在请求之间检查。移除暂停标记后重新运行同一命令即可续采。
- 请求串行执行，同一主机请求之间至少等待 2 秒。大文件、空响应、旧消息、限流和网络故障会延长间隔。批量运行时实际采样频率可能低于单个来源的配置值。
- 指定 `--output` 时请选择空目录，或由此命令行脚本创建的独立目录。默认保留 1 GB 可用空间，可用 `--reserve-gb` 调整。发起请求前还会为时刻表预留 1.5 GB，为实时消息预留 160 MB。脚本不会删除历史归档。不要同时启动两个进程写入同一目录。

## 3. 需要个人配置的来源

未配置时会跳过对应来源并提示环境变量名。仓库不提供个人令牌，也不读取本机旧采集器的部署配置。

- 84 个法国代理接口的地址包含令牌占位符。按 `--list` 给出的来源页和服务要求取得适用的令牌，只填写参数值，不要填写整条 URL。变量名由 `TRANSIT_TOKEN_` 加上大写来源 ID 组成，连字符改成下划线。例如 `tdg-42436` 使用 `TRANSIT_TOKEN_TDG_42436`。
- 55 个 BusOne 实时来源需要设置 `BUSONE_CONTACT` 和 `BUSONE_USE`。前者为有效的 ASCII 联系信息，会随请求发送给 BusOne。后者按实际身份和授权选用 `personal`、`nonprofit` 或 `commercial`。配置变量本身不授予使用权限，详见 [BusOne 使用条件](https://proxy.busone.app/?lang=en#data-terms)。
- 在 PowerShell 中可使用 `$env:BUSONE_USE = "personal"`，在 bash 或 zsh 中可使用 `export BUSONE_USE=personal`。仅在本地配置所需变量。请勿把真实令牌、联系信息、状态文件或采集结果提交到公共仓库。

## 4. 查看输出

| 相对输出路径 | 内容 |
| --- | --- |
| `schedules/<id>_<sha256>.zip` | 以内容哈希命名的时刻表版本 |
| `schedule_history.jsonl` | 新时刻表版本的采集时间、哈希、大小及文件名 |
| `realtime/YYYY-MM-DD.sqlite3` | 按 UTC 日期分库的实时观测日志及压缩消息 |
| `state.json` | 每个来源的最近状态、下次请求时间和主机冷却记录 |
| `status.json` | 最近一次请求后的采集概况，以其中的 UTC 时间判断新旧 |
| `partial/` | 未完成的时刻表和续传校验信息 |

实时库的 `observations` 表保存每次请求结果。`saved` 表示内容变化，`unchanged` 表示内容未变，后者可能引用先前日期的记录。`blobs` 按 SHA-256 去重，`protobuf_zstd` 是以 Zstandard 压缩的 GTFS Realtime 消息。可用下面的 Python 代码查看最近一份已保存的消息。

```python
from pathlib import Path
import sqlite3
import zstandard
from google.transit import gtfs_realtime_pb2 as pb

for file in sorted(Path("transit-data/realtime").glob("*.sqlite3"), reverse=True):
    db = sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        row = db.execute("""
            SELECT o.feed, o.received_utc, b.protobuf_zstd
            FROM observations o JOIN blobs b ON b.sha256 = o.sha256
            WHERE o.result = 'saved' ORDER BY o.received_utc DESC LIMIT 1
        """).fetchone()
    finally:
        db.close()
    if row:
        raw = zstandard.ZstdDecompressor().decompress(row[2])
        msg = pb.FeedMessage.FromString(raw)
        print(row[0], row[1], len(msg.entity))
        break
```

接口可能返回空数据或错误。遇到 `http_429` 请等限流解除，遇到 `http_401` 或 `http_403` 请核对授权。收到 `cooldown until` 表示上次请求的等待期尚未结束。时刻表镜像、接口地址与访问条件可能变化，请核对原始发布方说明。公开下载与公开再分发的条件可能不同。

## 5. 离线测试

```sh
python -m unittest discover -s tests -v
```

测试使用临时目录和合成的 GTFS ZIP、Protobuf 消息，不访问交通接口。原研究的 Windows 采集核心保存在 [src/archive/continuous.py](src/archive/continuous.py)。日常运行请使用 [src/collect.py](src/collect.py)。
