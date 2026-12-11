from decimal import Decimal
import os

from django.conf import settings
from django.db import IntegrityError
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from rental.models import Expense, Payment, Property, RentRecord, Tenant, TenantDocument
from rental.services import (
    ALLOWED_DOCUMENT_EXTENSIONS,
    build_upi_payment_data,
    build_whatsapp_reminder_data,
    bulk_create_bills,
    can_access_tenant,
    create_bill,
    delete_bill_payment,
    edit_single_bill_payment,
    filter_expenses_queryset,
    get_dashboard_summary,
    get_tenant_profile,
    manage_tenant_account,
    move_out_tenant_record,
    parse_date,
    parse_decimal,
    parse_int,
    parse_month_year,
    reactivate_tenant_record,
    record_bill_payment,
    sort_records_newest_first,
)
from rental.sheets_helper import log_to_sheet

from .permissions import CanViewRentalRole, IsOwnerOrReadOnlyRental, IsOwnerRole, IsTenantUser
from .serializers import (
    CustomTokenObtainPairSerializer,
    ExpenseSerializer,
    PaymentSerializer,
    PropertySerializer,
    RentRecordSerializer,
    TenantDocumentSerializer,
    TenantSerializer,
    user_role_payload,
)


def _error_response(message, http_status=status.HTTP_400_BAD_REQUEST):
    return Response({'detail': str(message)}, status=http_status)


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


class MeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(user_role_payload(request.user))


class DashboardAPIView(APIView):
    permission_classes = [CanViewRentalRole]

    def get(self, request):
        summary = get_dashboard_summary(
            search_q=(request.GET.get('q') or '').strip(),
            status_filter=(request.GET.get('status') or '').strip(),
            property_filter=(request.GET.get('property') or '').strip(),
            due_only=request.GET.get('due_only') in ('1', 'true', 'True'),
        )

        tenants_payload = []
        for row in summary['tenant_rows']:
            tenant_data = TenantSerializer(row['tenant']).data
            tenant_data['is_bill_due'] = row['is_bill_due']
            tenants_payload.append(tenant_data)

        properties_qs = Property.objects.annotate(
            active_tenants_count=Count('tenant', filter=Q(tenant__is_active=True))
        ).order_by('property_name')

        return Response({
            'metrics': {
                'total_tenants': summary['total_tenants'],
                'total_collected': str(summary['total_collected']),
                'total_pending': str(summary['total_pending']),
                'total_expense': str(summary['total_expense']),
                'net_profit': str(summary['net_profit']),
                'month_collected': str(summary['month_collected']),
                'month_expense': str(summary['month_expense']),
                'month_net': str(summary['month_net']),
                'current_month_label': summary['current_month_label'],
                'due_count': summary['due_count'],
            },
            'filters': summary['filters'],
            'properties': PropertySerializer(properties_qs, many=True).data,
            'tenants': tenants_payload,
        })


class PropertyListCreateAPIView(APIView):
    permission_classes = [IsOwnerOrReadOnlyRental]

    def get(self, request):
        properties = Property.objects.annotate(
            active_tenants_count=Count('tenant', filter=Q(tenant__is_active=True))
        ).order_by('property_name')
        return Response(PropertySerializer(properties, many=True).data)

    def post(self, request):
        serializer = PropertySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        prop = serializer.save()
        return Response(PropertySerializer(prop).data, status=status.HTTP_201_CREATED)


