# IDPS · 自我同一性推理插件合集

IDPS（Identity Deduction Plugin Suite）是一组围绕 **自我同一性、长期记忆和拟人表达** 的 AstrBot 插件。

目标不是堆功能，而是让 bot 跨会话保持同一个自我，记住该记住的事，说话更像群里的人。

本仓库只收录 **EsHEX6227 自研/维护** 的插件源码。第三方插件不复制代码，只在清单中标注作者、许可证与来源，避免误分发。

## 自研插件

| 插件 | 版本 | 状态 | 说明 | License |
|---|---|---|---|---|
| `astrbot_plugin_group_identity` | 0.1.0 | 启用 | 在群聊 LLM 请求里注入 bot 自己的群身份、当前发言者身份和管理权限，避免认错群主。 | AGPL-3.0 |
| `astrbot_plugin_identity_deduction` | 0.1.0 | 启用 | 跨会话维持同一个自我，注入近期群聊和 Obsidian 长期记忆。 | AGPL-3.0 |
| `astrbot_plugin_poke_back` | 0.1.0 | 启用 | 被拍一拍后等 15 秒，没人接话就回一句 hyw。 | AGPL-3.0 |
| `astrbot_plugin_no_wording_critique` | 0.1.0 | 启用 | 在发送前删掉“这句/这词”这类评价对方用词的话。 | AGPL-3.0 |
| `astrbot_plugin_shared_self` | 1.0.0 | 停用 | 跨会话共享身份、状态和可编辑记忆，不合并原始聊天记录。 | AGPL-3.0 |
| `astrbot_plugin_dsh_remote` | 1.2.2 | 停用 | 用 QQ 远程控制本机 DeepSeek Harness 执行任务并回传进度。 | AGPL-3.0 |
| `astrbot_plugin_teaching` | 0.1.0 | 启用 | 用户用 /教学、/总结、/录入 主动教黑话和句式，确认后写入学习库。 | AGPL-3.0 |
| `astrbot_plugin_HereIm` | 1.0.0 | 停用 | 网络恢复或变化时，向白名单会话自动发一条可达提醒。 | AGPL-3.0 |

## 下载

每个插件现在单独打包成一个 zip，放在 GitHub Releases：

