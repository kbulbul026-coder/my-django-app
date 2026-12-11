import shutil
import tempfile
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Expense, Payment, Property, RentRecord, Tenant, TenantDocument
from .roles import VIEW_ONLY_GROUP_NAME

User = get_user_model()


@override_settings(
    GOOGLE_SHEET_ID='',
    GEMINI_API_KEY='',
    UPI_ID='owner@ybl',
    UPI_NAME='Rajesh Hansda',
)
class RentalApiTests(APITestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.owner = User.objects.create_user(
            username='api_owner',
            password='OwnerPassword@2026',
            is_staff=True,
        )
        self.viewer = User.objects.create_user(
            username='api_viewer',
            password='ViewerPassword@2026',
            is_staff=False,
        )
        viewer_group, _ = Group.objects.get_or_create(name=VIEW_ONLY_GROUP_NAME)
        self.viewer.groups.add(viewer_group)

        self.tenant_user = User.objects.create_user(
            username='api_tenant',
            password='TenantPassword@2026',
        )
        self.prop = Property.objects.create(
            property_name='Room 201',
            address='Second Floor',
            monthly_rent=Decimal('5500.00'),
        )
        self.tenant = Tenant.objects.create(
            user=self.tenant_user,
            name='Rohan Das',
            phone='09876543210',
            property_assigned=self.prop,
            advance_security=Decimal('5500.00'),
            billing_day=5,
        )
        self.other_tenant = Tenant.objects.create(
            name='Mohan Lal',
            phone='9111111111',
            property_assigned=self.prop,
            billing_day=10,
        )
        self.bill = RentRecord.objects.create(
            tenant=self.tenant,
            month_year='December 2026',
            rent_amount=Decimal('5500.00'),
            electricity_units=25,
            electricity_charge=Decimal('200.00'),
            total_due=Decimal('5700.00'),
        )
        self.other_bill = RentRecord.objects.create(
            tenant=self.other_tenant,
            month_year='December 2026',
            rent_amount=Decimal('5500.00'),
            total_due=Decimal('5500.00'),
        )

    def tearDown(self):
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def _login_jwt(self, username, password):
        resp = self.client.post(reverse('api_login'), {
            'username': username,
            'password': password,
        }, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
        return resp.data

    def test_jwt_auth_and_me_roles(self):
        unauth = self.client.get(reverse('api_dashboard'))
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        owner_data = self._login_jwt('api_owner', 'OwnerPassword@2026')
        self.assertEqual(owner_data['user']['role'], 'owner')
        self.assertTrue(owner_data['user']['is_owner'])

        me_resp = self.client.get(reverse('api_me'))
        self.assertEqual(me_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(me_resp.data['role'], 'owner')

        refresh_resp = self.client.post(reverse('api_token_refresh'), {
            'refresh': owner_data['refresh'],
        }, format='json')
        self.assertEqual(refresh_resp.status_code, status.HTTP_200_OK)
        self.assertIn('access', refresh_resp.data)

    def test_owner_crud_billing_payments_expenses_and_lifecycle(self):
        self._login_jwt('api_owner', 'OwnerPassword@2026')

        # Dashboard
        dash = self.client.get(reverse('api_dashboard'))
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(dash.data['metrics']['total_tenants'], 2)
        self.assertEqual(Decimal(dash.data['metrics']['total_pending']), Decimal('11200.00'))

        # Create & update property
        prop_create = self.client.post(reverse('api_properties'), {
            'property_name': 'Room 202',
            'address': 'Third Floor',
            'monthly_rent': '6000.00',
        }, format='json')
        self.assertEqual(prop_create.status_code, status.HTTP_201_CREATED)
        prop2_id = prop_create.data['id']

        prop_patch = self.client.patch(reverse('api_property_detail', args=[prop2_id]), {
            'monthly_rent': '6200.00',
        }, format='json')
        self.assertEqual(prop_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(prop_patch.data['monthly_rent']), Decimal('6200.00'))

        # Create tenant
        t_create = self.client.post(reverse('api_tenants'), {
            'name': 'Kiran Devi',
            'phone': '9888888888',
            'property_assigned': prop2_id,
            'advance_security': '6000.00',
            'billing_day': 7,
        }, format='json')
        self.assertEqual(t_create.status_code, status.HTTP_201_CREATED)
        kiran_id = t_create.data['id']

        # Generate bill + duplicate rejection
        bill_resp = self.client.post(reverse('api_generate_bill', args=[kiran_id]), {
            'month_input': '2026-12',
            'rent_amount': '6200.00',
            'units': 10,
            'rate': '8',
        }, format='json')
        self.assertEqual(bill_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Decimal(bill_resp.data['total_due']), Decimal('6280.00'))

        dup_resp = self.client.post(reverse('api_generate_bill', args=[kiran_id]), {
            'month_input': '2026-12',
            'rent_amount': '6200.00',
        }, format='json')
        self.assertEqual(dup_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('already exists', dup_resp.data['detail'])

        # Bulk generate for 2027-01
        bulk_get = self.client.get(reverse('api_bulk_generate_bills'), {'month': '2027-01'})
        self.assertEqual(bulk_get.status_code, status.HTTP_200_OK)
        self.assertEqual(len(bulk_get.data['pending_tenants']), 3)

        bulk_post = self.client.post(reverse('api_bulk_generate_bills'), {
            'month_input': '2027-01',
            'bills': [
                {'tenant_id': kiran_id, 'rent_amount': '6200', 'units': 5, 'rate': '8'},
            ],
        }, format='json')
        self.assertEqual(bulk_post.status_code, status.HTTP_201_CREATED)
        self.assertEqual(bulk_post.data['created_count'], 1)

        # Partial payment, overpayment rejection, edit payment, delete payment
        pay_resp = self.client.post(reverse('api_record_payment', args=[self.bill.id]), {
            'amount': '2000.00',
            'payment_method': 'CASH',
            'payment_date': '2026-12-05',
            'note': 'First part',
        }, format='json')
        self.assertEqual(pay_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(pay_resp.data['record']['status'], 'PARTIAL')
        payment_id = pay_resp.data['payment']['id']

        over_resp = self.client.post(reverse('api_record_payment', args=[self.bill.id]), {
            'amount': '4000.00',
            'payment_method': 'DIGITAL',
            'payment_date': '2026-12-06',
        }, format='json')
        self.assertEqual(over_resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('cannot exceed', over_resp.data['detail'])

        edit_pay = self.client.patch(reverse('api_payment_detail', args=[payment_id]), {
            'amount': '5700.00',
            'payment_method': 'DIGITAL',
            'payment_date': '2026-12-07',
            'note': 'Settled',
        }, format='json')
        self.assertEqual(edit_pay.status_code, status.HTTP_200_OK)
        self.assertEqual(edit_pay.data['record']['status'], 'PAID')

        del_pay = self.client.delete(reverse('api_payment_detail', args=[payment_id]))
        self.assertEqual(del_pay.status_code, status.HTTP_200_OK)
        self.assertEqual(del_pay.data['record']['status'], 'PENDING')

        # UPI QR + WhatsApp + Receipt
        qr_resp = self.client.get(reverse('api_bill_upi_qr', args=[self.bill.id]))
        self.assertEqual(qr_resp.status_code, status.HTTP_200_OK)
        self.assertIn('upi://pay?', qr_resp.data['upi_link'])
        self.assertTrue(len(qr_resp.data['qr_code_base64']) > 20)

        wa_resp = self.client.get(reverse('api_bill_whatsapp', args=[self.bill.id]))
        self.assertEqual(wa_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(wa_resp.data['whatsapp_url'].startswith('https://wa.me/919876543210?text='))

        # Move out & Reactivate
        move_resp = self.client.post(reverse('api_tenant_move_out', args=[kiran_id]), {
            'move_out_date': '2026-12-20',
            'security_refunded': '5500.00',
            'move_out_note': 'Painting deduction 500',
        }, format='json')
        self.assertEqual(move_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(move_resp.data['is_active'])

        react_resp = self.client.post(reverse('api_tenant_reactivate', args=[kiran_id]), {}, format='json')
        self.assertEqual(react_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(react_resp.data['is_active'])

        # Tenant login management
        acct_resp = self.client.post(reverse('api_tenant_login', args=[kiran_id]), {
            'action': 'save',
            'username': 'kiran_u',
            'password': 'KiranLogin@2026',
        }, format='json')
        self.assertEqual(acct_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(acct_resp.data['has_login'])

        # Expenses CRUD + filter
        exp_create = self.client.post(reverse('api_expenses'), {
            'date': '2026-12-10',
            'amount': '750.00',
            'category': 'WATER',
            'property': self.prop.id,
            'description': 'Tanker',
            'payment_method': 'CASH',
        }, format='json')
        self.assertEqual(exp_create.status_code, status.HTTP_201_CREATED)
        exp_id = exp_create.data['id']

        exp_list = self.client.get(reverse('api_expenses'), {'month': '2026-12', 'category': 'WATER'})
        self.assertEqual(exp_list.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(exp_list.data['total_expense']), Decimal('750.00'))

        exp_del = self.client.delete(reverse('api_expense_detail', args=[exp_id]))
        self.assertEqual(exp_del.status_code, status.HTTP_204_NO_CONTENT)

    def test_documents_upload_download_delete(self):
        self._login_jwt('api_owner', 'OwnerPassword@2026')
        with override_settings(MEDIA_ROOT=self.temp_media):
            bad_file = SimpleUploadedFile('evil.html', b'<script>alert(1)</script>', content_type='text/html')
            bad_resp = self.client.post(
                reverse('api_tenant_documents', args=[self.tenant.id]),
                {'document_type': 'OTHER', 'title': 'Bad', 'file': bad_file},
                format='multipart',
            )
            self.assertEqual(bad_resp.status_code, status.HTTP_400_BAD_REQUEST)

            good_file = SimpleUploadedFile('id.pdf', b'%PDF-1.4 test', content_type='application/pdf')
            good_resp = self.client.post(
                reverse('api_tenant_documents', args=[self.tenant.id]),
                {'document_type': 'AADHAAR', 'title': 'Aadhaar', 'file': good_file},
                format='multipart',
            )
            self.assertEqual(good_resp.status_code, status.HTTP_201_CREATED)
            doc_id = good_resp.data['id']

            dl_resp = self.client.get(reverse('api_document_download', args=[doc_id]))
            self.assertEqual(dl_resp.status_code, status.HTTP_200_OK)
            dl_resp.close()

            del_resp = self.client.delete(reverse('api_document_delete', args=[doc_id]))
            self.assertEqual(del_resp.status_code, status.HTTP_204_NO_CONTENT)

    def test_view_only_role_can_read_and_is_blocked_from_mutations(self):
        login_data = self._login_jwt('api_viewer', 'ViewerPassword@2026')
        self.assertEqual(login_data['user']['role'], 'viewer')

        read_urls = [
            reverse('api_dashboard'),
            reverse('api_properties'),
            reverse('api_tenants'),
            reverse('api_tenant_bills', args=[self.tenant.id]),
            reverse('api_bill_receipt', args=[self.bill.id]),
            reverse('api_bill_upi_qr', args=[self.bill.id]),
            reverse('api_expenses'),
            reverse('api_tenant_documents', args=[self.tenant.id]),
        ]
        for url in read_urls:
            self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK, f'Expected 200 GET {url}')

        blocked_gets = [
            reverse('api_bulk_generate_bills'),
            reverse('api_bill_whatsapp', args=[self.bill.id]),
            reverse('api_tenant_login', args=[self.tenant.id]),
        ]
        for url in blocked_gets:
            self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        blocked_posts = [
            reverse('api_properties'),
            reverse('api_tenants'),
            reverse('api_generate_bill', args=[self.tenant.id]),
            reverse('api_record_payment', args=[self.bill.id]),
            reverse('api_tenant_move_out', args=[self.tenant.id]),
            reverse('api_tenant_reactivate', args=[self.tenant.id]),
            reverse('api_expenses'),
        ]
        for url in blocked_posts:
            self.assertEqual(self.client.post(url, {}, format='json').status_code, status.HTTP_403_FORBIDDEN)

    def test_tenant_portal_api_isolation(self):
        login_data = self._login_jwt('api_tenant', 'TenantPassword@2026')
        self.assertEqual(login_data['user']['role'], 'tenant')

        with override_settings(MEDIA_ROOT=self.temp_media):
            own_doc = TenantDocument.objects.create(
                tenant=self.tenant,
                document_type='AADHAAR',
                title='Mine',
                file=SimpleUploadedFile('mine.png', b'png', content_type='image/png'),
            )
            other_doc = TenantDocument.objects.create(
                tenant=self.other_tenant,
                document_type='AADHAAR',
                title='Other',
                file=SimpleUploadedFile('other.png', b'png', content_type='image/png'),
            )

            portal = self.client.get(reverse('api_tenant_portal'))
            self.assertEqual(portal.status_code, status.HTTP_200_OK)
            self.assertEqual(portal.data['tenant']['id'], self.tenant.id)
            self.assertEqual(len(portal.data['records']), 1)
            self.assertEqual(len(portal.data['documents']), 1)

            # Allowed on own resources
            self.assertEqual(self.client.get(reverse('api_bill_receipt', args=[self.bill.id])).status_code, 200)
            self.assertEqual(self.client.get(reverse('api_bill_upi_qr', args=[self.bill.id])).status_code, 200)
            own_dl = self.client.get(reverse('api_document_download', args=[own_doc.id]))
            self.assertEqual(own_dl.status_code, 200)
            own_dl.close()

            # Forbidden on other tenant's resources
            self.assertEqual(self.client.get(reverse('api_bill_receipt', args=[self.other_bill.id])).status_code, 403)
            self.assertEqual(self.client.get(reverse('api_bill_upi_qr', args=[self.other_bill.id])).status_code, 403)
            self.assertEqual(self.client.get(reverse('api_document_download', args=[other_doc.id])).status_code, 403)

            # Forbidden on management endpoints
            self.assertEqual(self.client.get(reverse('api_dashboard')).status_code, 403)
            self.assertEqual(self.client.get(reverse('api_tenants')).status_code, 403)
            self.assertEqual(self.client.get(reverse('api_expenses')).status_code, 403)
