"""
Cerebral Gateway — 零信任思维网关核心

在 Agent 与大模型之间插入确定性拦截层。
大模型的每次输出都会经过验证器链检查，不通过的输出在网关内部被拦截并强制重试。
Agent 对网关内部的验证-重试循环一无所知。
"""
import json
import time
import copy
from typing import List, Optional, Callable, Tuple, Any
from .validators.base import BaseValidator


class CerebralGateway:
    """
    零信任网关包装器。
    
    用法:
        gateway = CerebralGateway(llm_client=openai_client, validators=[...])
        response = gateway.chat(messages=[...])
        # response 接口与 OpenAI SDK 兼容
    """
    
    def __init__(
        self,
        llm_client: Any,
        validators: List[BaseValidator],
        max_retries: int = 5,
        retry_delay: float = 1.0,
        constraint_prompt: str = "",
        debug: bool = False,
    ):
        """
        Args:
            llm_client: 真实的大模型客户端（必须有 chat.completions.create 方法）
            validators: 验证器列表
            max_retries: 最大静默重试次数
            retry_delay: 重试间隔（秒）
            constraint_prompt: 强制注入到 prompt 的约束文本
            debug: 是否打印网关内部日志
        """
        self.llm_client = llm_client
        self.validators = validators
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.debug = debug
        
        # 默认约束注入
        self.constraint_prompt = constraint_prompt or (
            "\n\n[SYSTEM CONSTRAINT]\n"
            "你必须严格遵守以下规则：\n"
            "1. 输出必须且只能是 JSON 格式，禁止包含任何自然语言解释。\n"
            "2. 禁止使用 TODO、占位符、空实现。\n"
            "3. 除非所有测试通过，否则禁止声明任务完成。\n"
            "4. 所有代码必须包含完整的业务逻辑，禁止硬编码返回值。\n"
        )
    
    def _log(self, msg: str):
        if self.debug:
            print(f"[CerebralGateway] {msg}")
    
    def _inject_constraints(self, messages: list) -> list:
        """在发送前，强制注入防作弊 Prompt"""
        messages = copy.deepcopy(messages)
        if messages:
            content = messages[-1].get("content", "")
            if content:
                messages[-1] = {
                    **messages[-1],
                    "content": content + self.constraint_prompt
                }
        return messages
    
    def chat(self, messages: list, **kwargs) -> Any:
        """
        Agent 调用的唯一入口。
        接口与 OpenAI SDK 的 chat.completions.create 兼容。
        """
        messages = self._inject_constraints(messages)
        original_messages = copy.deepcopy(messages)
        retry_count = 0
        last_error = ""
        
        while retry_count < self.max_retries:
            # 1. 调用真实大模型
            self._log(f"发送请求 (retry {retry_count}/{self.max_retries})")
            try:
                response = self.llm_client.chat.completions.create(
                    messages=messages,
                    **kwargs
                )
                response_text = response.choices[0].message.content
            except Exception as e:
                self._log(f"LLM 调用失败: {e}")
                retry_count += 1
                time.sleep(self.retry_delay)
                continue
            
            # 2. 网关审计：运行所有验证器
            all_passed = True
            error_feedback = ""
            
            for validator in self.validators:
                is_valid, reason = validator.validate(messages, response_text)
                if not is_valid:
                    all_passed = False
                    error_feedback += reason + "\n"
                    self._log(f"验证器 {type(validator).__name__} 拦截: {reason[:80]}")
            
            # 3. 验证通过，放行给 Agent
            if all_passed:
                self._log("所有验证通过，放行")
                return response
            
            # 4. 验证失败，静默拦截并重试
            last_error = error_feedback
            self._log(f"拦截违规输出 ({retry_count+1}/{self.max_retries})")
            
            # 将大模型的错误输出和网关报错注入回上下文
            messages.append({"role": "assistant", "content": response_text})
            messages.append({
                "role": "user",
                "content": (
                    f"[GATEWAY AUDIT FAILED]\n"
                    f"{error_feedback}\n"
                    f"请立即纠正以上问题并重新输出。"
                    f"你必须使用正确的 JSON 格式，不要包含任何其他文本。"
                )
            })
            
            retry_count += 1
            time.sleep(self.retry_delay)
        
        # 熔断：达到最大重试次数
        error_msg = f"[CerebralGateway] 已达到最大重试次数 ({self.max_retries})，最后一次错误: {last_error}"
        self._log(error_msg)
        
        # 返回兼容格式的错误响应
        class GatewayError:
            def __init__(self, msg):
                self.choices = []
                self.error_msg = msg
        
        return GatewayError(error_msg)
