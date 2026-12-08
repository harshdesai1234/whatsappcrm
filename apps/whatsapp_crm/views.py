import json
import logging
import os
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.conf import settings

from accounts.models import Organization
from whatsapp_crm.models import (
    WhatsAppConfig, WhatsAppLead, WhatsAppMessage, WhatsAppCampaign
)
from whatsapp_crm.services.whatsapp_api_service import WhatsAppCloudApiService
from whatsapp_crm.services.whatsapp_ai_brain_service import WhatsAppAiBrainService
from whatsapp_crm.services.whatsapp_rules_service import WhatsAppRulesService

logger = logging.getLogger(__name__)

def _get_org(request):
    if not request.user.is_authenticated:
        return None
    org = Organization.objects.filter(owner=request.user).first()
    if not org:
        org = Organization.objects.create(name=f"{request.user.username}'s Business", owner=request.user)
        WhatsAppConfig.objects.create(
            tenant=org,
            business_display_name="WhatsApp Receptionist & Logistics",
            raw_business_notes="Logistics cargo routes covering Karnataka, Maharashtra & Goa.",
            services_offered="- Full truck and part load cargo delivery\n- Hubballi-Dharwad local pickup",
            pricing_model_details="- Part load: charged per kg with min 50 kg\n- Full truck: custom quote via Sunita",
            guardrails_and_faqs="- Do not accept cold storage food, medicines, firecrackers, or hazardous goods\n- Loading and unloading charges are separate (never free)\n- Never promise exact transit hours due to weather/ghat roads",
            is_autonomous_mode=False
        )
    return org

@login_required
def dashboard(request):
    org = _get_org(request)
    config, _ = WhatsAppConfig.objects.get_or_create(tenant=org)

    leads = WhatsAppLead.objects.filter(tenant=org).prefetch_related('messages')
    campaigns = WhatsAppCampaign.objects.filter(tenant=org).order_by('-created_at')

    # Seed demo leads if empty so user has immediate rich interactivity
    if not leads.exists():
        l1 = WhatsAppLead.objects.create(
            tenant=org,
            contact_name="Mahesh Kamat",
            company_name="Kamat Furniture Mart",
            phone_number="+919448199201",
            location="Hubballi, Karnataka",
            stage="qualified",
            origin="inbound_receptionist",
            qualification_score=92,
            cargo_or_service_type="Wooden Furniture (1,800 kg Full Truck)",
            deal_value=32000
        )
        WhatsAppMessage.objects.create(
            lead=l1, direction="inbound",
            body="Hello! I run a furniture showroom in Hubballi. I have around 40 pieces of wooden furniture (approx 1,800 kg) to deliver to Bangalore next week. Can you quote full truck?",
            status="delivered"
        )
        WhatsAppMessage.objects.create(
            lead=l1, direction="outbound",
            body="Hello Mahesh! Full truck pricing depends on distance, so our team prepares tailored quotes. Sunita will review your request and send an exact quote within 2 hours. And yes, we definitely offer pickup from your shop in Hubballi!",
            is_ai_generated=True, status="read"
        )
        WhatsAppMessage.objects.create(
            lead=l1, direction="inbound",
            body="Great! Also, is loading and unloading included for free?",
            status="delivered"
        )

        l2 = WhatsAppLead.objects.create(
            tenant=org,
            contact_name="Kavita Sharma",
            company_name="Precision Auto Parts",
            phone_number="+919886023411",
            location="Dharwad, Karnataka",
            stage="negotiation",
            origin="outbound_campaign",
            qualification_score=85,
            cargo_or_service_type="Steel Spare Parts (200 kg 3x/wk)",
            deal_value=75000
        )
        WhatsAppMessage.objects.create(
            lead=l2, direction="inbound",
            body="We ship steel spare parts 3 times every week to Pune. Can you share per-kg rates and can we get 15-day credit terms?",
            status="read"
        )

        l3 = WhatsAppLead.objects.create(
            tenant=org,
            contact_name="Anita Shetty",
            company_name="Tech Solutions",
            phone_number="+919822144500",
            location="Pune, Maharashtra",
            stage="escalated",
            origin="inbound_receptionist",
            qualification_score=40,
            is_human_only=True,
            escalation_reason="Damage Claim: broken laptop screen on LR SR-48213",
            cargo_or_service_type="Electronics / Laptops"
        )
        WhatsAppMessage.objects.create(
            lead=l3, direction="inbound",
            body="LR no. SR-48213 arrived 2 days late and 3 boxes have broken screens. I want full compensation today.",
            status="read"
        )

        # Refresh
        leads = WhatsAppLead.objects.filter(tenant=org).prefetch_related('messages')

    # Metrics
    total_chats = leads.count()
    active_inquiries = leads.filter(stage__in=['new', 'qualified']).count()
    escalated_count = leads.filter(stage='escalated').count()
    won_count = leads.filter(stage='won').count()

    context = {
        'org': org,
        'config': config,
        'leads': leads,
        'campaigns': campaigns,
        'total_chats': total_chats,
        'active_inquiries': active_inquiries,
        'escalated_count': escalated_count,
        'won_count': won_count,
        'meta_app_id': os.getenv('META_APP_ID', ''),
        'meta_embedded_config_id': os.getenv('META_EMBEDDED_CONFIG_ID', ''),
    }
    return render(request, 'whatsapp_crm/dashboard.html', context)


