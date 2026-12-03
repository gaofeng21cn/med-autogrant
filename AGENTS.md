# Med Auto Grant (MAG)

医学基金申请领域智能体（`opl.package.v2`，`identity.id=mag`），覆盖基金指南适配、科学问题凝练、立项依据构建、标书撰写、导师视角批注与返修定稿，共享底座为 `mas-scholar-skills`。

## 核心边界与验证
- **单一包真源**：根 `opl-package.json` 与 `agent/stages/manifest.json` 定义包身份与阶段图，不维护无运行时消费者的治理契约副本。
- **本地编辑自由**：申请人对本地标书草稿、提纲与附件的手工修改直接作为最新输入，不设本地哈希锁阻断。
- **验证入口**：运行 `bash scripts/verify.sh fast`。