| 插件 | 下载 |
|---|---|
| `astrbot_plugin_group_identity` | [下载 astrbot_plugin_group_identity-0.1.0.zip](https://github.com/EsHEX6227/IDPS/releases/latest/download/astrbot_plugin_group_identity-0.1.0.zip) |
| `astrbot_plugin_identity_deduction` | [下载 astrbot_plugin_identity_deduction-0.1.0.zip](https://github.com/EsHEX6227/IDPS/releases/latest/download/astrbot_plugin_identity_deduction-0.1.0.zip) |
| `astrbot_plugin_poke_back` | [下载 astrbot_plugin_poke_back-0.1.0.zip](https://github.com/EsHEX6227/IDPS/releases/latest/download/astrbot_plugin_poke_back-0.1.0.zip) |
| `astrbot_plugin_no_wording_critique` | [下载 astrbot_plugin_no_wording_critique-0.1.0.zip](https://github.com/EsHEX6227/IDPS/releases/latest/download/astrbot_plugin_no_wording_critique-0.1.0.zip) |
| `astrbot_plugin_shared_self` | [下载 astrbot_plugin_shared_self-1.0.0.zip](https://github.com/EsHEX6227/IDPS/releases/latest/download/astrbot_plugin_shared_self-1.0.0.zip) |
| `astrbot_plugin_dsh_remote` | [下载 astrbot_plugin_dsh_remote-1.2.2.zip](https://github.com/EsHEX6227/IDPS/releases/latest/download/astrbot_plugin_dsh_remote-1.2.2.zip) |
| `astrbot_plugin_teaching` | [下载 astrbot_plugin_teaching-0.1.0.zip](https://github.com/EsHEX6227/IDPS/releases/latest/download/astrbot_plugin_teaching-0.1.0.zip) |
| `astrbot_plugin_HereIm` | [下载 astrbot_plugin_HereIm-1.0.0.zip](https://github.com/EsHEX6227/IDPS/releases/latest/download/astrbot_plugin_HereIm-1.0.0.zip) |

下载后解压到 AstrBot 的 `data/plugins/`，重启后端，再填你自己的路径。
## 配置前必看

路径类配置默认留空。下载后请填**你自己的**目录，不要沿用作者的本地路径：

- `astrbot_plugin_identity_deduction.vault_path`：你自己的 Obsidian 仓库
- `astrbot_plugin_shared_self.archive_dir`：你自己的归档目录

留空时插件会使用 AstrBot 插件数据目录下的临时目录，能跑起来，但不建议长期使用。

## 安装

把 `plugins/<插件目录>` 复制到 AstrBot 的 `data/plugins/`，重启后端，在插件配置里填写对应参数。

## License

本仓库自研代码使用 **GNU Affero General Public License v3.0（AGPL-3.0）**，见根目录 `LICENSE`；每个插件目录也附了一份 `LICENSE`。

> 历史版本若曾以 MIT 发布，其已授予的权利不受影响；本仓库当前版本及后续版本按 AGPL-3.0 分发。

## 第三方插件

以下只做清单记录，**代码不在本仓库**。各插件版权归原作者，许可证以原项目为准。

| 插件 | 作者 | 许可证 | 状态 |
|---|---|---|---|
| `astrbot_plugin_anima_master` | YayiMiko | MIT | 停用 |
| `astrbot_plugin_anti_revoke` | Foolllll | mit | 启用 |
| `astrbot_plugin_chat_polisher` | cyilin | 未声明 | 停用 |
| `astrbot_plugin_conversa` | 柯尔 | 未声明 | 停用 |
| `astrbot_plugin_disaster_warning` | DBJD-CR & Aloys233 & Kimi & Gemini & Claude & GPT | mit | 停用 |
| `astrbot_plugin_gpt_sovits` | Zhalslar | mit | 停用 |
| `astrbot_plugin_group_chat_plus` | Him666233 | mit | 启用 |
| `astrbot_plugin_human_chat_quality` | chengzhi-c | mit | 启用 |
| `astrbot_plugin_instant_memo` | kitsuneimomo | MIT | 停用 |
| `astrbot_plugin_life_assistant` | Aemeath | 未声明 | 停用 |
| `astrbot_plugin_livingmemory` | lxfight | mit | 停用 |
| `astrbot_plugin_local_reminiscence` | olozhika | mit | 停用 |
| `astrbot_plugin_majsoul_stats` | killer-qert | mit | 停用 |
| `astrbot_plugin_maomao_find_chicken` | YuJieABN | 未声明 | 停用 |
| `astrbot_plugin_memora_connect` | qa296 | 未声明 | 停用 |
| `astrbot_plugin_memos_integrator` | zz6zz666 | mit | 停用 |
| `astrbot_plugin_mmx_cli_tool` | piexian | mit | 停用 |
| `astrbot_plugin_note_sift` | OldSun | MIT | 启用 |
| `astrbot_plugin_pixiv_yuki` | NightDust981989 & xueelf | mit | 停用 |
| `astrbot_plugin_private_companion` | menglimi | 未声明 | 停用 |
| `astrbot_plugin_proactive_chat` | DBJD-CR & Gemini & Kimi & GPT | mit | 停用 |
| `astrbot_plugin_proactive_poke` | suwako | MIT | 停用 |
| `astrbot_plugin_psychological` | 黑 | mit | 停用 |
| `astrbot_plugin_qq_group_daily_analysis` | SXP-Simon | MIT | 停用 |
| `astrbot_plugin_qqadmin` | 饰乐 | mit | 启用 |
| `astrbot_plugin_scinderbook` | YuJieABN | MIT | 启用 |
| `astrbot_plugin_self_learning` | NickMo, EterUltimate | mit | 启用 |
| `astrbot_plugin_simple_long_memory` | piexian | mit | 停用 |
| `astrbot_plugin_tattle` | AlanBacker | MIT | 停用 |
| `astrbot_plugin_wanna_be_human` | SIiOC | mit | 启用 |
| `astrbot_sowing_discord` | Anka | MIT | 启用 |
| `plugin_upload_mqyyzgoa` | - | 未声明 | 停用 |
| `tts_sanitizer` | 柯尔 | mit | 停用 |

完整安装清单也见 [`INVENTORY.md`](INVENTORY.md)。