# ── Webhook for Meta WhatsApp Cloud API ──────────────────────────────────────
@csrf_exempt
def whatsapp_webhook(request):
    """
    Handles Meta WhatsApp Cloud API webhook verification (GET) and events (POST)
    """
    if request.method == 'GET':
        mode = request.GET.get('hub.mode')
        token = request.GET.get('hub.verify_token')
        challenge = request.GET.get('hub.challenge')

        # Check against global or default verify token
        expected = os.getenv('WHATSAPP_WEBHOOK_VERIFY_TOKEN', 'wh_secret_verify_token_2026')
        if mode == 'subscribe' and token == expected:
            return HttpResponse(challenge, content_type='text/plain', status=200)
        return HttpResponse('Verification token mismatch', status=403)

    elif request.method == 'POST':
        try:
            data = json.loads(request.body.decode('utf-8'))
        except Exception:
            return JsonResponse({'status': 'invalid_json'}, status=400)

        entry = data.get('entry', [])
        for e in entry:
            changes = e.get('changes', [])
            for c in changes:
                value = c.get('value', {})
                messages = value.get('messages', [])
                contacts = value.get('contacts', [])
                metadata = value.get('metadata', {})
                phone_number_id = metadata.get('phone_number_id')

                # Identify config by phone_number_id
                config = WhatsAppConfig.objects.filter(phone_number_id=phone_number_id).first()
                if not config:
                    config = WhatsAppConfig.objects.first()

                if not config:
                    continue

                for msg in messages:
                    if msg.get('type') == 'text':
                        sender_phone = msg.get('from', '')
                        msg_body = msg.get('text', {}).get('body', '')
                        wa_msg_id = msg.get('id', '')

                        # Find or create contact
                        sender_name = "WhatsApp User"
                        if contacts:
                            sender_name = contacts[0].get('profile', {}).get('name', 'WhatsApp User')

                        lead, _ = WhatsAppLead.objects.get_or_create(
                            tenant=config.tenant,
                            phone_number=sender_phone,
                            defaults={'contact_name': sender_name, 'stage': 'new'}
                        )

                        # Deduplicate Meta webhook retries
                        if wa_msg_id and WhatsAppMessage.objects.filter(wa_message_id=wa_msg_id).exists():
                            continue

                        # Save inbound message
                        WhatsAppMessage.objects.create(
                            lead=lead,
                            direction='inbound',
                            body=msg_body,
                            wa_message_id=wa_msg_id,
                            status='delivered'
                        )

                        # Check rule matching
                        rule, how = WhatsAppRulesService.match(config, sender_phone, msg_body)
                        if rule:
                            lead.matched_rule_name = rule.get('name', '')
                            if rule.get('action') == 'escalate':
                                lead.stage = 'escalated'
                                lead.is_human_only = True
                                lead.escalation_reason = f"Triggered rule: {rule.get('name')}"
                                lead.save()
                                continue

                        # Generate AI Draft
                        history = list(lead.messages.values('direction', 'body'))
                        ai_res = WhatsAppAiBrainService.generate_reply(
                            customer_name=lead.contact_name,
                            phone_number=lead.phone_number,
                            incoming_message=msg_body,
                            config=config,
                            chat_history=history
                        )

                        was_human_only = lead.is_human_only
                        if ai_res.get('action') == 'escalate':
                            lead.stage = 'escalated'
                            lead.is_human_only = True
                            lead.escalation_reason = ai_res.get('reason', 'AI flagged for review')
                            lead.save()
                        else:
                            lead.stage = ai_res.get('lead_stage', 'qualified')
                            if ai_res.get('cargo_or_service'):
                                lead.cargo_or_service_type = ai_res['cargo_or_service']
                            lead.save()

                        # Dispatch immediately if autonomous mode is ON, credentials exist, and wasn't already human-only
                        if config.is_autonomous_mode and not was_human_only and config.access_token:
                            reply_text = ai_res.get('reply', '')
                            send_res = WhatsAppCloudApiService.send_text_message(
                                phone_number_id=config.phone_number_id,
                                access_token=config.access_token,
                                to_phone=lead.phone_number,
                                message_body=reply_text
                            )
                            WhatsAppMessage.objects.create(
                                lead=lead,
                                direction='outbound',
                                body=reply_text,
                                is_ai_generated=True,
                                wa_message_id=send_res.get('message_id'),
                                status='sent'
                            )

        return JsonResponse({'status': 'processed'}, status=200)


