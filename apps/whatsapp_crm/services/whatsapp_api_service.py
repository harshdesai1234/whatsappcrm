import os
import json
import logging
import requests
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

class WhatsAppCloudApiService:
    """Service to interact with Meta WhatsApp Business Cloud API"""

    GRAPH_URL = "https://graph.facebook.com/v21.0"

    @classmethod
    def get_headers(cls, access_token: str) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }

    @classmethod
    def send_text_message(
        cls, 
        phone_number_id: str, 
        access_token: str, 
        to_phone: str, 
        message_body: str
    ) -> Dict[str, Any]:
        """Send a standard text message within the 24-hour service window"""
        if not phone_number_id or not access_token:
            logger.warning("WhatsApp API credentials missing; skipping real HTTP dispatch.")
            return {"status": "simulated", "message_id": "sim_msg_12345"}

        url = f"{cls.GRAPH_URL}/{phone_number_id}/messages"
        clean_phone = to_phone.replace("+", "").replace("-", "").replace(" ", "").strip()

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_phone,
            "type": "text",
            "text": {
                "preview_url": False,
                "body": message_body
            }
        }

        try:
            resp = requests.post(url, json=payload, headers=cls.get_headers(access_token), timeout=10)
            data = resp.json()
            if resp.status_code in (200, 201):
                messages = data.get("messages", [])
                msg_id = messages[0].get("id") if messages else "sent"
                return {"status": "success", "message_id": msg_id, "data": data}
            else:
                logger.error(f"WhatsApp API Error ({resp.status_code}): {data}")
                return {"status": "error", "error": data.get("error", {}).get("message", "API Error")}
        except Exception as e:
            logger.exception("Failed to dispatch WhatsApp message")
            return {"status": "error", "error": str(e)}

    @classmethod
    def send_template_message(
        cls,
        phone_number_id: str,
        access_token: str,
        to_phone: str,
        template_name: str,
        language_code: str = "en",
        components: Optional[list] = None
    ) -> Dict[str, Any]:
        """Send a pre-approved Meta WhatsApp template message (used for outbound campaigns & re-engagement)"""
        if not phone_number_id or not access_token:
            return {"status": "simulated", "message_id": "sim_tpl_12345"}

        url = f"{cls.GRAPH_URL}/{phone_number_id}/messages"
        clean_phone = to_phone.replace("+", "").replace("-", "").replace(" ", "").strip()

        payload = {
            "messaging_product": "whatsapp",
            "to": clean_phone,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": components or []
            }
        }

        try:
            resp = requests.post(url, json=payload, headers=cls.get_headers(access_token), timeout=10)
            data = resp.json()
            if resp.status_code in (200, 201):
                messages = data.get("messages", [])
                msg_id = messages[0].get("id") if messages else "sent"
                return {"status": "success", "message_id": msg_id, "data": data}
            else:
                return {"status": "error", "error": data.get("error", {}).get("message", "Template API Error")}
        except Exception as e:
            return {"status": "error", "error": str(e)}

