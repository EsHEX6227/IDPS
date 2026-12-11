# Identity Deduction · 自我同一性

跨会话共享同一个自我，并把近期群聊、长期记忆和 Obsidian 笔记接进上下文。

## 必填：你自己的 Obsidian 仓库路径

插件配置里的 `vault_path` **默认为空**，下载后请填自己的仓库绝对路径，例如：

```text
D:\Obsidian\MyVault
```

或：

```text
/home/you/Obsidian/MyVault
```

不要填作者的本地路径，也不要填插件目录。  
留空时插件会退回到 AstrBot 插件数据目录下的临时 `vault/`，只适合先跑起来试，不适合长期使用。

## 其他路径

- 插件状态：AstrBot 插件数据目录，自动创建
- 长期记忆：`<vault_path>/20-记忆/`
- 自我设定：`<vault_path>/10-自我/`
- 原始 turns：`<vault_path>/_data/turns/`

## 安装

把 `astrbot_plugin_identity_deduction` 放进 AstrBot 的 `data/plugins/`，重启后端，在插件配置里填 `vault_path`。