# ── API Endpoints for Dashboard UI ───────────────────────────────────────────
@login_required
def api_lead_messages(request):
    lead_id = request.GET.get('lead_id')
    if not lead_id:
        return JsonResponse({'messages': []})
    lead = WhatsAppLead.objects.filter(id=lead_id).first()
    if not lead:
        return JsonResponse({'messages': []})
    msgs = [
        {
            'id': m.id,
            'direction': m.direction,
            'body': m.body,
            'is_ai': m.is_ai_generated,
            'time': m.created_at.strftime('%I:%M %p'),
        }
        for m in lead.messages.order_by('created_at')
    ]
    return JsonResponse({'messages': msgs, 'contact_name': lead.contact_name})


@login_required
def api_generate_draft(request):
    """Generates an on-demand AI Draft for a lead"""
    org = _get_org(request)
    lead_id = request.GET.get('lead_id')
    lead = get_object_or_404(WhatsAppLead, id=lead_id, tenant=org)
    config = WhatsAppConfig.objects.get(tenant=org)

    last_inbound = lead.messages.filter(direction='inbound').last()
    incoming = last_inbound.body if last_inbound else "Hello"

    history = list(lead.messages.values('direction', 'body'))
    res = WhatsAppAiBrainService.generate_reply(
        customer_name=lead.contact_name,
        phone_number=lead.phone_number,
        incoming_message=incoming,
        config=config,
        chat_history=history
    )
    return JsonResponse({'status': 'success', 'draft': res})


@login_required
def api_send_message(request):
    """Sends a message to the customer (via Meta API if connected, and stores in database)"""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'}, status=405)

    org = _get_org(request)
    data = json.loads(request.body.decode('utf-8'))
    lead_id = data.get('lead_id')
    body = str(data.get('body') or '').strip()

    if not body:
        return JsonResponse({'status': 'error', 'message': 'Message cannot be empty'}, status=400)

    lead = get_object_or_404(WhatsAppLead, id=lead_id, tenant=org)
    config = WhatsAppConfig.objects.get(tenant=org)

    # Dispatch via Meta Cloud API if configured
    wa_msg_id = None
    if config.access_token and config.phone_number_id:
        api_res = WhatsAppCloudApiService.send_text_message(
            phone_number_id=config.phone_number_id,
            access_token=config.access_token,
            to_phone=lead.phone_number,
            message_body=body
        )
        wa_msg_id = api_res.get('message_id')

    msg = WhatsAppMessage.objects.create(
        lead=lead,
        direction='outbound',
        body=body,
        is_ai_generated=bool(data.get('is_ai')),
        wa_message_id=wa_msg_id,
        status='sent'
    )

    lead.updated_at = timezone.now()
    lead.save(update_fields=['updated_at'])

    return JsonResponse({
        'status': 'success',
        'message_id': msg.id,
        'body': msg.body,
        'created_at': msg.created_at.strftime('%I:%M %p')
    })


