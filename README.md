# heige-feishu-word

把 Agent 整理好的结构化内容，确定性地编译为飞书云文档 XML 与可编辑 SVG 画板。

`heige-feishu-word` 面向企业文档交付场景。它用统一的 Document Body 隔离不同 Agent 的输出差异，让 Codex、Claude Code、OpenCode、Hermes 等工具可以围绕同一份内容契约工作。

> 当前版本：`v0.1.0a1`（alpha）。已经实现本地校验与编译，飞书发布、PDF 导出和消息投递仍属于后续集成层。请勿把当前版本直接用于无人值守的生产发布。

## 为什么需要它

普通 Agent 能写出内容，却不一定能稳定交付一份可读、可编辑、可核验的飞书文档。这个项目把交付过程拆成两个边界：

1. Agent 负责理解业务材料，并生成结构化 Document Body。
2. 编译器负责严格校验 Body，并生成稳定的飞书 XML、SVG 画板和产物清单。

不支持的字段和组件会明确报错，不会静默丢失内容。

## 当前能力

* 校验 `Document Body v0.1`。
* 支持 `callout`、`metrics`、`table`、`grid`、`whiteboard_workflow`、`actions` 六类组件。
* 生成飞书云文档 XML。
* 生成固定 `1600 × 900`、不含脚本和远程资源的 SVG 画板。
* 生成带 SHA-256 的 `manifest.json`。
* 在临时目录完成构建和 XML 校验后替换输出；替换失败时回滚旧版本。
  已有目录的替换使用两次重命名，并非崩溃原子交换；请勿并发写入同一输出目录。
  若进程被强制终止或回滚失败，旧版本保留在同级 `.输出目录名.backup.*/previous`，
  可手动恢复；清理失败可能留下备份，但不会使已安装的新版本失效。
* 纯 Python 标准库实现，运行时无第三方依赖。

当前尚未实现素材导入、飞书账号认证、云文档发布、PDF 导出和多 Agent 薄适配层。相关设计保留在 `docs/` 中，实际能力以测试和源码为准。

## 案例：企业 AI 文档交付引擎 MVP 决策简报

这是一个不含真实客户数据、可在本地完整复现的管理决策简报案例。Agent 先把零散业务材料整理成包含管理结论、核心矛盾、架构原则、交付流程、试点范围、指标和行动项的 Document Body，再由编译器生成飞书 XML、可编辑 SVG 画板与校验清单。

![从原始材料到可验收文档的工作流画板](examples/standard-sample/compiled/boards/delivery-workflow.svg)

| 案例环节 | 实际内容 |
|---|---|
| 业务输入 | 企业 AI 文档交付项目的目标、矛盾、风险与试点要求 |
| 结构化 Body | 9 个 section，覆盖 6 类组件与 1 个六步流程画板 |
| 编译输出 | 飞书 XML、可编辑 SVG、源 Body 快照和 SHA-256 清单 |
| 安全边界 | 全部为合成数据，不包含账号、客户材料或真实身份信息 |

直接查看案例文件：

* [原始 Document Body](examples/standard-sample/body.json)
* [生成后的飞书文档 XML](examples/standard-sample/compiled/document.xml)
* [可编辑流程画板 SVG](examples/standard-sample/compiled/boards/delivery-workflow.svg)
* [产物与 SHA-256 清单](examples/standard-sample/compiled/manifest.json)

这个案例展示的是当前公开版本已经能够稳定生成的本地产物，不把尚未开源的飞书发布与 PDF 导出链路包装成现有能力。

## 快速开始

要求 Python 3.9 或更高版本。

```bash
git clone https://github.com/HeiGeAi/heige-feishu-word.git
cd heige-feishu-word
python3 -m pip install --upgrade pip
python3 -m pip install .
```

校验标准样本：

```bash
heige-feishu-word validate examples/standard-sample/body.json
```

编译产物：

```bash
heige-feishu-word compile examples/standard-sample/body.json --output build/standard-sample
```

请使用专用输出目录。目录可以不存在、为空，或只含上次生成且清单校验通过的完整产物。工作目录及其上级、包含输入文件的目录、符号链接、混有其他文件或手工改动的产物目录都会被拒绝。请将笔记、导出件及源码另存，或改用新的输出目录。

输出目录包含：

```text
build/standard-sample/
├── source.body.json
├── document.xml
├── manifest.json
└── boards/
    └── delivery-workflow.svg
```

项目使用标准 `pyproject.toml` 构建。安装前请使用较新的 `pip`，系统自带的旧版本可能无法正确识别包元数据。如果需要 editable install：

```bash
python3 -m pip install --upgrade pip
python3 -m pip install -e .
```

## Document Body 示例

```json
{
  "schema_version": "0.1",
  "meta": {
    "title": "企业 AI 文档交付引擎 MVP 决策简报",
    "subtitle": "用统一 Body 连接 Agent、飞书文档与可编辑画板"
  },
  "theme": "editorial-forest",
  "sections": [
    {
      "id": "decision",
      "type": "callout",
      "title": "管理结论",
      "tone": "success",
      "body": "建议进入 MVP 试点。"
    }
  ],
  "assets": []
}
```

完整样本位于 [`examples/standard-sample/body.json`](examples/standard-sample/body.json)。

> 说明：`theme` 字段当前只做校验并写入 `manifest.json`，渲染器尚未接入主题调色板，不会影响 XML 与 SVG 的实际配色。主题化能力见路线图。

## 在 Agent 中调用

任何能够执行本地命令的 Agent 都可以使用同一套接口：

```bash
heige-feishu-word validate /absolute/path/to/body.json
heige-feishu-word compile /absolute/path/to/body.json --output /absolute/path/to/output
```

建议让 Agent 只生成 Body，不直接拼接飞书 XML。这样可以把内容推理和确定性渲染分开，也便于做版本控制、自动测试和失败重试。

## 开发与测试

无需安装项目即可运行测试：

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

项目遵循以下安全边界：

* 不提交 Token、app secret、cookie、真实 open_id 或客户材料。
* 公开样本只使用合成数据。
* SVG 禁止脚本、图片节点、滤镜、遮罩和远程字体。
* 未支持的输入必须失败，不得静默降级。

## 路线图

* `executive-brief` 双页管理简报主题。
* 飞书云文档发布与回读。
* 原生画板创建与几何质量检查。
* PDF 导出、页数与文字层检查。
* Codex、Claude Code、OpenCode、Hermes 薄适配层。
* 素材清单、附件上传和真实文件投递。

## 参与贡献

提交问题或代码前，请阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md)。安全问题请按 [`SECURITY.md`](SECURITY.md) 中的方式报告。

## 许可证

本项目的原创部分采用 [MIT + NO CLAUDE (MITNC-1.0)](LICENSE)。该许可不向 Anthropic 及第 2 条列明的其他主体授权。此前按 MIT 发布的版本仍适用 MIT，第三方内容保留原许可。
