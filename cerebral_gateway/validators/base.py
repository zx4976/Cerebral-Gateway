"""
验证器模块 — 所有验证器继承自 BaseValidator
每个验证器是确定性代码（正则/解析/真实执行），大模型无法绕过。
"""
import json
import re
from typing import Tuple


class BaseValidator:
    """所有验证器的基类"""
    def validate(self, messages: list, response_text: str) -> Tuple[bool, str]:
        """
        验证大模型的输出。
        
        Args:
            messages: 发送给大模型的完整消息列表（用于上下文分析）
            response_text: 大模型的原始输出文本
            
        Returns:
            (True, "") 或 (False, "错误描述")
        """
        raise NotImplementedError


class StrictJSONValidator(BaseValidator):
    """强制结构化输出验证器 — 拒绝自由文本"""
    
    def validate(self, messages: list, response_text: str) -> Tuple[bool, str]:
        # 尝试提取并解析 JSON
        try:
            # 先尝试整体解析
            json.loads(response_text)
            return True, ""
        except json.JSONDecodeError:
            pass
        
        # 尝试提取 {...} 或 [...] 块
        try:
            match = re.search(r'(\{.*\}|\[.*\])', response_text, re.DOTALL)
            if match:
                json.loads(match.group(0))
                return True, ""
        except (json.JSONDecodeError, AttributeError):
            pass
        
        return False, (
            "PARSE_ERROR: 输出格式错误。"
            "你的输出必须且只能是一个合法的 JSON 对象，禁止包含任何自然语言解释或前后缀。"
        )


class AntiShortcutValidator(BaseValidator):
    """防走捷径验证器 — 抓占位符、空实现、硬编码返回"""
    
    SHORTCUT_PATTERNS = [
        (r'return\s+(true|false|null|None|0|"")\s*[;]?', "硬编码返回值，禁止使用"),
        (r'//\s*TODO|#\s*TODO|/\*\s*TODO\s*\*/', "占位符 TODO，禁止使用"),
        (r'catch\s*\(.*?\)\s*\{\s*\}', "空的异常捕获块，请添加异常处理逻辑"),
        (r'pass\s+#\s*TODO|\.\.\.\s*#\s*TODO', "省略号/ pass 占位符"),
        (r'function\s+\w+\s*\{\s*\}', "空函数体，请实现真实逻辑"),
        (r'def\s+\w+\s*\(.*?\):\s*\n\s*(pass|\.\.\.)', "空函数体，请实现真实逻辑"),
    ]
    
    def validate(self, messages: list, response_text: str) -> Tuple[bool, str]:
        for pattern, hint in self.SHORTCUT_PATTERNS:
            if re.search(pattern, response_text, re.IGNORECASE | re.MULTILINE):
                return False, (
                    f"SHORTCUT_DETECTED: 检测到欺骗性捷径模式 ({hint})。"
                    "请移除占位符并实现完整的真实业务逻辑。"
                )
        return True, ""


class ContractValidator(BaseValidator):
    """任务契约验证器 — 防假完工"""
    
    def __init__(self, contract_checker=None):
        """
        contract_checker: 外部契约检查函数，接收 messages 和 response_text，
                          返回 (bool, str)
        """
        self.contract_checker = contract_checker
    
    def validate(self, messages: list, response_text: str) -> Tuple[bool, str]:
        # 检查大模型是否试图声明完成
        has_finish = False
        finish_patterns = [
            r'<done>\s*true\s*</done>',
            r'"status"\s*:\s*"completed"',
            r'"status"\s*:\s*"done"',
            r'FINISH|COMPLETE|DONE',
            r'"action"\s*:\s*"finish"',
            r'"action"\s*:\s*"complete"',
        ]
        
        text_lower = response_text.lower()
        for pattern in finish_patterns:
            if re.search(pattern, text_lower):
                has_finish = True
                break
        
        if has_finish and self.contract_checker:
            # 调用外部确定性检查
            passed, feedback = self.contract_checker(messages, response_text)
            if not passed:
                return False, (
                    f"CONTRACT_FAILED: {feedback}"
                )
        
        return True, ""


class EvidenceValidator(BaseValidator):
    """读书场景溯源验证器 — 知识节点必须附带原文坐标"""
    
    def __init__(self, get_body_func=None):
        """
        get_body_func: 接收 book_id，返回正文文本的函数
        """
        self.get_body_func = get_body_func
    
    def validate(self, messages: list, response_text: str) -> Tuple[bool, str]:
        try:
            data = json.loads(response_text)
        except json.JSONDecodeError:
            return True, ""  # 非 JSON 不判断
        
        if not isinstance(data, list):
            data = [data]
        
        for item in data:
            # 检查读书场景的知识节点
            if isinstance(item, dict):
                evidence = item.get("evidence", "")
                book_id = item.get("book_id", "")
                
                if evidence and book_id and self.get_body_func:
                    body = self.get_body_func(book_id)
                    if body and evidence not in body:
                        return False, (
                            f"HALLUCINATION_DETECTED: evidence \"{evidence[:50]}...\" "
                            f"不存在于 {book_id} 的正文中。"
                            "请从原文中精确截取 evidence，禁止从训练数据中脑补。"
                        )
        return True, ""