class PropertyDetailAPIView(APIView):
    permission_classes = [IsOwnerOrReadOnlyRental]

    def get(self, request, property_id):
        prop = get_object_or_404(
            Property.objects.annotate(
                active_tenants_count=Count('tenant', filter=Q(tenant__is_active=True))
            ),
            id=property_id,
        )
        return Response(PropertySerializer(prop).data)

    def put(self, request, property_id):
        return self._update(request, property_id, partial=False)

    def patch(self, request, property_id):
        return self._update(request, property_id, partial=True)

    def _update(self, request, property_id, *, partial):
        prop = get_object_or_404(Property, id=property_id)
        serializer = PropertySerializer(prop, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class TenantListCreateAPIView(APIView):
    permission_classes = [IsOwnerOrReadOnlyRental]

    def get(self, request):
        is_active_param = (request.GET.get('is_active') or 'true').strip().lower()
        is_active = is_active_param not in ('0', 'false', 'no')
        qs = (
            Tenant.objects.filter(is_active=is_active)
            .select_related('property_assigned', 'user')
            .prefetch_related('rentrecord_set')
        )
        if not is_active:
            qs = qs.order_by('-move_out_date', 'name')
        else:
            qs = qs.order_by('name')
        return Response(TenantSerializer(qs, many=True).data)

    def post(self, request):
        serializer = TenantSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tenant = serializer.save(is_active=True, move_in_date=timezone.now().date())
        log_to_sheet(
            action='New Tenant Added',
            tenant_name=tenant.name,
            room=tenant.property_assigned.property_name,
            bill_month='',
            amount=tenant.advance_security,
            payment_method='',
            note=f'Phone: {tenant.phone} | Billing Day: {tenant.billing_day}',
            status='Success',
        )
        return Response(TenantSerializer(tenant).data, status=status.HTTP_201_CREATED)


class TenantDetailAPIView(APIView):
    permission_classes = [IsOwnerOrReadOnlyRental]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(
            Tenant.objects.select_related('property_assigned', 'user').prefetch_related('rentrecord_set'),
            id=tenant_id,
        )
        return Response(TenantSerializer(tenant).data)

    def put(self, request, tenant_id):
        return self._update(request, tenant_id, partial=False)

    def patch(self, request, tenant_id):
        return self._update(request, tenant_id, partial=True)

    def _update(self, request, tenant_id, *, partial):
        tenant = get_object_or_404(Tenant, id=tenant_id)
        serializer = TenantSerializer(tenant, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class TenantMoveOutAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def post(self, request, tenant_id):
        tenant = get_object_or_404(Tenant.objects.select_related('property_assigned'), id=tenant_id)
        try:
            move_out_date = parse_date(
                request.data.get('move_out_date'),
                default=timezone.now().date(),
                field_name='Move out date',
            )
            security_refunded = parse_decimal(
                request.data.get('security_refunded'),
                default='0',
                min_val=Decimal('0.00'),
                field_name='Security refunded',
            )
            move_out_note = (request.data.get('move_out_note') or '').strip()
            move_out_tenant_record(
                tenant,
                move_out_date=move_out_date,
                security_refunded=security_refunded,
                move_out_note=move_out_note,
            )
            return Response(TenantSerializer(tenant).data)
        except ValueError as exc:
            return _error_response(exc)


class TenantReactivateAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def post(self, request, tenant_id):
        tenant = get_object_or_404(Tenant.objects.select_related('property_assigned'), id=tenant_id)
        reactivate_tenant_record(tenant)
        return Response(TenantSerializer(tenant).data)


class TenantAccountAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant.objects.select_related('user'), id=tenant_id)
        suggested_username = ''.join(ch for ch in tenant.phone if ch.isdigit()) or f'tenant{tenant.id}'
        return Response({
            'tenant_id': tenant.id,
            'tenant_name': tenant.name,
            'has_login': tenant.user_id is not None,
            'username': tenant.user.username if tenant.user_id else None,
            'is_active': bool(tenant.user.is_active) if tenant.user_id else False,
            'suggested_username': suggested_username,
        })

    def post(self, request, tenant_id):
        tenant = get_object_or_404(Tenant.objects.select_related('user'), id=tenant_id)
        action = (request.data.get('action') or 'save').strip()
        try:
            message = manage_tenant_account(
                tenant,
                action=action,
                username=request.data.get('username') or '',
                password=request.data.get('password') or '',
            )
            tenant.refresh_from_db()
            return Response({
                'detail': message,
                'has_login': tenant.user_id is not None,
                'username': tenant.user.username if tenant.user_id else None,
                'is_active': bool(tenant.user.is_active) if tenant.user_id else False,
            })
        except ValueError as exc:
            return _error_response(exc)


class TenantBillsAPIView(APIView):
    permission_classes = [CanViewRentalRole]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant.objects.select_related('property_assigned', 'user'), id=tenant_id)
        records = sort_records_newest_first(
            list(RentRecord.objects.filter(tenant=tenant).prefetch_related('payments'))
        )
        total_paid = sum((r.amount_paid for r in records), Decimal('0.00'))
        total_pending = sum((r.remaining for r in records), Decimal('0.00'))
        return Response({
            'tenant': TenantSerializer(tenant).data,
            'summary': {
                'total_paid': str(total_paid),
                'total_pending': str(total_pending),
                'total_bills': len(records),
            },
            'records': RentRecordSerializer(records, many=True).data,
        })


class GenerateBillAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def post(self, request, tenant_id):
        tenant = get_object_or_404(Tenant.objects.select_related('property_assigned'), id=tenant_id)
        try:
            month_year = parse_month_year(
                request.data.get('month_input'),
                request.data.get('month_year'),
            )
            rent_amount = parse_decimal(
                request.data.get('rent_amount'),
                default=tenant.property_assigned.monthly_rent,
                min_val=Decimal('0'),
                field_name='Rent amount',
            )
            units = parse_int(
                request.data.get('units'),
                default=0,
                min_val=0,
                field_name='Electricity units',
            )
            rate_per_unit = parse_decimal(
                request.data.get('rate'),
                default='8',
                min_val=Decimal('0'),
                field_name='Rate per unit',
            )
            record = create_bill(
                tenant,
                month_year=month_year,
                rent_amount=rent_amount,
                units=units,
                rate_per_unit=rate_per_unit,
            )
            return Response(RentRecordSerializer(record).data, status=status.HTTP_201_CREATED)
        except IntegrityError:
            return _error_response(f'A bill for "{month_year}" already exists for this tenant.')
        except ValueError as exc:
            return _error_response(exc)


class BulkGenerateBillsAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def get(self, request):
        raw_month = (request.GET.get('month') or '').strip() or timezone.localdate().strftime('%Y-%m')
        try:
            month_year = parse_month_year(raw_month, None)
        except ValueError:
            raw_month = timezone.localdate().strftime('%Y-%m')
            month_year = timezone.localdate().strftime('%B %Y')

        existing_ids = set(
            RentRecord.objects.filter(month_year=month_year).values_list('tenant_id', flat=True)
        )
        pending_tenants = (
            Tenant.objects.filter(is_active=True)
            .exclude(id__in=existing_ids)
            .select_related('property_assigned')
            .order_by('billing_day', 'name')
        )
        return Response({
            'month_input': raw_month,
            'month_year': month_year,
            'pending_tenants': TenantSerializer(pending_tenants, many=True).data,
        })

    def post(self, request):
        raw_month = (request.data.get('month_input') or '').strip() or timezone.localdate().strftime('%Y-%m')
        try:
            month_year = parse_month_year(raw_month, None)
            items = request.data.get('bills') or []
            if not isinstance(items, list) or not items:
                raise ValueError('Please select at least one tenant to generate bills.')

            bill_items = []
            for entry in items:
                if not isinstance(entry, dict):
                    raise ValueError('Invalid bill item format.')
                tid = parse_int(entry.get('tenant_id'), min_val=1, field_name='Tenant ID')
                tenant = get_object_or_404(Tenant.objects.select_related('property_assigned'), id=tid, is_active=True)
                bill_items.append({
                    'tenant': tenant,
                    'rent_amount': parse_decimal(
                        entry.get('rent_amount'),
                        default=tenant.property_assigned.monthly_rent,
                        min_val=Decimal('0'),
                        field_name=f'Rent for {tenant.name}',
                    ),
                    'units': parse_int(
                        entry.get('units'),
                        default=0,
                        min_val=0,
                        field_name=f'Units for {tenant.name}',
                    ),
                    'rate_per_unit': parse_decimal(
                        entry.get('rate'),
                        default='8',
                        min_val=Decimal('0'),
                        field_name=f'Rate for {tenant.name}',
                    ),
                })

            created = bulk_create_bills(bill_items, month_year=month_year)
            return Response({
                'month_year': month_year,
                'created_count': len(created),
                'records': RentRecordSerializer(created, many=True).data,
            }, status=status.HTTP_201_CREATED)
        except ValueError as exc:
            return _error_response(exc)


class BillReceiptAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, record_id):
        record = get_object_or_404(
            RentRecord.objects.select_related('tenant__property_assigned').prefetch_related('payments'),
            id=record_id,
        )
        if not can_access_tenant(request.user, record.tenant):
            raise PermissionDenied('Access denied.')
        return Response({
            'record': RentRecordSerializer(record).data,
            'owner_name': settings.UPI_NAME or 'Property Owner',
            'generated_on': timezone.localdate().isoformat(),
        })


class BillUpiQrAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, record_id):
        record = get_object_or_404(RentRecord.objects.select_related('tenant'), id=record_id)
        if not can_access_tenant(request.user, record.tenant):
            raise PermissionDenied('Access denied.')
        try:
            upi_data = build_upi_payment_data(record)
        except ValueError as exc:
            return _error_response(exc)
        return Response({
            'record_id': record.id,
            'tenant_name': record.tenant.name,
            'month_year': record.month_year,
            'amount': str(upi_data['amount']),
            'note': upi_data['note'],
            'upi_link': upi_data['upi_link'],
            'qr_code_base64': upi_data['qr_code'],
        })


class BillWhatsAppAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def get(self, request, record_id):
        record = get_object_or_404(RentRecord.objects.select_related('tenant'), id=record_id)
        return Response(build_whatsapp_reminder_data(record))


class RecordPaymentAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def post(self, request, record_id):
        try:
            payment_date = parse_date(
                request.data.get('payment_date'),
                default=timezone.now().date(),
                field_name='Payment date',
            )
            note = (request.data.get('note') or '').strip()
            payment, record = record_bill_payment(
                record_id,
                amount_raw=request.data.get('amount'),
                payment_method=request.data.get('payment_method'),
                payment_date=payment_date,
                note=note,
            )
            return Response({
                'payment': PaymentSerializer(payment).data,
                'record': RentRecordSerializer(record).data,
            }, status=status.HTTP_201_CREATED)
        except ValueError as exc:
            return _error_response(exc)


class PaymentDetailAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def patch(self, request, payment_id):
        return self._edit(request, payment_id)

    def put(self, request, payment_id):
        return self._edit(request, payment_id)

    def _edit(self, request, payment_id):
        payment = get_object_or_404(Payment, id=payment_id)
        try:
            payment_date = parse_date(
                request.data.get('payment_date'),
                default=payment.payment_date,
                field_name='Payment date',
            )
            note = (request.data.get('note', payment.note) or '').strip()
            updated_payment, record = edit_single_bill_payment(
                payment_id,
                amount_raw=request.data.get('amount', payment.amount),
                payment_method=request.data.get('payment_method', payment.payment_method),
                payment_date=payment_date,
                note=note,
            )
            return Response({
                'payment': PaymentSerializer(updated_payment).data,
                'record': RentRecordSerializer(record).data,
            })
        except ValueError as exc:
            return _error_response(exc)

    def delete(self, request, payment_id):
        _, record = delete_bill_payment(payment_id)
        return Response({
            'detail': 'Payment deleted.',
            'record': RentRecordSerializer(record).data,
        })


