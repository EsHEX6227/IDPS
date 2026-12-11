# astrbot_plugin_shared_self · 共享自我

跨会话共享“我是谁 / 我现在怎样 / 我记得什么”，但**不合并原始聊天记录**。

原始对话仍按 `umo` 隔离；每轮请求只在尾部追加一段共享自我。这样：

- 群聊和私聊看到的是同一个人格、同一份记忆
- 一个群的原文不会跑进另一个群
- 记忆存在插件配置里，设置页可直接改

## 设置页字段

插件管理 → 共享自我：

| 字段 | 作用 |
|---|---|
| `enabled` | 总开关 |
| `platforms` | 生效平台前缀，默认 `ChangXiABN`；留空=全部（cron 永远跳过） |
| `owner_ids` | 可改记忆的 QQ 号；留空用全局 `admins_id` |
| `constitution` | 自我宪法：身份、价值观、底线 |
| `state_text` | 当前状态：目标/情绪/未闭环，每行一条 |
| `memory_text` | 共享记忆，每行一条，支持 `范围|内容` |
| `memory_limit` | 每轮最多注入几条 |
| `inject_chars` | 每轮注入总字数上限 |

`memory_text` 范围语法：

```
all|所有人都能用的记忆
owner|只有主人能看到的记忆
group|群聊里可见
private|私聊里可见
group:213681243|只在某个群可见
user:1747842973|只在某个人的私聊可见
```

不写 `范围|` 默认 `all`。

## 路径配置

`archive_dir` 默认为空。请填你自己的归档目录；留空时使用插件数据目录下的 `archive/conversations`。不要填作者的本地路径。

## 注入格式

```text
[自我宪法]
...
[当前状态]
...
[共享记忆]
- ...
[边界] 这些记忆是共享的；不要把一个人的私事说给另一个人...
```

追加在对话尾部，不写 system prompt，尽量保前缀缓存；总预算由 `inject_chars` 控制。

## LLM 工具

| 工具 | 作用 |
|---|---|
| `shared_self_status` | 查看宪法/状态/记忆条数 |
| `shared_self_remember` | 追加一条记忆（仅 owner/admin） |
| `shared_self_forget` | 删除包含关键词的记忆（仅 owner/admin） |

工具追加/删除后会直接改 `memory_text` 并 `save_config()`，设置页刷新即可看到。

## 边界

- 不抓群历史、不合并 conversation、不上传他人原文
- 只注入你写进 `memory_text` 的内容
- `owner` 记忆对其他用户不可见；主人自己可见全部
- 记忆过多会按 `memory_limit` / `inject_chars` 截断

## 自检

```bash
python tests/local_test.py
```
