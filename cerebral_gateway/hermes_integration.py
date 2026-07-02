"""
Hermes 集成适配层。

两种集成方式：
1. monkey_patch_hermes(): 直接替换 Hermes 的 LLM 客户端
2. OpenAI 兼容服务器: 启动一个本地 HTTP 服务，支持 OpenAI 格式 API
"""
import os
import sys
from typing import Optional
from .gateway import CerebralGateway
from .validators.base import (
    StrictJSONValidator,
    AntiShortcutValidator,
    ContractValidator,
)


def make_gateway(
    llm_client=None,
    max_retries: int = 5,
    debug: bool = False,
    enable_json_enforce: bool = True,
    enable_shortcut_detect: bool = True,
    enable_contract_check: bool = True,
    contract_checker=None,
) -> CerebralGateway:
    """
    创建一个配置好的 CerebralGateway 实例。
    
    Args:
        llm_client: 真实大模型客户端（None 时尝试从环境自动获取）
        max_retries: 最大静默重试次数
        debug: 是否打印调试日志
        enable_json_enforce: 启用 JSON 强制输出
        enable_shortcut_detect: 启用防走捷径检测
        enable_contract_check: 启用契约验证
        contract_checker: 外部契约检查函数
    """
    if llm_client is None:
        import openai
        api_key = os.environ.get("OPENAI_API_KEY", "")
        base_url = os.environ.get("OPENAI_BASE_URL", None)
        llm_client = openai.OpenAI(api_key=api_key, base_url=base_url)
    
    validators = []
    if enable_json_enforce:
        validators.append(StrictJSONValidator())
    if enable_shortcut_detect:
        validators.append(AntiShortcutValidator())
    if enable_contract_check:
        validators.append(ContractValidator(contract_checker=contract_checker))
    
    return CerebralGateway(
        llm_client=llm_client,
        validators=validators,
        max_retries=max_retries,
        debug=debug,
    )


def monkey_patch_hermes(hermes_instance, gateway: Optional[CerebralGateway] = None):
    """
    将 Hermes 实例的 LLM 客户端替换为 CerebralGateway 包装器。
    
    用法:
        from cerebral_gateway.hermes_integration import monkey_patch_hermes, make_gateway
        gateway = make_gateway()
        monkey_patch_hermes(hermes, gateway)
    """
    if gateway is None:
        gateway = make_gateway()
    
    # 替换 Hermes 的 LLM 客户端
    if hasattr(hermes_instance, 'llm'):
        original_llm = hermes_instance.llm
        hermes_instance.llm = gateway
        
        import builtins
        if not hasattr(builtins, '_cerebral_gateway_original'):
            builtins._cerebral_gateway_original = original_llm
        
        if hasattr(gateway, 'debug') and gateway.debug:
            print("[CerebralGateway] 已替换 Hermes.llm → CerebralGateway")
        
        return True
    
    return False


def restore_hermes(hermes_instance):
    """恢复 Hermes 的原始 LLM 客户端"""
    import builtins
    if hasattr(builtins, '_cerebral_gateway_original'):
        hermes_instance.llm = builtins._cerebral_gateway_original
        return True
    return False
