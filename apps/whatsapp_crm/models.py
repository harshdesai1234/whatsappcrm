from django.db import models
from django.conf import settings
from accounts.models import Organization

class WhatsAppConfig(models.Model):
    """Configuration for WhatsApp Cloud API, AI Brain, and Autonomous Dispatch"""
    SCHEDULE_CHOICES = [
        ('24_7', '24/7 — Always On'),
        ('business_hours', 'Business Hours Only'),
        ('after_hours', 'After Hours & Weekends Only'),
    ]

    tenant = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name='wa_config')
    business_display_name = models.CharField(max_length=255, default='WhatsApp Receptionist')
    
    # Meta Cloud API Credentials
    phone_number_id = models.CharField(max_length=128, blank=True, null=True)
    waba_id = models.CharField(max_length=128, blank=True, null=True, help_text='WhatsApp Business Account ID')
    access_token = models.TextField(blank=True, null=True, help_text='Permanent or System User Access Token')
    webhook_verify_token = models.CharField(max_length=128, default='wh_secret_verify_token_2026')
    connected_phone_number = models.CharField(max_length=32, blank=True, null=True, help_text='e.g. +919845012345')

    # Knowledge & Guardrails
    raw_business_notes = models.TextField(blank=True, default='')
    services_offered = models.TextField(blank=True, default='')
    pricing_model_details = models.TextField(blank=True, default='')
    guardrails_and_faqs = models.TextField(blank=True, default='')
    extracted_knowledge = models.JSONField(default=dict, blank=True)

    # Autonomous & Safety Settings
    is_autonomous_mode = models.BooleanField(default=False)
    auto_reply_delay_seconds = models.PositiveIntegerField(default=30)
    coverage_schedule = models.CharField(max_length=32, choices=SCHEDULE_CHOICES, default='24_7')
    business_hours_start = models.TimeField(default='09:00')
    business_hours_end = models.TimeField(default='18:00')
    business_timezone = models.CharField(max_length=64, default='Asia/Kolkata')
    booking_link = models.CharField(max_length=512, blank=True, default='')
    
    # Routing Rules
    routing_rules = models.JSONField(default=list, blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.business_display_name} ({self.tenant.name})"


class WhatsAppLead(models.Model):
    """Represents a customer / prospect contact in WhatsApp CRM"""
    STAGE_CHOICES = [
        ('new', 'New Inquiry'),
        ('qualified', 'Qualified / Quoting'),
        ('negotiation', 'Contract Negotiation'),
        ('booked', 'Booked / Scheduled'),
        ('won', 'Closed Won'),
        ('lost', 'Closed Lost'),
        ('escalated', 'Escalated to Human'),
    ]

    ORIGIN_CHOICES = [
        ('inbound_receptionist', 'Inbound Message'),
        ('outbound_campaign', 'Outbound Campaign Broadcast'),
    ]

    tenant = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='leads')
    phone_number = models.CharField(max_length=32, db_index=True)
    contact_name = models.CharField(max_length=255, blank=True, default='WhatsApp Contact')
    company_name = models.CharField(max_length=255, blank=True, default='')
    location = models.CharField(max_length=255, blank=True, default='')

    # CRM Stage & Classification
    stage = models.CharField(max_length=32, choices=STAGE_CHOICES, default='new', db_index=True)
    origin = models.CharField(max_length=32, choices=ORIGIN_CHOICES, default='inbound_receptionist')
    qualification_score = models.PositiveIntegerField(default=50)
    cargo_or_service_type = models.CharField(max_length=255, blank=True, default='')
    deal_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    
    # Automation Status
    matched_rule_name = models.CharField(max_length=255, blank=True, default='')
    scheduled_send_at = models.DateTimeField(null=True, blank=True)
    is_human_only = models.BooleanField(default=False)
    escalation_reason = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f"{self.contact_name} ({self.phone_number})"


class WhatsAppMessage(models.Model):
    """Individual WhatsApp message in conversation history"""
    DIRECTION_CHOICES = [
        ('inbound', 'Inbound from Customer'),
        ('outbound', 'Outbound to Customer'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending Dispatch'),
        ('sent', 'Sent'),
        ('delivered', 'Delivered'),
        ('read', 'Read'),
        ('failed', 'Failed'),
    ]

    lead = models.ForeignKey(WhatsAppLead, on_delete=models.CASCADE, related_name='messages')
    direction = models.CharField(max_length=16, choices=DIRECTION_CHOICES)
    body = models.TextField()
    wa_message_id = models.CharField(max_length=128, blank=True, null=True, db_index=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='sent')
    
    is_ai_generated = models.BooleanField(default=False)
    ai_confidence = models.FloatField(default=1.0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.direction} - {self.lead.phone_number}: {self.body[:40]}"


class WhatsAppCampaign(models.Model):
    """Outbound Broadcast Campaign"""
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('scheduled', 'Scheduled'),
        ('running', 'Broadcasting'),
        ('completed', 'Completed'),
        ('paused', 'Paused'),
    ]

    tenant = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='campaigns')
    name = models.CharField(max_length=255)
    template_name = models.CharField(max_length=128, help_text='Pre-approved Meta Template Name')
    template_language = models.CharField(max_length=16, default='en')
    message_content = models.TextField(help_text='Sample message or template body with variables')
    
    total_recipients = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    delivered_count = models.PositiveIntegerField(default=0)
    read_count = models.PositiveIntegerField(default=0)
    replied_count = models.PositiveIntegerField(default=0)

    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='draft')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