class ExpenseListCreateAPIView(APIView):
    permission_classes = [IsOwnerOrReadOnlyRental]

    def get(self, request):
        expenses, filters = filter_expenses_queryset(
            month_raw=request.GET.get('month'),
            category_raw=request.GET.get('category'),
            property_raw=request.GET.get('property'),
        )
        total_expense = expenses.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        return Response({
            'total_expense': str(total_expense),
            'filters': filters,
            'categories': [{'key': k, 'label': v} for k, v in Expense.CATEGORY_CHOICES],
            'payment_methods': [{'key': k, 'label': v} for k, v in Expense.PAYMENT_METHOD_CHOICES],
            'expenses': ExpenseSerializer(expenses, many=True).data,
        })

    def post(self, request):
        serializer = ExpenseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expense = serializer.save()
        log_to_sheet(
            action='Expense Added',
            tenant_name='',
            room=expense.property.property_name if expense.property else 'Common',
            bill_month='',
            amount=expense.amount,
            payment_method=expense.payment_method,
            note=f'{expense.category} - {expense.description}',
            status='Success',
        )
        return Response(ExpenseSerializer(expense).data, status=status.HTTP_201_CREATED)


class ExpenseDetailAPIView(APIView):
    permission_classes = [IsOwnerOrReadOnlyRental]

    def get(self, request, expense_id):
        expense = get_object_or_404(Expense.objects.select_related('property'), id=expense_id)
        return Response(ExpenseSerializer(expense).data)

    def put(self, request, expense_id):
        return self._update(request, expense_id, partial=False)

    def patch(self, request, expense_id):
        return self._update(request, expense_id, partial=True)

    def _update(self, request, expense_id, *, partial):
        expense = get_object_or_404(Expense, id=expense_id)
        serializer = ExpenseSerializer(expense, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, expense_id):
        expense = get_object_or_404(Expense.objects.select_related('property'), id=expense_id)
        room = expense.property.property_name if expense.property else 'Common'
        amount = expense.amount
        method = expense.payment_method
        category = expense.category
        expense.delete()

        log_to_sheet(
            action='Expense Deleted',
            tenant_name='',
            room=room,
            bill_month='',
            amount=amount,
            payment_method=method,
            note=f'Deleted expense ({category})',
            status='Deleted',
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class TenantDocumentsAPIView(APIView):
    permission_classes = [IsOwnerOrReadOnlyRental]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, id=tenant_id)
        documents = tenant.documents.all().order_by('-uploaded_at')
        return Response({
            'tenant': TenantSerializer(tenant).data,
            'document_types': [{'key': k, 'label': v} for k, v in TenantDocument.DOCUMENT_TYPES],
            'documents': TenantDocumentSerializer(documents, many=True, context={'request': request}).data,
        })

    def post(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, id=tenant_id)
        serializer = TenantDocumentSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        doc = serializer.save(tenant=tenant)
        return Response(
            TenantDocumentSerializer(doc, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class DocumentDownloadAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, document_id):
        document = get_object_or_404(TenantDocument.objects.select_related('tenant'), id=document_id)
        if not can_access_tenant(request.user, document.tenant):
            raise PermissionDenied('Access denied.')
        if not document.file or not document.file.storage.exists(document.file.name):
            raise Http404('Document file not found.')
        ext = os.path.splitext(document.file.name)[1].lower()
        inline_safe = ext in ALLOWED_DOCUMENT_EXTENSIONS
        return FileResponse(document.file.open('rb'), as_attachment=not inline_safe)


class DocumentDeleteAPIView(APIView):
    permission_classes = [IsOwnerRole]

    def delete(self, request, document_id):
        document = get_object_or_404(TenantDocument, id=document_id)
        if document.file:
            document.file.delete(save=False)
        document.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TenantPortalAPIView(APIView):
    permission_classes = [IsTenantUser]

    def get(self, request):
        tenant = get_tenant_profile(request.user)
        records = sort_records_newest_first(
            list(RentRecord.objects.filter(tenant=tenant).prefetch_related('payments'))
        )
        documents = tenant.documents.all().order_by('-uploaded_at')

        total_paid = sum((r.amount_paid for r in records), Decimal('0.00'))
        total_pending = sum((r.remaining for r in records), Decimal('0.00'))

        return Response({
            'tenant': TenantSerializer(tenant).data,
            'summary': {
                'total_paid': str(total_paid),
                'total_pending': str(total_pending),
                'total_bills': len(records),
            },
            'records': RentRecordSerializer(records, many=True).data,
            'documents': TenantDocumentSerializer(documents, many=True, context={'request': request}).data,
        })
