import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import List, Dict, Any
from datetime import datetime
import logging

from app.models import User, Alert
from app.core.config import settings

logger = logging.getLogger(__name__)

class NotificationService:
    """Service for sending notifications about alerts and screening results."""
    
    def __init__(self):
        # Email configuration - these would typically come from settings
        self.smtp_server = getattr(settings, 'SMTP_SERVER', 'smtp.gmail.com')
        self.smtp_port = getattr(settings, 'SMTP_PORT', 587)
        self.smtp_username = getattr(settings, 'SMTP_USERNAME', '')
        self.smtp_password = getattr(settings, 'SMTP_PASSWORD', '')
        self.from_email = getattr(settings, 'FROM_EMAIL', 'noreply@sanctionsguard.com')
        
    def send_alert_email(self, user: User, alerts: List[Alert]) -> bool:
        """Send email notification for new alerts."""
        try:
            if not alerts:
                return True
            
            # Group alerts by severity for better organization
            alerts_by_severity = {
                'critical': [a for a in alerts if a.severity.value == 'critical'],
                'high': [a for a in alerts if a.severity.value == 'high'],
                'medium': [a for a in alerts if a.severity.value == 'medium'],
                'low': [a for a in alerts if a.severity.value == 'low']
            }
            
            # Generate email content
            subject = self._generate_alert_email_subject(alerts)
            html_content = self._generate_alert_email_html(user, alerts, alerts_by_severity)
            text_content = self._generate_alert_email_text(user, alerts, alerts_by_severity)
            
            # Send email
            return self._send_email(
                to_email=user.email,
                subject=subject,
                html_content=html_content,
                text_content=text_content
            )
            
        except Exception as e:
            logger.error(f"Failed to send alert email to {user.email}: {str(e)}")
            return False
    
    def send_watchlist_summary_email(self, user: User, watchlist_data: Dict[str, Any]) -> bool:
        """Send periodic summary email for watchlist activity."""
        try:
            subject = f"Watchlist Summary - {watchlist_data.get('period', 'Recent Activity')}"
            html_content = self._generate_summary_email_html(user, watchlist_data)
            text_content = self._generate_summary_email_text(user, watchlist_data)
            
            return self._send_email(
                to_email=user.email,
                subject=subject,
                html_content=html_content,
                text_content=text_content
            )
            
        except Exception as e:
            logger.error(f"Failed to send summary email to {user.email}: {str(e)}")
            return False
    
    def _send_email(self, to_email: str, subject: str, html_content: str, text_content: str) -> bool:
        """Send an email using SMTP."""
        try:
            # Skip sending if SMTP is not configured
            if not self.smtp_username or not self.smtp_password:
                logger.warning("SMTP not configured, skipping email send")
                return True
            
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = self.from_email
            msg['To'] = to_email
            
            # Add text and HTML parts
            text_part = MIMEText(text_content, 'plain')
            html_part = MIMEText(html_content, 'html')
            
            msg.attach(text_part)
            msg.attach(html_part)
            
            # Send email
            with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                server.starttls()
                server.login(self.smtp_username, self.smtp_password)
                server.send_message(msg)
            
            logger.info(f"Email sent successfully to {to_email}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send email to {to_email}: {str(e)}")
            return False
    
    def _generate_alert_email_subject(self, alerts: List[Alert]) -> str:
        """Generate email subject for alert notifications."""
        if len(alerts) == 1:
            alert = alerts[0]
            return f"🚨 {alert.severity.value.upper()} Alert: {alert.title}"
        else:
            critical_count = len([a for a in alerts if a.severity.value == 'critical'])
            high_count = len([a for a in alerts if a.severity.value == 'high'])
            
            if critical_count > 0:
                return f"🚨 {len(alerts)} New Alerts ({critical_count} Critical)"
            elif high_count > 0:
                return f"⚠️ {len(alerts)} New Alerts ({high_count} High Priority)"
            else:
                return f"📋 {len(alerts)} New Alerts - Review Required"
    
    def _generate_alert_email_html(self, user: User, alerts: List[Alert], alerts_by_severity: Dict[str, List[Alert]]) -> str:
        """Generate HTML email content for alerts."""
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: Arial, sans-serif; margin: 0; padding: 20px; background-color: #f5f5f5; }}
                .container {{ background-color: white; padding: 30px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
                .header {{ border-bottom: 2px solid #e0e0e0; padding-bottom: 20px; margin-bottom: 30px; }}
                .logo {{ font-size: 24px; font-weight: bold; color: #2c3e50; }}
                .alert-section {{ margin-bottom: 30px; }}
                .severity-critical {{ border-left: 4px solid #e74c3c; background-color: #fdf2f2; }}
                .severity-high {{ border-left: 4px solid #f39c12; background-color: #fef9e7; }}
                .severity-medium {{ border-left: 4px solid #f1c40f; background-color: #fffbf0; }}
                .severity-low {{ border-left: 4px solid #3498db; background-color: #f0f8ff; }}
                .alert-item {{ padding: 15px; margin: 10px 0; border-radius: 4px; }}
                .alert-title {{ font-weight: bold; font-size: 16px; margin-bottom: 8px; }}
                .alert-details {{ font-size: 14px; color: #666; }}
                .score {{ font-weight: bold; color: #e74c3c; }}
                .footer {{ margin-top: 30px; padding-top: 20px; border-top: 1px solid #e0e0e0; font-size: 12px; color: #999; }}
                .button {{ display: inline-block; padding: 12px 24px; background-color: #3498db; color: white; text-decoration: none; border-radius: 4px; margin: 10px 0; }}
            </style>
        </head>
        <body>
            <div class="container">
                <div class="header">
                    <div class="logo">🛡️ SanctionsGuard Pro</div>
                    <h2>New Alert Notification</h2>
                    <p>Dear {user.full_name or user.username},</p>
                    <p>We have detected {len(alerts)} new alert(s) that require your attention.</p>
                </div>
        """
        
        # Add alerts by severity
        for severity, severity_alerts in alerts_by_severity.items():
            if not severity_alerts:
                continue
                
            severity_icon = {
                'critical': '🚨',
                'high': '⚠️',
                'medium': '📋',
                'low': 'ℹ️'
            }.get(severity, '📋')
            
            html += f"""
                <div class="alert-section">
                    <h3>{severity_icon} {severity.upper()} Priority Alerts ({len(severity_alerts)})</h3>
            """
            
            for alert in severity_alerts[:5]:  # Limit to 5 alerts per severity
                html += f"""
                    <div class="alert-item severity-{severity}">
                        <div class="alert-title">{alert.title}</div>
                        <div class="alert-details">
                            <strong>Entity:</strong> {alert.monitored_entity.name}<br>
                            <strong>Match:</strong> {alert.matched_entity_name}<br>
                            <strong>Score:</strong> <span class="score">{alert.match_score:.1f}%</span><br>
                            <strong>Source:</strong> {alert.data_source or 'Unknown'}<br>
                            <strong>Time:</strong> {alert.triggered_at.strftime('%Y-%m-%d %H:%M UTC')}<br>
                            {f'<strong>Description:</strong> {alert.description[:200]}...' if alert.description else ''}
                        </div>
                    </div>
                """
            
            if len(severity_alerts) > 5:
                html += f"<p><em>... and {len(severity_alerts) - 5} more {severity} priority alerts</em></p>"
            
            html += "</div>"
        
        html += f"""
                <div style="text-align: center; margin: 30px 0;">
                    <a href="{getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')}/alerts" class="button">
                        Review All Alerts →
                    </a>
                </div>
                
                <div class="footer">
                    <p>This is an automated notification from SanctionsGuard Pro. Please review these alerts promptly to ensure compliance.</p>
                    <p>If you no longer wish to receive these notifications, you can adjust your settings in the watchlist configuration.</p>
                </div>
            </div>
        </body>
        </html>
        """
        
        return html
    
    def _generate_alert_email_text(self, user: User, alerts: List[Alert], alerts_by_severity: Dict[str, List[Alert]]) -> str:
        """Generate plain text email content for alerts."""
        text = f"""
SanctionsGuard Pro - Alert Notification

Dear {user.full_name or user.username},

We have detected {len(alerts)} new alert(s) that require your attention.

"""
        
        # Add alerts by severity
        for severity, severity_alerts in alerts_by_severity.items():
            if not severity_alerts:
                continue
                
            text += f"\n{severity.upper()} PRIORITY ALERTS ({len(severity_alerts)}):\n"
            text += "=" * 50 + "\n"
            
            for i, alert in enumerate(severity_alerts[:5], 1):
                text += f"""
{i}. {alert.title}
   Entity: {alert.monitored_entity.name}
   Match: {alert.matched_entity_name}
   Score: {alert.match_score:.1f}%
   Source: {alert.data_source or 'Unknown'}
   Time: {alert.triggered_at.strftime('%Y-%m-%d %H:%M UTC')}
"""
                if alert.description:
                    text += f"   Description: {alert.description[:200]}...\n"
            
            if len(severity_alerts) > 5:
                text += f"\n... and {len(severity_alerts) - 5} more {severity} priority alerts\n"
        
        text += f"""

To review and manage these alerts, please visit:
{getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')}/alerts

---
This is an automated notification from SanctionsGuard Pro.
Please review these alerts promptly to ensure compliance.
"""
        
        return text
    
    def _generate_summary_email_html(self, user: User, data: Dict[str, Any]) -> str:
        """Generate HTML content for summary emails."""
        # This would generate a comprehensive summary email
        # For now, return a simple placeholder
        return f"""
        <html>
        <body>
            <h2>Watchlist Summary for {user.full_name or user.username}</h2>
            <p>Period: {data.get('period', 'N/A')}</p>
            <p>Total Alerts: {data.get('total_alerts', 0)}</p>
            <p>Critical Alerts: {data.get('critical_alerts', 0)}</p>
        </body>
        </html>
        """
    
    def _generate_summary_email_text(self, user: User, data: Dict[str, Any]) -> str:
        """Generate plain text content for summary emails."""
        return f"""
Watchlist Summary for {user.full_name or user.username}

Period: {data.get('period', 'N/A')}
Total Alerts: {data.get('total_alerts', 0)}
Critical Alerts: {data.get('critical_alerts', 0)}
        """