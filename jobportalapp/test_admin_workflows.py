from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from .models import Company, ContactMessage, UserMaster
from .authentication import get_tokens_for_user


class AdminWorkflowTests(TestCase):
    def setUp(self):
        admin_user = get_user_model().objects.create_superuser(
            username='siteadmin',
            email='siteadmin@example.com',
            password='test-password',
        )
        self.client.force_login(admin_user)

    def test_company_admin_action_approves_selected_company(self):
        company_user = UserMaster.objects.create(
            email='company@example.com',
            role='Company',
            otp=0,
            password='hashed-password',
            is_verified=False,
        )
        company = Company.objects.create(
            user_id=company_user,
            firstname='A',
            lastname='Company',
            company_name='Example Co',
        )

        response = self.client.post(
            reverse('admin:jobportalapp_company_changelist'),
            {
                'action': 'approve_selected_companies',
                '_selected_action': [str(company.pk)],
                'index': '0',
            },
        )

        self.assertEqual(response.status_code, 302)
        company_user.refresh_from_db()
        company.refresh_from_db()
        self.assertTrue(company.is_approved)
        self.assertFalse(company_user.is_verified)
        self.assertEqual(len(mail.outbox), 0)

    def test_company_approval_does_not_attempt_email(self):
        company_user = UserMaster.objects.create(
            email='company@example.com',
            role='Company',
            otp=0,
            password='hashed-password',
        )
        company = Company.objects.create(
            user_id=company_user,
            firstname='A',
            lastname='Company',
            company_name='Example Co',
        )

        response = self.client.post(
            reverse('admin:jobportalapp_company_changelist'),
            {
                'action': 'approve_selected_companies',
                '_selected_action': [str(company.pk)],
                'index': '0',
            },
        )

        self.assertEqual(response.status_code, 302)
        company.refresh_from_db()
        self.assertTrue(company.is_approved)
        self.assertEqual(len(mail.outbox), 0)

    def test_contact_message_reply_is_saved_without_sending_email(self):
        contact = ContactMessage.objects.create(
            name='Jane Customer',
            email='jane@example.com',
            subject='Question about a job',
            message='Could you share more details?',
        )
        change_url = reverse('admin:jobportalapp_contactmessage_change', args=[contact.pk])
        page = self.client.get(change_url)
        self.assertNotContains(page, 'Save and send reply')

        response = self.client.post(
            change_url,
            {
                'name': contact.name,
                'email': contact.email,
                'subject': contact.subject,
                'message': contact.message,
                'admin_reply': 'Thanks for reaching out.',
                '_save': 'Save',
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)
        contact.refresh_from_db()
        self.assertEqual(contact.admin_reply, 'Thanks for reaching out.')
        self.assertIsNone(contact.reply_sent_at)
