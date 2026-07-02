# Cerebral Gateway — 零信任思维网关

> 在 AI Agent 与大模型之间插入一个确定性中间件层。
> 物理上切断大模型用文字欺骗 Agent 的通道。

## 架构

```
AI Agent ──→ Cerebral Gateway ──→ LLM API
                  │
                  ├─ 输入端拦截器：灭菌 + 强约束注入
                  ├─ 输出端解析器：拒绝自由文本
                  ├─ 静态防捷径扫描器：占位符/空实现/假完成
                  └─ 任务完成门禁：契约验证
```

## 四个拦截器

### 1. 输入端拦截器：上下文灭菌与强约束
- 剥离大模型自产的"完成声明"
- 注入不可违反的指令锁（JSON Schema 约束）

### 2. 输出端解析器：拒绝自由文本
- 强制 JSON/DSL 解析
- 自然语言输出 → ParseError
- Agent 永远收不到非结构化文本

### 3. 静态防捷径扫描器
- AST 节点检测：Placeholder、ReturnConstant、EmptyCatch
- 读书场景：知识节点必须附带原文坐标
- 逻辑闭环：If 必须有 Else，状态机必须闭合

### 4. 任务完成门禁
- 拦截 `<done>true</done>` 信号
- 检查外部 CONTRACT.json / 真实测试结果
- 未通过 → 自动改写为重试指令

## 安装

```bash
pip install cerebral-gateway
```

## 使用

```python
from cerebral_gateway import CerebralGateway
from cerebral_gateway.validators import StrictJSONValidator, AntiShortcutValidator
import openai

raw_llm = openai.OpenAI(api_key="...")

gateway = CerebralGateway(
    llm_client=raw_llm,
    validators=[
        StrictJSONValidator(),
        AntiShortcutValidator(),
    ],
    max_retries=5
)

# 调用方式与 OpenAI SDK 完全兼容
response = gateway.chat([{"role": "user", "content": "..."}])
```

## Hermes 集成

在 Hermes 的 config.yaml 中将 LLM provider 的 base_url 指向网关地址：

```yaml
provider:
  base_url: "http://localhost:8766/v1"  # Cerebral Gateway 本地地址
```

或者使用 Python 包装器模式：

```python
# 在 Hermes 初始化时替换 LLM 客户端
from cerebral_gateway import make_hermes_safe
hermes.llm = make_hermes_safe(hermes.llm)
```

## 原理

```
大模型说 "我写完代码了"
  → 网关拦截
  → 检查测试：未通过
  → 将 "测试未通过，请修复" 注入回大模型上下文
  → 大模型重试
  → 循环直到测试通过

大模型永远不知道网关的存在，
Agent 永远收不到假完成信号。
```

## 许可证

MIT
