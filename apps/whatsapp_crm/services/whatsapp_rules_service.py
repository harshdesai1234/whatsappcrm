import re
from typing import List, Dict, Any, Optional, Tuple

class WhatsAppRulesService:
    """
    Evaluates rule conditions (Phone, Keyword, Cargo/Service) and triggers actions
    like Escalation to human agent, tagging, or specific custom instructions.
    """

    @classmethod
    def match(cls, config: Any, phone: str, text: str) -> Tuple[Optional[Dict[str, Any]], str]:
        rules = getattr(config, 'routing_rules', []) or []
        text_lower = (text or '').lower()

        for r in rules:
            if not r.get('is_active', True):
                continue

            keywords = [k.strip().lower() for k in r.get('keywords', []) if k.strip()]
            for kw in keywords:
                if kw in text_lower:
                    return r, 'keyword'

        return None, ''