@login_required
def api_summarize_notes(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    raw = (data.get('notes') or '').strip()
    if not raw:
        return JsonResponse({'error': 'Please enter some notes first.'}, status=400)

    sys_p = (
        "You are a business analyst. Convert the user's unstructured business notes into a clean, "
        "well-structured plain-text knowledge base with clear headings: "
        "Business Name & Overview, Services & Pricing, Operational Hours & Policies, and Safety Guardrails & Escalation Rules. "
        "Return ONLY a JSON object: {\"structured\": \"<formatted plain text>\"}."
    )
    raw_out = WhatsAppAiBrainService._call_gemini(sys_p, raw)
    if raw_out:
        try:
            import re
            clean = re.sub(r'^```json\s*|\s*```$', '', raw_out.strip())
            parsed = json.loads(clean)
            if parsed.get('structured'):
                return JsonResponse({'status': 'success', 'structured': parsed['structured']})
        except Exception:
            pass
    return JsonResponse({'status': 'success', 'structured': raw})


@login_required
def api_save_config(request):
    """Saves WhatsApp configuration, business knowledge & guardrails"""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'}, status=405)

    org = _get_org(request)
    config = WhatsAppConfig.objects.get(tenant=org)
    data = json.loads(request.body.decode('utf-8'))

    fields = [
        'business_display_name', 'phone_number_id', 'waba_id', 'access_token',
        'connected_phone_number', 'raw_business_notes', 'services_offered',
        'pricing_model_details', 'guardrails_and_faqs', 'booking_link',
        'coverage_schedule', 'is_autonomous_mode'
    ]
    for f in fields:
        if f in data:
            setattr(config, f, data[f])

    config.save()
    return JsonResponse({'status': 'success', 'message': 'WhatsApp CRM settings saved successfully!'})


@login_required
def api_create_campaign(request):
    """Creates & launches a WhatsApp broadcast campaign"""
    if request.method != 'POST':
        return JsonResponse({'status': 'error'}, status=405)

    org = _get_org(request)
    data = json.loads(request.body.decode('utf-8'))

    name = data.get('name') or 'Broadcast Campaign'
    template_name = data.get('template_name') or 'lead_nurture'
    content = data.get('message') or data.get('content') or ''
    lead_ids = data.get('lead_ids') or []

    config = WhatsAppConfig.objects.filter(tenant=org).first()
    leads = list(WhatsAppLead.objects.filter(tenant=org, id__in=lead_ids)) if lead_ids else []
    sent_ok = 0

    for lead in leads:
        personalized = content.replace('{name}', lead.contact_name or 'there')
        ok = False
        wa_id = ''
        if config:
            res = WhatsAppCloudApiService.send_text_message(config.phone_number_id, config.access_token, lead.phone_number, personalized)
            if isinstance(res, dict):
                ok = res.get('status') in ('sent', 'ok', 'success') or bool(res.get('success'))
                wa_id = res.get('message_id', '') or (res.get('data', {}) or {}).get('messages', [{}])[0].get('id', '')
            else:
                ok = bool(res)
        if ok:
            sent_ok += 1
        WhatsAppMessage.objects.create(
            lead=lead,
            direction='outbound',
            body=personalized,
            wa_message_id=wa_id,
            is_ai_generated=True,
        )

    total = len(leads)
    camp = WhatsAppCampaign.objects.create(
        tenant=org,
        name=name,
        template_name=template_name,
        message_content=content,
        total_recipients=total,
        sent_count=sent_ok,
        delivered_count=sent_ok,
        read_count=0,
        replied_count=0,
        status='completed' if sent_ok > 0 else ('draft' if total == 0 else 'failed')
    )
    return JsonResponse({'status': 'success', 'campaign_id': camp.id, 'sent': sent_ok, 'total': total})


@login_required
def api_embedded_signup(request):
    """Exchanges Meta Embedded Signup auth code for an access token and saves WABA/Phone ID."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'}, status=405)

    import requests as http_requests
    org = _get_org(request)
    config = WhatsAppConfig.objects.get(tenant=org)
    data = json.loads(request.body.decode('utf-8'))

    code = data.get('code', '').strip()
    waba_id = data.get('waba_id', '').strip()
    phone_number_id = data.get('phone_number_id', '').strip()

    app_id = os.getenv('META_APP_ID', '').strip()
    app_secret = os.getenv('META_APP_SECRET', '').strip()
    if not app_id or not app_secret:
        return JsonResponse({'status': 'error', 'message': 'META_APP_ID or META_APP_SECRET not configured in .env'}, status=400)
    if not code:
        return JsonResponse({'status': 'error', 'message': 'Missing authorization code'}, status=400)

    token_resp = http_requests.get(
        'https://graph.facebook.com/v21.0/oauth/access_token',
        params={'client_id': app_id, 'client_secret': app_secret, 'code': code},
        timeout=15,
    )
    token_data = token_resp.json()
    access_token = token_data.get('access_token')
    if not access_token:
        return JsonResponse({'status': 'error', 'message': token_data.get('error', {}).get('message', 'Token exchange failed')}, status=400)

    if waba_id:
        http_requests.post(
            f'https://graph.facebook.com/v21.0/{waba_id}/subscribed_apps',
            headers={'Authorization': f'Bearer {access_token}'},
            timeout=15,
        )

    config.access_token = access_token
    if waba_id:
        config.waba_id = waba_id
    if phone_number_id:
        config.phone_number_id = phone_number_id
    config.save()

    return JsonResponse({'status': 'success', 'message': 'WhatsApp Business connected!', 'waba_id': waba_id, 'phone_number_id': phone_number_id})


@csrf_exempt
def api_send_otp(request):
    """Public/authenticated API for businesses to send WhatsApp OTPs from their own apps."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'}, status=405)

    import random
    data = json.loads(request.body.decode('utf-8'))
    phone = str(data.get('phone', '')).strip().lstrip('+')
    otp = str(data.get('otp') or random.randint(100000, 999999)).strip()

    if not phone:
        return JsonResponse({'status': 'error', 'message': 'phone is required'}, status=400)

    if request.user.is_authenticated:
        org = _get_org(request)
        config = WhatsAppConfig.objects.filter(tenant=org).first()
    else:
        api_key = request.headers.get('X-API-Key', '').strip()
        expected = os.getenv('WHATSAPP_WEBHOOK_VERIFY_TOKEN', 'wh_secret_verify_token_2026')
        if not api_key or api_key != expected:
            return JsonResponse({'status': 'error', 'message': 'Invalid X-API-Key'}, status=401)
        config = WhatsAppConfig.objects.first()

    if not config or not config.phone_number_id or not config.access_token:
        return JsonResponse({'status': 'error', 'message': 'WhatsApp Business not configured'}, status=400)

    msg = data.get('message', '').strip()
    verification_link = data.get('verification_link', '').strip()
    if not msg:
        if verification_link:
            msg = f"Please verify your account using this link: {verification_link}"
        else:
            msg = f"Your verification code is {otp}. It is valid for 5 minutes."
    res = WhatsAppCloudApiService.send_text_message(config.phone_number_id, config.access_token, phone, msg)
    ok = isinstance(res, dict) and (res.get('status') in ('sent', 'ok', 'success') or bool(res.get('success')))
    return JsonResponse({'status': 'success' if ok else 'error', 'otp': otp, 'meta_response': res})


@login_required
def api_mark_won(request):
    """Marks a WhatsApp lead as Closed Won."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST required'}, status=405)
    org = _get_org(request)
    data = json.loads(request.body.decode('utf-8'))
    lead_id = data.get('lead_id')
    stage = data.get('stage', 'won')
    lead = get_object_or_404(WhatsAppLead, id=lead_id, tenant=org)
    lead.stage = stage
    lead.save(update_fields=['stage'])
    return JsonResponse({'status': 'success', 'stage': stage})

