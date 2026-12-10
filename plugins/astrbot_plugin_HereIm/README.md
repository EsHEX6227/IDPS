# HereIM · 部署报点（astrbot_plugin_HereIm）

网络一变，就向白名单会话报一句「实例已部署于某地」。**不调用大模型**，不注册 LLM 工具、不注入任何提示词，因此不影响前缀缓存。

## 最终效果

### 报文

| 情况 | 报文 |
|---|---|
| 命中已录入地点 | `【郁洁】已部署 · 705宿舍 · 192.168.0.104` |
| 校园网但该教室没录 | `【郁洁】已部署 · 校园网（未确定教室）· 10.110.118.2` |
| 热点 / 未知无线 | `【郁洁】部署位置不能确定（HEX(∠・ω< )⌒★）` |
| 有线 / 取不到 SSID | `【郁洁】部署位置不能确定（有线/未知网络 · 10.0.0.5）` |

`{ip}` 是**当前**IP（DHCP 会变，只作展示，不参与判定）。

### 触发（事件驱动，不轮询）

1. **IP 变化**：`iphlpapi.NotifyAddrChange` 阻塞等待，换网络/换网段时唤醒；
2. **QQ 重连**：订阅 NapCat 的 `meta_event.lifecycle.connect`；
3. **启动后一次**：插件加载后 10 秒判一次；
4. **手动**：`/报点`。

第 1/2/3 项触发后会先等 `settle_seconds`（默认 12 秒）再读网络，避免刚连上时 DHCP/BSSID 还没稳定。

### 判定

按 `locations.json` 的 `match` 逐条匹配，**所有给出的条件都要同时成立**；多条命中时取"最具体"的那条（bssid 4 分 > gatewayMac 3 分 > subnet 2 分 > ssid 1 分）。都没命中就按上表的降级文案。

种子数据（首次运行自动写入 `locations.json`）：

```json
[
  { "id": "dorm705", "name": "705宿舍",        "match": { "ssid": "705",         "subnet": "192.168.0.0/24" } },
  { "id": "c201",    "name": "五号教学楼C201",  "match": { "ssid": "SUST-campus", "bssid": "9c:8c:d8:00:5e:b0" } }
]
```

### 幂等

`state.json` 记「上次指纹 + 时间」。相同指纹（SSID + 网段 + BSSID）在 `cooldown_hours`（默认 6 小时）内不重复上报；换地点或换网段立刻上报。手动 `/报点` 不受冷却限制。

### 发送

按 `targets` 里的 umo 逐个 `context.send_message`。失败的会 30 秒后重试一次。`targets` 为空时**不发送**，只写日志（防误配置把位置广播出去）。

## 让模型知道自己在哪

每次 LLM 请求末尾临时注入一行当前位置，被问到「你在哪」就能答上来：

```
【当前位置】五号教学楼C516（SUST-campus，10.110.142.92），11-25 13:56 更新。
```

- 注入点是 `extra_user_content_parts` 尾部（与 wanna_be_human 的规则注入同一套写法），
  `mark_as_temp` 不进历史；
- **不写 system prompt**，所以不破坏前缀缓存；
- 只用缓存：位置在 IP 变化 / QQ 重连 / 启动 / 手动 `/报点` 时更新，
  缓存超过 `inject_ttl_minutes` 才在后台补采一次，**生成回复的路径上不跑 PowerShell**；
- 认不出地点时注入 `不能确定（SSID，IP）`，不瞎编地址。

## 命令（仅管理员）

| 命令 | 作用 |
|---|---|
| `/报点` | 立刻判定，**只把结果回给你**（无视冷却，不群发） |
| `/报点 广播` | 立刻判定并群发白名单 |
| `/标定 <地点名>` | 把**当前**网络录成一条地点，例如 `/标定 五号教学楼C516` |
| `/地点` | 列出已录入的地点与匹配条件 |

`/标定` 的匹配条件规则：

- 非校园网（宿舍/自家路由器）：记 `ssid + subnet`。故意不记 BSSID —— 路由器重启换了 BSSID 也不影响；
- 校园网：记 `ssid + subnet + bssid`。因为同一网段下有多个教室，只能靠接入的 AP（BSSID）区分。

## 配置

| 键 | 默认 | 说明 |
|---|---|---|
| `enabled` | true | 总开关 |
| `instance_name` | 郁洁 | 报文里的实例名 |
| `platform_id` | YuJieABN | 用来找 NapCat 适配器实例 |
| `targets` | `YuJieABN:FriendMessage:1747842973` | 白名单，逗号或换行分隔 |
| `cooldown_hours` | 6 | 同一网络静默期，0 = 每次都报 |
| `settle_seconds` | 12 | 网络变化后等多久再读指纹 |
| `campus_ssids` | SUST-campus | 命中但没录教室时按"校园网未确定"报 |
| `manual_report_mode` | reply | `/报点` 是否群发白名单（reply / broadcast） |
| `inject_location` | true | 是否把当前位置注入给模型 |
| `inject_ttl_minutes` | 30 | 位置缓存有效期，过期后台补采 |
| `report_on_startup` | true | 启动后判一次 |
| `ip_watch` | true | IP 变化监听 |

## 数据文件

都在 `data/plugin_data/astrbot_plugin_HereIm/`：

- `locations.json`：地点表（可用 `/标定` 维护，也可手改）
- `state.json`：上次上报指纹与时间（删掉即重置冷却）

## 已知边界

- **同网段漫游不会触发**：从 C201 走到 C516 如果 Wi-Fi 没断且 IP 没变，不会有事件；这是设计取舍（那种情况本来就该用 `/报点` 或换教室时 `/标定`）。
- **热点 MAC 会随机化**：所以热点只按 SSID 识别，且默认落到"不能确定"。
- **Wi-Fi 信道会自动切**（实测 705 从 36 跳到 48），不影响判定——判定不看信道。
- **依赖 PowerShell**（`net_probe.ps1` 采集指纹）与 Windows 的 `iphlpapi`；非 Windows 下只剩启动判定和手动命令。
- 教室/宿舍的路由器若被重置（SSID 变了、网关 MAC 变了），需要重新 `/标定`。
