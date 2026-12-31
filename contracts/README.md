# Contracts

Owner: `Med Auto Grant`
Purpose: `machine_contract_index`
State: `current_index`
Machine boundary: 本文是人读索引。机器真相归本目录现役 JSON 契约、schemas、源码、`opl-package.json`（`opl.package.v2`）与 [runtime-program/current-program.json](runtime-program/current-program.json)。

## Current Active Contracts & Schemas

- [runtime-program/current-program.json](runtime-program/current-program.json)：紧凑运行时入口指针，声明 canonical identity、OPL runtime binding、direct domain handler 与最小权威函数引用。
- [scholar_skill_binding_contract.json](scholar_skill_binding_contract.json)：对 `mas-scholar-skills` 学术能力模块的绑定契约。
- `schemas/*.input.schema.json`：三个公共入口动作（[open-grant-user-loop](schemas/open-grant-user-loop.input.schema.json)、[build-direct-entry](schemas/build-direct-entry.input.schema.json)、[build-submission-ready-package](schemas/build-submission-ready-package.input.schema.json)）的闭合输入 Schema。
- [schemas/knowledge-writeback-proposal.schema.json](schemas/knowledge-writeback-proposal.schema.json)：经验回写提案 Schema。
- [../agent/stages/manifest.json](../agent/stages/manifest.json)：六阶段状态机与质量门禁清单。
- [../opl-package.json](../opl-package.json)：`opl.package.v2` 唯一包清单（已收敛早期 `domain_descriptor` / `action_catalog` / `pack_compiler_input` 等分散文件），声明 `mag` 身份、权限、`provides`（`skills`、`contribution_handler`）及依赖意图。
