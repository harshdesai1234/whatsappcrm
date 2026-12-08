import os
import json
import logging
import re
from typing import Optional, Dict, Any, List
from django.conf import settings

logger = logging.getLogger(__name__)

class WhatsAppAiBrainService:
    """
    AI Brain that writes WhatsApp replies for Inbound inquiries.
    Priority fallback: OpenAI (gpt-4o-mini) -> Gemini (free tier) -> Smart Heuristic fallback.
    """

    @classmethod
    def _call_openai(cls, system_prompt: str, user_prompt: str) -> Optional[str]:
        api_key = os.getenv('OPENAI_API_KEY')
        if not api_key:
            return None
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            completion = client.chat.completions.create(
                model=os.getenv('WHATSAPP_OPENAI_MODEL', 'gpt-4o-mini'),
                temperature=0.3,
                max_tokens=600,
                response_format={'type': 'json_object'},
                messages=[
                    {'role': 'system', 'content': system_prompt},
                    {'role': 'user', 'content': user_prompt}
                ]
            )
            return completion.choices[0].message.content or ''
        except Exception as e:
            logger.warning(f"OpenAI call failed in WhatsApp AI Brain: {e}")
            return None

    @classmethod
    def _call_gemini(cls, system_prompt: str, user_prompt: str) -> Optional[str]:
        api_key = os.getenv('GEMINI_API_KEY')
        if not api_key:
            return None
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=api_key)
            primary = os.getenv('WHATSAPP_GEMINI_MODEL', 'gemini-3.5-flash')
            candidates = [primary, 'gemini-3.5-flash-lite', 'gemini-flash-latest']
            for model_name in dict.fromkeys(candidates):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=user_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_prompt,
                            temperature=0.3,
                            max_output_tokens=4096,
                            response_mime_type='application/json',
                        )
                    )
                    text = (resp.text or '').strip()
                    if text:
                        return text
                except Exception as model_err:
                    logger.warning(f"Gemini model {model_name} failed in WhatsApp AI Brain: {model_err}")
            return None
        except Exception as e:
            logger.warning(f"Gemini call failed in WhatsApp AI Brain: {e}")
            return None

    @classmethod
    def generate_reply(
        cls,
        customer_name: str,
        phone_number: str,
        incoming_message: str,
        config: Any,
        chat_history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        """
        Drafts a short, conversational WhatsApp response strictly obeying company guardrails.
        """
        history_lines = []
        if chat_history:
            for m in chat_history[-6:]:
                role = "Customer" if m.get('direction') == 'inbound' else "Assistant"
                history_lines.append(f"{role}: {m.get('body', '')}")

        history_context = "\n".join(history_lines) if history_lines else "(No prior conversation)"

        system_prompt = f"""You are the friendly, fast, and helpful WhatsApp AI Receptionist for {config.business_display_name or 'our business'}.
Customers chat with you on WhatsApp. Your replies must be:
1. Warm, professional, and conversational (short sentences suitable for mobile WhatsApp messaging, max 2-3 short paragraphs).
2. Grounded STRICTLY in the company knowledge and guardrails below.
3. NEVER promise unapproved prices, free services, or guarantees forbidden by guardrails.

COMPANY KNOWLEDGE & DETAILS:
- Services: {config.services_offered or config.raw_business_notes or 'General inquiries'}
- Pricing Policy: {config.pricing_model_details or 'Quotes provided based on requirement'}
- CRITICAL GUARDRAILS & WHAT NOT TO PROMISE:
{config.guardrails_and_faqs or 'Do not make false promises'}
- Booking / Resource Link: {config.booking_link or ''}

OUTPUT FORMAT:
Respond with ONLY a JSON object:
{{
  "reply": "<the WhatsApp message text>",
  "action": "reply" | "escalate" | "needs_human",
  "reason": "<short 1-sentence reasoning>",
  "lead_stage": "qualified" | "negotiation" | "escalated" | "new",
  "cargo_or_service": "<extracted requirement or product inquiry>"
}}
"""
        user_prompt = f"""CUSTOMER DETAILS:
Name: {customer_name or 'Friend'}
Phone: {phone_number}

RECENT WHATSAPP CHAT:
{history_context}

LATEST INBOUND MESSAGE:
\"{incoming_message}\"

Compose the WhatsApp response following all guardrails."""

        preferred = (os.getenv('WHATSAPP_AI_PROVIDER', 'gemini') or 'gemini').strip().lower()
        if preferred == 'gemini':
            raw_json = cls._call_gemini(system_prompt, user_prompt)
            provider = 'gemini'
            if not raw_json:
                raw_json = cls._call_openai(system_prompt, user_prompt)
                provider = 'openai'
        else:
            raw_json = cls._call_openai(system_prompt, user_prompt)
            provider = 'openai'
            if not raw_json:
                raw_json = cls._call_gemini(system_prompt, user_prompt)
                provider = 'gemini'

        if raw_json:
            try:
                clean = re.sub(r'^```json\s*|\s*```$', '', raw_json.strip())
                data = json.loads(clean)
                data['source'] = provider
                return data
            except Exception as e:
                logger.warning(f"Failed to parse LLM JSON: {e}")

        # Fallback Heuristic
        return {
            "reply": f"Hello {customer_name or ''}! Thanks for contacting {config.business_display_name}. We've received your request: '{incoming_message[:80]}...'. Our team is reviewing it and will get back to you shortly!",
            "action": "reply",
            "reason": "AI fallback template used",
            "lead_stage": "new",
            "cargo_or_service": "General Inquiry",
            "source": "heuristic"
        }

