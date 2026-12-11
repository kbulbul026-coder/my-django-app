import shutil
import tempfile
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Expense, Payment, Property, RentRecord, Tenant, TenantDocument
from .roles import VIEW_ONLY_GROUP_NAME

User = get_user_model()


class BaseRentalTestCase(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.user = User.objects.create_user(
            username='landlord',
            password='strong-password-123',
            is_staff=True,
        )
        self.prop = Property.objects.create(
            property_name='Room 101',
            address='Main Road',
            monthly_rent=Decimal('5000.00'),
        )
        self.tenant = Tenant.objects.create(
            name='Amit Kumar',
            phone='09876543210',
            property_assigned=self.prop,
            advance_security=Decimal('5000.00'),
            billing_day=5,
        )

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)


class AuthAndDeleteSecurityTests(BaseRentalTestCase):
    def test_anonymous_user_redirected_to_login(self):
        protected_urls = [
            reverse('dashboard'),
            reverse('add_tenant'),
            reverse('generate_bill', args=[self.tenant.id]),
            reverse('tenant_bills', args=[self.tenant.id]),
            reverse('expense_list'),
            reverse('add_expense'),
            reverse('inactive_tenants'),
            reverse('tenant_documents', args=[self.tenant.id]),
        ]
        for url in protected_urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, f'Expected redirect for {url}')
            self.assertIn(reverse('login'), response.url)

    def test_delete_payment_requires_post(self):
        self.client.force_login(self.user)
        record = RentRecord.objects.create(
            tenant=self.tenant,
            month_year='August 2026',
            rent_amount=Decimal('5000.00'),
            total_due=Decimal('5000.00'),
        )
        payment = Payment.objects.create(
            rent_record=record,
            amount=Decimal('2000.00'),
            payment_method='CASH',
            payment_date=date(2026, 8, 5),
        )
        record.sync_from_payments()

        get_resp = self.client.get(reverse('delete_payment', args=[payment.id]))
        self.assertEqual(get_resp.status_code, 405)
        self.assertTrue(Payment.objects.filter(id=payment.id).exists())

        post_resp = self.client.post(reverse('delete_payment', args=[payment.id]))
        self.assertEqual(post_resp.status_code, 302)
        self.assertFalse(Payment.objects.filter(id=payment.id).exists())
        record.refresh_from_db()
        self.assertEqual(record.amount_paid, Decimal('0.00'))
        self.assertEqual(record.status, 'PENDING')
        self.assertIsNone(record.payment_method)
        self.assertIsNone(record.payment_date)

    def test_delete_document_requires_post(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            self.client.force_login(self.user)
            doc = TenantDocument.objects.create(
                tenant=self.tenant,
                document_type='AADHAAR',
                title='Front',
                file=SimpleUploadedFile('id.png', b'png-bytes', content_type='image/png'),
            )

            get_resp = self.client.get(reverse('delete_document', args=[doc.id]))
            self.assertEqual(get_resp.status_code, 405)
            self.assertTrue(TenantDocument.objects.filter(id=doc.id).exists())

            post_resp = self.client.post(reverse('delete_document', args=[doc.id]))
            self.assertEqual(post_resp.status_code, 302)
            self.assertFalse(TenantDocument.objects.filter(id=doc.id).exists())


@override_settings(GOOGLE_SHEET_ID='', GEMINI_API_KEY='')
class PaymentSyncAndValidationTests(BaseRentalTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.record = RentRecord.objects.create(
            tenant=self.tenant,
            month_year='September 2026',
            rent_amount=Decimal('5000.00'),
            electricity_units=50,
            electricity_charge=Decimal('400.00'),
            total_due=Decimal('5400.00'),
        )

    def test_partial_then_final_payment_keeps_sync(self):
        resp1 = self.client.post(reverse('record_payment', args=[self.record.id]), {
            'amount': '2000.00',
            'payment_method': 'CASH',
            'payment_date': '2026-09-05',
            'note': 'Part 1',
        })
        self.assertEqual(resp1.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.amount_paid, Decimal('2000.00'))
        self.assertEqual(self.record.status, 'PARTIAL')

        # Overpayment beyond remaining (3400) must be rejected
        over_resp = self.client.post(reverse('record_payment', args=[self.record.id]), {
            'amount': '4000.00',
            'payment_method': 'DIGITAL',
            'payment_date': '2026-09-06',
        })
        self.assertEqual(over_resp.status_code, 200)
        self.assertContains(over_resp, 'cannot exceed')
        self.assertEqual(self.record.payments.count(), 1)

        resp2 = self.client.post(reverse('record_payment', args=[self.record.id]), {
            'amount': '3400.00',
            'payment_method': 'DIGITAL',
            'payment_date': '2026-09-10',
            'note': 'Final',
        })
        self.assertEqual(resp2.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.amount_paid, Decimal('5400.00'))
        self.assertEqual(self.record.status, 'PAID')
        self.assertEqual(self.record.payment_method, 'DIGITAL')
        self.assertEqual(self.record.payment_date, date(2026, 9, 10))

    def test_edit_single_payment_and_edit_payment_stay_synced(self):
        self.client.post(reverse('record_payment', args=[self.record.id]), {
            'amount': '1000.00',
            'payment_method': 'CASH',
            'payment_date': '2026-09-05',
        })
        payment = self.record.payments.first()

        # Cannot edit single payment above total_due
        bad_edit = self.client.post(reverse('edit_single_payment', args=[payment.id]), {
            'amount': '6000.00',
            'payment_method': 'CASH',
            'payment_date': '2026-09-05',
        })
        self.assertEqual(bad_edit.status_code, 200)
        self.assertContains(bad_edit, 'cannot exceed')

        ok_edit = self.client.post(reverse('edit_single_payment', args=[payment.id]), {
            'amount': '2500.00',
            'payment_method': 'DIGITAL',
            'payment_date': '2026-09-07',
            'note': 'Updated',
        })
        self.assertEqual(ok_edit.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.amount_paid, Decimal('2500.00'))
        self.assertEqual(self.record.payment_method, 'DIGITAL')

        # edit_payment with single Payment updates that Payment instead of desyncing
        resp_bill_edit = self.client.post(reverse('edit_payment', args=[self.record.id]), {
            'amount_paid': '5400.00',
            'payment_method': 'CASH',
            'payment_date': '2026-09-08',
        })
        self.assertEqual(resp_bill_edit.status_code, 302)
        self.record.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(self.record.amount_paid, Decimal('5400.00'))
        self.assertEqual(payment.amount, Decimal('5400.00'))
        self.assertEqual(self.record.status, 'PAID')

    def test_duplicate_bill_and_invalid_inputs_rejected(self):
        dup_resp = self.client.post(reverse('generate_bill', args=[self.tenant.id]), {
            'month_year': 'September 2026',
            'rent_amount': '5000',
            'units': '10',
            'rate': '8',
        })
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, 'already exists')

        bad_tenant = self.client.post(reverse('add_tenant'), {
            'name': 'Ravi',
            'phone': '9999999999',
            'property': str(self.prop.id),
            'billing_day': '31',
            'advance_security': '0',
        })
        self.assertEqual(bad_tenant.status_code, 200)
        self.assertContains(bad_tenant, 'Billing day')

        bad_expense = self.client.post(reverse('add_expense'), {
            'date': '2026-09-01',
            'amount': '-50',
            'category': 'WATER',
            'payment_method': 'CASH',
        })
        self.assertEqual(bad_expense.status_code, 200)
        self.assertContains(bad_expense, 'at least 0.01')
        self.assertEqual(Expense.objects.count(), 0)


@override_settings(
    GOOGLE_SHEET_ID='',
    GEMINI_API_KEY='',
    UPI_ID='owner@ybl',
    UPI_NAME='Rajesh Hansda',
)
class DocumentUpiAndWhatsappTests(BaseRentalTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_document_upload_blocks_html_and_serves_valid_pdf_with_auth(self):
        with override_settings(MEDIA_ROOT=self.temp_media):
            bad_file = SimpleUploadedFile('xss.html', b'<script>alert(1)</script>', content_type='text/html')
            bad_resp = self.client.post(reverse('tenant_documents', args=[self.tenant.id]), {
                'document_type': 'OTHER',
                'title': 'Bad',
                'file': bad_file,
            })
            self.assertEqual(bad_resp.status_code, 200)
            self.assertContains(bad_resp, 'Unsupported file type')
            self.assertEqual(TenantDocument.objects.count(), 0)

            good_file = SimpleUploadedFile('agreement.pdf', b'%PDF-1.4 test', content_type='application/pdf')
            good_resp = self.client.post(reverse('tenant_documents', args=[self.tenant.id]), {
                'document_type': 'AGREEMENT',
                'title': 'Lease',
                'file': good_file,
            })
            self.assertEqual(good_resp.status_code, 302)
            doc = TenantDocument.objects.get()

            view_resp = self.client.get(reverse('view_document', args=[doc.id]))
            self.assertEqual(view_resp.status_code, 200)
            view_resp.close()

            self.client.logout()
            anon_view = self.client.get(reverse('view_document', args=[doc.id]))
            self.assertEqual(anon_view.status_code, 302)

    def test_upi_qr_encodes_params_and_whatsapp_normalizes_leading_zero(self):
        record = RentRecord.objects.create(
            tenant=self.tenant,
            month_year='October 2026',
            rent_amount=Decimal('5000.00'),
            total_due=Decimal('5000.00'),
        )
        qr_resp = self.client.get(reverse('upi_qr', args=[record.id]))
        self.assertEqual(qr_resp.status_code, 200)
        self.assertIn('pn=Rajesh+Hansda', qr_resp.context['upi_link'])
        self.assertIn('am=5000.00', qr_resp.context['upi_link'])

        wa_resp = self.client.get(reverse('send_whatsapp', args=[record.id]))
        self.assertEqual(wa_resp.status_code, 302)
        self.assertTrue(wa_resp.url.startswith('https://wa.me/919876543210?text='))


@override_settings(GOOGLE_SHEET_ID='', GEMINI_API_KEY='', UPI_NAME='Rajesh Hansda')
class NewFeaturesTests(BaseRentalTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_property_list_add_and_edit(self):
        resp = self.client.post(reverse('add_property'), {
            'property_name': 'Room 102',
            'address': 'Second Floor',
            'monthly_rent': '6500.00',
        })
        self.assertEqual(resp.status_code, 302)
        prop2 = Property.objects.get(property_name='Room 102')

        edit_resp = self.client.post(reverse('edit_property', args=[prop2.id]), {
            'property_name': 'Room 102-A',
            'address': 'Second Floor East',
            'monthly_rent': '7000.00',
        })
        self.assertEqual(edit_resp.status_code, 302)
        prop2.refresh_from_db()
        self.assertEqual(prop2.property_name, 'Room 102-A')
        self.assertEqual(prop2.monthly_rent, Decimal('7000.00'))

        list_resp = self.client.get(reverse('property_list'))
        self.assertContains(list_resp, 'Room 102-A')

    def test_dashboard_filters_and_pending_card(self):
        RentRecord.objects.create(
            tenant=self.tenant,
            month_year='November 2026',
            rent_amount=Decimal('5000.00'),
            total_due=Decimal('5000.00'),
            amount_paid=Decimal('1500.00'),
            status='PARTIAL',
        )
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'बाकी बकाया')
        self.assertEqual(resp.context['total_pending'], Decimal('3500.00'))

        filtered = self.client.get(reverse('dashboard'), {'q': 'Amit', 'status': 'PARTIAL'})
        self.assertEqual(len(filtered.context['tenant_rows']), 1)

        empty = self.client.get(reverse('dashboard'), {'status': 'PAID'})
        self.assertEqual(len(empty.context['tenant_rows']), 0)

    def test_month_picker_and_bulk_generate_bills(self):
        resp = self.client.post(reverse('generate_bill', args=[self.tenant.id]), {
            'month_input': '2026-11',
            'rent_amount': '5000',
            'units': '20',
            'rate': '8',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            RentRecord.objects.filter(tenant=self.tenant, month_year='November 2026', total_due=Decimal('5160.00')).exists()
        )

        # Add second tenant and bulk-generate December 2026
        t2 = Tenant.objects.create(
            name='Sita Devi',
            phone='9123456789',
            property_assigned=self.prop,
            billing_day=10,
        )
        bulk_resp = self.client.post(reverse('bulk_generate_bills'), {
            'month_input': '2026-12',
            'tenant_ids': [str(self.tenant.id), str(t2.id)],
            f'rent_{self.tenant.id}': '5000',
            f'units_{self.tenant.id}': '10',
            f'rate_{self.tenant.id}': '8',
            f'rent_{t2.id}': '5200',
            f'units_{t2.id}': '0',
            f'rate_{t2.id}': '8',
        })
        self.assertEqual(bulk_resp.status_code, 302)
        self.assertEqual(RentRecord.objects.filter(month_year='December 2026').count(), 2)

    def test_edit_move_out_settlement_and_reactivate_tenant(self):
        edit_resp = self.client.post(reverse('edit_tenant', args=[self.tenant.id]), {
            'name': 'Amit Verma',
            'phone': '9876543211',
            'property': str(self.prop.id),
            'billing_day': '12',
            'advance_security': '6000.00',
        })
        self.assertEqual(edit_resp.status_code, 302)
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.name, 'Amit Verma')
        self.assertEqual(self.tenant.billing_day, 12)

        move_resp = self.client.post(reverse('move_out', args=[self.tenant.id]), {
            'move_out_date': '2026-12-01',
            'security_refunded': '5500.00',
            'move_out_note': 'Deducted 500 for cleaning',
        })
        self.assertEqual(move_resp.status_code, 302)
        self.tenant.refresh_from_db()
        self.assertFalse(self.tenant.is_active)
        self.assertEqual(self.tenant.security_refunded, Decimal('5500.00'))

        # Reactivate requires POST
        self.assertEqual(self.client.get(reverse('reactivate_tenant', args=[self.tenant.id])).status_code, 405)
        react_resp = self.client.post(reverse('reactivate_tenant', args=[self.tenant.id]))
        self.assertEqual(react_resp.status_code, 302)
        self.tenant.refresh_from_db()
        self.assertTrue(self.tenant.is_active)
        self.assertIsNone(self.tenant.move_out_date)

    def test_expense_filter_edit_delete_and_csv_exports_and_receipt(self):
        exp = Expense.objects.create(
            date=date(2026, 12, 2),
            amount=Decimal('1200.00'),
            category='WATER',
            property=self.prop,
            payment_method='CASH',
            description='Tanker',
        )
        Expense.objects.create(
            date=date(2026, 11, 15),
            amount=Decimal('500.00'),
            category='CLEANING',
            payment_method='DIGITAL',
        )

        filtered = self.client.get(reverse('expense_list'), {'month': '2026-12', 'category': 'WATER'})
        self.assertEqual(filtered.context['total_expense'], Decimal('1200.00'))

        edit_resp = self.client.post(reverse('edit_expense', args=[exp.id]), {
            'date': '2026-12-03',
            'amount': '1350.00',
            'category': 'WATER',
            'property': str(self.prop.id),
            'payment_method': 'DIGITAL',
            'description': 'Tanker updated',
        })
        self.assertEqual(edit_resp.status_code, 302)
        exp.refresh_from_db()
        self.assertEqual(exp.amount, Decimal('1350.00'))

        csv_exp = self.client.get(reverse('export_expenses_csv'), {'month': '2026-12'})
        self.assertEqual(csv_exp.status_code, 200)
        self.assertIn('Tanker updated', csv_exp.content.decode('utf-8'))

        # Delete expense requires POST
        self.assertEqual(self.client.get(reverse('delete_expense', args=[exp.id])).status_code, 405)
        del_resp = self.client.post(reverse('delete_expense', args=[exp.id]))
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(Expense.objects.filter(id=exp.id).exists())

        # Receipt and Bills CSV
        record = RentRecord.objects.create(
            tenant=self.tenant,
            month_year='December 2026',
            rent_amount=Decimal('5000.00'),
            total_due=Decimal('5000.00'),
        )
        receipt = self.client.get(reverse('bill_receipt', args=[record.id]))
        self.assertEqual(receipt.status_code, 200)
        self.assertContains(receipt, 'RENT RECEIPT')

        csv_bills = self.client.get(reverse('export_bills_csv'))
        self.assertEqual(csv_bills.status_code, 200)
        self.assertIn('December 2026', csv_bills.content.decode('utf-8'))


@override_settings(GOOGLE_SHEET_ID='', GEMINI_API_KEY='', UPI_ID='owner@ybl', UPI_NAME='Rajesh Hansda')
class TenantPortalAndAccessControlTests(BaseRentalTestCase):
    def setUp(self):
        super().setUp()
        self.other_tenant = Tenant.objects.create(
            name='Ramesh Singh',
            phone='9111111111',
            property_assigned=self.prop,
            billing_day=15,
        )
        self.my_record = RentRecord.objects.create(
            tenant=self.tenant,
            month_year='December 2026',
            rent_amount=Decimal('5000.00'),
            total_due=Decimal('5000.00'),
        )
        self.other_record = RentRecord.objects.create(
            tenant=self.other_tenant,
            month_year='December 2026',
            rent_amount=Decimal('6000.00'),
            total_due=Decimal('6000.00'),
        )

    def test_owner_creates_tenant_login_and_tenant_portal_isolates_data(self):
        self.client.force_login(self.user)
        create_resp = self.client.post(reverse('manage_tenant_login', args=[self.tenant.id]), {
            'action': 'save',
            'username': '9876543210',
            'password': 'TenantLogin@2026',
        })
        self.assertEqual(create_resp.status_code, 200)
        self.tenant.refresh_from_db()
        self.assertIsNotNone(self.tenant.user)
        self.assertFalse(self.tenant.user.is_staff)
        self.assertFalse(self.tenant.user.is_superuser)

        with override_settings(MEDIA_ROOT=self.temp_media):
            my_doc = TenantDocument.objects.create(
                tenant=self.tenant,
                document_type='AADHAAR',
                title='My ID',
                file=SimpleUploadedFile('mine.png', b'png', content_type='image/png'),
            )
            other_doc = TenantDocument.objects.create(
                tenant=self.other_tenant,
                document_type='AADHAAR',
                title='Other ID',
                file=SimpleUploadedFile('other.png', b'png', content_type='image/png'),
            )

            # Switch to tenant account
            self.client.force_login(self.tenant.user)

            # Dashboard redirects tenant to tenant_portal
            dash_resp = self.client.get(reverse('dashboard'))
            self.assertRedirects(dash_resp, reverse('tenant_portal'))

            portal_resp = self.client.get(reverse('tenant_portal'))
            self.assertEqual(portal_resp.status_code, 200)
            self.assertContains(portal_resp, 'Amit Kumar')
            self.assertContains(portal_resp, '₹5000.00')
            self.assertNotContains(portal_resp, 'Ramesh Singh')

            # Allowed on own receipt, UPI QR, and document
            self.assertEqual(self.client.get(reverse('bill_receipt', args=[self.my_record.id])).status_code, 200)
            qr_resp = self.client.get(reverse('upi_qr', args=[self.my_record.id]))
            self.assertEqual(qr_resp.status_code, 200)
            self.assertNotContains(qr_resp, 'Payment Received → Record it')

            own_doc_resp = self.client.get(reverse('view_document', args=[my_doc.id]))
            self.assertEqual(own_doc_resp.status_code, 200)
            own_doc_resp.close()

            # Forbidden (403) on other tenant's resources (IDOR checks)
            self.assertEqual(self.client.get(reverse('bill_receipt', args=[self.other_record.id])).status_code, 403)
            self.assertEqual(self.client.get(reverse('upi_qr', args=[self.other_record.id])).status_code, 403)
            self.assertEqual(self.client.get(reverse('view_document', args=[other_doc.id])).status_code, 403)

            # Forbidden (403) on owner-only endpoints
            owner_only_urls = [
                reverse('property_list'),
                reverse('add_tenant'),
                reverse('edit_tenant', args=[self.tenant.id]),
                reverse('manage_tenant_login', args=[self.tenant.id]),
                reverse('generate_bill', args=[self.tenant.id]),
                reverse('bulk_generate_bills'),
                reverse('tenant_bills', args=[self.tenant.id]),
                reverse('record_payment', args=[self.my_record.id]),
                reverse('expense_list'),
                reverse('add_expense'),
                reverse('export_bills_csv'),
                reverse('tenant_documents', args=[self.tenant.id]),
            ]
            for url in owner_only_urls:
                self.assertEqual(self.client.get(url).status_code, 403, f'Expected 403 for tenant on {url}')

    def test_owner_can_toggle_and_unlink_tenant_login(self):
        tenant_user = User.objects.create_user(username='amit_u', password='TenantLogin@2026')
        self.tenant.user = tenant_user
        self.tenant.save(update_fields=['user'])

        self.client.force_login(self.user)
        self.client.post(reverse('manage_tenant_login', args=[self.tenant.id]), {'action': 'toggle_active'})
        tenant_user.refresh_from_db()
        self.assertFalse(tenant_user.is_active)

        self.client.post(reverse('manage_tenant_login', args=[self.tenant.id]), {'action': 'unlink'})
        self.tenant.refresh_from_db()
        self.assertIsNone(self.tenant.user)


class PwaEndpointsTests(TestCase):
    def test_manifest_service_worker_and_offline_accessible_without_login(self):
        manifest_resp = self.client.get(reverse('pwa_manifest'))
        self.assertEqual(manifest_resp.status_code, 200)
        self.assertEqual(manifest_resp['Content-Type'], 'application/manifest+json')
        data = manifest_resp.json()
        self.assertEqual(data['display'], 'standalone')
        self.assertEqual(data['start_url'], '/')
        self.assertEqual(len(data['icons']), 4)
        purposes = {(icon['sizes'], icon['purpose']) for icon in data['icons']}
        self.assertEqual(purposes, {
            ('192x192', 'any'),
            ('192x192', 'maskable'),
            ('512x512', 'any'),
            ('512x512', 'maskable'),
        })

        sw_resp = self.client.get(reverse('pwa_sw'))
        self.assertEqual(sw_resp.status_code, 200)
        self.assertIn('javascript', sw_resp['Content-Type'])
        self.assertEqual(sw_resp['Service-Worker-Allowed'], '/')
        self.assertContains(sw_resp, reverse('pwa_offline'))

        offline_resp = self.client.get(reverse('pwa_offline'))
        self.assertEqual(offline_resp.status_code, 200)
        self.assertContains(offline_resp, 'Offline')

        login_resp = self.client.get(reverse('login'))
        self.assertContains(login_resp, reverse('pwa_manifest'))
        self.assertContains(login_resp, reverse('pwa_sw'))
        self.assertContains(login_resp, reverse('privacy_policy'))
        with override_settings(FLUTTER_APK_URL='https://example.com/kiraya.apk'):
            apk_login_resp = self.client.get(reverse('login'))
            self.assertContains(apk_login_resp, 'https://example.com/kiraya.apk')

    def test_assetlinks_and_privacy_policy_endpoints(self):
        empty_resp = self.client.get(reverse('assetlinks_json'))
        self.assertEqual(empty_resp.status_code, 200)
        self.assertEqual(empty_resp['Content-Type'], 'application/json')
        self.assertEqual(empty_resp.json(), [])

        with override_settings(
            ANDROID_PACKAGE_NAME='com.kbulbul.kirayaapp',
            ANDROID_ASSETLINKS_SHA256=['AA:BB:CC:DD'],
        ):
            configured_resp = self.client.get(reverse('assetlinks_json'))
            self.assertEqual(configured_resp.status_code, 200)
            payload = configured_resp.json()
            self.assertEqual(len(payload), 1)
            self.assertEqual(payload[0]['target']['package_name'], 'com.kbulbul.kirayaapp')
            self.assertEqual(payload[0]['target']['sha256_cert_fingerprints'], ['AA:BB:CC:DD'])

        privacy_resp = self.client.get(reverse('privacy_policy'))
        self.assertEqual(privacy_resp.status_code, 200)
        self.assertContains(privacy_resp, 'Privacy Policy')

    def test_sheets_configured_with_json_env(self):
        from .sheets_helper import _sheets_configured

        with override_settings(GOOGLE_SHEET_ID='', GOOGLE_SHEETS_CREDENTIALS_JSON='', GOOGLE_SHEETS_CREDENTIALS=''):
            self.assertFalse(_sheets_configured())

        with override_settings(
            GOOGLE_SHEET_ID='sheet-123',
            GOOGLE_SHEETS_CREDENTIALS_JSON='{"type":"service_account"}',
            GOOGLE_SHEETS_CREDENTIALS='',
        ):
            self.assertTrue(_sheets_configured())


class ViewOnlyRoleTests(BaseRentalTestCase):
    def setUp(self):
        super().setUp()
        self.viewer = User.objects.create_user(
            username='viewer_staff',
            password='ViewerPassword@2026',
            is_staff=False,
            is_superuser=False,
        )
        viewer_group, _ = Group.objects.get_or_create(name=VIEW_ONLY_GROUP_NAME)
        self.viewer.groups.add(viewer_group)

        self.record = RentRecord.objects.create(
            tenant=self.tenant,
            month_year='March 2026',
            rent_amount=Decimal('5000.00'),
            electricity_units=0,
            electricity_charge=Decimal('0.00'),
            total_due=Decimal('5000.00'),
            amount_paid=Decimal('2000.00'),
            status='PARTIAL',
            payment_method='CASH',
            payment_date=date(2026, 3, 5),
        )
        self.payment = Payment.objects.create(
            rent_record=self.record,
            amount=Decimal('2000.00'),
            payment_method='CASH',
            payment_date=date(2026, 3, 5),
            note='Part 1',
        )
        self.expense = Expense.objects.create(
            date=date(2026, 3, 6),
            amount=Decimal('500.00'),
            category='MAINTENANCE',
            property=self.prop,
            description='Tap fix',
            payment_method='CASH',
        )
        with override_settings(MEDIA_ROOT=self.temp_media):
            self.doc = TenantDocument.objects.create(
                tenant=self.tenant,
                document_type='AADHAAR',
                title='Aadhaar',
                file=SimpleUploadedFile('aadhaar.png', b'\x89PNG\r\n\x1a\n', content_type='image/png'),
            )

    def test_viewer_can_access_read_only_views_and_ui_hides_mutations(self):
        self.client.force_login(self.viewer)

        with override_settings(MEDIA_ROOT=self.temp_media, UPI_ID='owner@ybl', UPI_NAME='Owner'):
            read_only_urls = [
                reverse('dashboard'),
                reverse('property_list'),
                reverse('tenant_bills', args=[self.tenant.id]),
                reverse('bill_receipt', args=[self.record.id]),
                reverse('upi_qr', args=[self.record.id]),
                reverse('inactive_tenants'),
                reverse('expense_list'),
                reverse('tenant_documents', args=[self.tenant.id]),
                reverse('view_document', args=[self.doc.id]),
                reverse('export_bills_csv'),
                reverse('export_expenses_csv'),
            ]
            for url in read_only_urls:
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200, f'Expected 200 for viewer on {url}')

            dash_resp = self.client.get(reverse('dashboard'))
            self.assertContains(dash_resp, 'View Only')
            self.assertNotContains(dash_resp, 'Bulk Generate Bills')
            self.assertNotContains(dash_resp, '+ नया किरायेदार जोड़ें')
            self.assertNotContains(dash_resp, 'Set Login')

            bills_resp = self.client.get(reverse('tenant_bills', args=[self.tenant.id]))
            self.assertContains(bills_resp, 'Receipt')
            self.assertNotContains(bills_resp, 'Record Payment')
            self.assertNotContains(bills_resp, '+ नया बिल')

            docs_resp = self.client.get(reverse('tenant_documents', args=[self.tenant.id]))
            self.assertContains(docs_resp, 'View')
            self.assertNotContains(docs_resp, 'Upload New Document')

            exp_resp = self.client.get(reverse('expense_list'))
            self.assertNotContains(exp_resp, '+ नया खर्च')

            prop_resp = self.client.get(reverse('property_list'))
            self.assertNotContains(prop_resp, '+ Add Property')

    def test_viewer_blocked_from_write_views_and_django_admin(self):
        self.client.force_login(self.viewer)

        # Django admin must reject non-staff viewer (redirects to admin login)
        admin_resp = self.client.get('/admin/')
        self.assertEqual(admin_resp.status_code, 302)
        self.assertIn('/admin/login/', admin_resp['Location'])

        get_forbidden = [
            reverse('add_property'),
            reverse('edit_property', args=[self.prop.id]),
            reverse('add_tenant'),
            reverse('edit_tenant', args=[self.tenant.id]),
            reverse('manage_tenant_login', args=[self.tenant.id]),
            reverse('move_out', args=[self.tenant.id]),
            reverse('generate_bill', args=[self.tenant.id]),
            reverse('bulk_generate_bills'),
            reverse('record_payment', args=[self.record.id]),
            reverse('edit_payment', args=[self.record.id]),
            reverse('edit_single_payment', args=[self.payment.id]),
            reverse('send_whatsapp', args=[self.record.id]),
            reverse('add_expense'),
            reverse('edit_expense', args=[self.expense.id]),
        ]
        for url in get_forbidden:
            self.assertEqual(self.client.get(url).status_code, 403, f'Expected 403 GET on {url}')

        post_forbidden = [
            reverse('add_property'),
            reverse('add_tenant'),
            reverse('record_payment', args=[self.record.id]),
            reverse('delete_payment', args=[self.payment.id]),
            reverse('reactivate_tenant', args=[self.tenant.id]),
            reverse('add_expense'),
            reverse('delete_expense', args=[self.expense.id]),
            reverse('tenant_documents', args=[self.tenant.id]),
            reverse('delete_document', args=[self.doc.id]),
        ]
        for url in post_forbidden:
            self.assertEqual(self.client.post(url, {}).status_code, 403, f'Expected 403 POST on {url}')


