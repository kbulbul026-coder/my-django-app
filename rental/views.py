import csv
from decimal import Decimal
from functools import wraps
import os

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Expense, Payment, Property, RentRecord, Tenant, TenantDocument
from .roles import can_view_rental, is_owner
from .services import (
    ALLOWED_DOCUMENT_EXTENSIONS,
    build_upi_payment_data,
    build_whatsapp_reminder_data,
    bulk_create_bills,
    can_access_tenant,
    create_bill,
    delete_bill_payment,
    edit_bill_total_payment,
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
    validate_choice,
    validate_document_upload,
)
from .sheets_helper import log_to_sheet


def owner_required(view_func):
    """Restrict view to full owner/admin users; return 403 to tenants and View Only users."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not is_owner(request.user):
            return HttpResponseForbidden('Owner access required.')
        return view_func(request, *args, **kwargs)
    return _wrapped


def rental_viewer_required(view_func):
    """Restrict view to owner/admin or View Only users; return 403 otherwise."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not can_view_rental(request.user):
            return HttpResponseForbidden('Access denied.')
        return view_func(request, *args, **kwargs)
    return _wrapped


def _filtered_expenses(request):
    return filter_expenses_queryset(
        month_raw=request.GET.get('month'),
        category_raw=request.GET.get('category'),
        property_raw=request.GET.get('property'),
    )


def _save_property_from_post(request, prop=None):
    property_name = (request.POST.get('property_name') or '').strip()
    address = (request.POST.get('address') or '').strip()
    if not property_name:
        raise ValueError('Property name is required.')
    if not address:
        raise ValueError('Address is required.')
    monthly_rent = parse_decimal(
        request.POST.get('monthly_rent'),
        min_val=Decimal('0.00'),
        field_name='Monthly rent',
    )

    if prop is None:
        return Property.objects.create(
            property_name=property_name,
            address=address,
            monthly_rent=monthly_rent,
        )
    prop.property_name = property_name
    prop.address = address
    prop.monthly_rent = monthly_rent
    prop.save()
    return prop


def _save_tenant_from_post(request, tenant=None):
    name = (request.POST.get('name') or '').strip()
    phone = (request.POST.get('phone') or '').strip()
    property_id = parse_int(request.POST.get('property'), min_val=1, field_name='Property')
    if not name:
        raise ValueError('Tenant name is required.')
    if not phone:
        raise ValueError('Phone number is required.')

    advance_security = parse_decimal(
        request.POST.get('advance_security'),
        default='0',
        min_val=Decimal('0'),
        field_name='Advance security',
    )
    billing_day = parse_int(
        request.POST.get('billing_day'),
        default=1,
        min_val=1,
        max_val=28,
        field_name='Billing day',
    )
    selected_property = get_object_or_404(Property, id=property_id)

    if tenant is None:
        return Tenant.objects.create(
            name=name,
            phone=phone,
            property_assigned=selected_property,
            advance_security=advance_security,
            move_in_date=timezone.now().date(),
            is_active=True,
            billing_day=billing_day,
        )
    tenant.name = name
    tenant.phone = phone
    tenant.property_assigned = selected_property
    tenant.advance_security = advance_security
    tenant.billing_day = billing_day
    tenant.save()
    return tenant


def _save_expense_from_post(request, expense=None):
    date = parse_date(request.POST.get('date'), field_name='Expense date')
    amount = parse_decimal(
        request.POST.get('amount'),
        min_val=Decimal('0.01'),
        field_name='Expense amount',
    )
    category = validate_choice(
        request.POST.get('category'),
        Expense.CATEGORY_CHOICES,
        field_name='category',
    )
    payment_method = validate_choice(
        request.POST.get('payment_method'),
        Expense.PAYMENT_METHOD_CHOICES,
        field_name='payment method',
    )
    description = (request.POST.get('description') or '').strip()

    property_raw = (request.POST.get('property') or '').strip()
    property_obj = None
    if property_raw:
        property_id = parse_int(property_raw, min_val=1, field_name='Property')
        property_obj = get_object_or_404(Property, id=property_id)

    if expense is None:
        return Expense.objects.create(
            date=date,
            amount=amount,
            category=category,
            property=property_obj,
            description=description,
            payment_method=payment_method,
        )
    expense.date = date
    expense.amount = amount
    expense.category = category
    expense.property = property_obj
    expense.description = description
    expense.payment_method = payment_method
    expense.save()
    return expense


@login_required
def dashboard(request):
    if not can_view_rental(request.user):
        if get_tenant_profile(request.user):
            return redirect('tenant_portal')
        return HttpResponseForbidden('Owner access required.')

    context = get_dashboard_summary(
        search_q=(request.GET.get('q') or '').strip(),
        status_filter=(request.GET.get('status') or '').strip(),
        property_filter=(request.GET.get('property') or '').strip(),
        due_only=request.GET.get('due_only') == '1',
    )
    context['properties'] = Property.objects.all()
    return render(request, 'dashboard.html', context)


@login_required
def tenant_portal(request):
    tenant = get_tenant_profile(request.user)
    if tenant is None:
        if can_view_rental(request.user):
            return redirect('dashboard')
        return HttpResponseForbidden('No tenant profile linked to this account.')

    records = sort_records_newest_first(
        list(RentRecord.objects.filter(tenant=tenant).prefetch_related('payments'))
    )
    documents = tenant.documents.all().order_by('-uploaded_at')

    total_paid = sum((r.amount_paid for r in records), Decimal('0.00'))
    total_pending = sum((r.remaining for r in records), Decimal('0.00'))

    return render(request, 'tenant_portal.html', {
        'tenant': tenant,
        'records': records,
        'documents': documents,
        'total_paid': total_paid,
        'total_pending': total_pending,
        'total_bills': len(records),
    })


@owner_required
def manage_tenant_login(request, tenant_id):
    tenant = get_object_or_404(Tenant, id=tenant_id)
    suggested_username = ''.join(ch for ch in tenant.phone if ch.isdigit()) or f'tenant{tenant.id}'
    ctx = {
        'tenant': tenant,
        'suggested_username': suggested_username,
    }

    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        try:
            message = manage_tenant_account(
                tenant,
                action=action,
                username=request.POST.get('username') or '',
                password=request.POST.get('password') or '',
            )
            if action in ('toggle_active', 'unlink'):
                return redirect('manage_tenant_login', tenant_id=tenant.id)
            ctx['success'] = message
        except ValueError as exc:
            ctx['error'] = str(exc)

    return render(request, 'tenant_login.html', ctx)


@rental_viewer_required
def property_list(request):
    properties = Property.objects.annotate(
        active_tenants_count=Count('tenant', filter=Q(tenant__is_active=True))
    ).order_by('property_name')
    return render(request, 'property_list.html', {'properties': properties})


@owner_required
def add_property(request):
    if request.method == 'POST':
        try:
            _save_property_from_post(request)
            return redirect('property_list')
        except ValueError as exc:
            return render(request, 'property_form.html', {'error': str(exc), 'is_edit': False})
    return render(request, 'property_form.html', {'is_edit': False})


@owner_required
def edit_property(request, property_id):
    prop = get_object_or_404(Property, id=property_id)
    if request.method == 'POST':
        try:
            _save_property_from_post(request, prop=prop)
            return redirect('property_list')
        except ValueError as exc:
            return render(request, 'property_form.html', {
                'property': prop,
                'error': str(exc),
                'is_edit': True,
            })
    return render(request, 'property_form.html', {'property': prop, 'is_edit': True})


@owner_required
def add_tenant(request):
    properties = Property.objects.all()

    if request.method == 'POST':
        try:
            tenant = _save_tenant_from_post(request)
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
            return redirect('dashboard')
        except ValueError as exc:
            return render(request, 'add_tenant.html', {'properties': properties, 'error': str(exc)})

    return render(request, 'add_tenant.html', {'properties': properties})


@owner_required
def edit_tenant(request, tenant_id):
    tenant = get_object_or_404(Tenant, id=tenant_id)
    properties = Property.objects.all()

    if request.method == 'POST':
        try:
            _save_tenant_from_post(request, tenant=tenant)
            return redirect('dashboard' if tenant.is_active else 'inactive_tenants')
        except ValueError as exc:
            return render(request, 'edit_tenant.html', {
                'tenant': tenant,
                'properties': properties,
                'error': str(exc),
            })

    return render(request, 'edit_tenant.html', {'tenant': tenant, 'properties': properties})


@owner_required
def generate_bill(request, tenant_id):
    tenant = get_object_or_404(Tenant, id=tenant_id)
    default_month = timezone.localdate().strftime('%Y-%m')
    month_year = ''

    if request.method == 'POST':
        try:
            month_year = parse_month_year(
                request.POST.get('month_input'),
                request.POST.get('month_year'),
            )
            rent_amount = parse_decimal(
                request.POST.get('rent_amount'),
                default=tenant.property_assigned.monthly_rent,
                min_val=Decimal('0'),
                field_name='Rent amount',
            )
            units = parse_int(
                request.POST.get('units'),
                default=0,
                min_val=0,
                field_name='Electricity units',
            )
            rate_per_unit = parse_decimal(
                request.POST.get('rate'),
                default='8',
                min_val=Decimal('0'),
                field_name='Rate per unit',
            )

            create_bill(
                tenant,
                month_year=month_year,
                rent_amount=rent_amount,
                units=units,
                rate_per_unit=rate_per_unit,
            )
            return redirect('tenant_bills', tenant_id=tenant.id)
        except IntegrityError:
            return render(request, 'generate_bill.html', {
                'tenant': tenant,
                'default_rent': tenant.property_assigned.monthly_rent,
                'default_month': default_month,
                'error': f'A bill for "{month_year}" already exists for this tenant.',
            })
        except ValueError as exc:
            return render(request, 'generate_bill.html', {
                'tenant': tenant,
                'default_rent': tenant.property_assigned.monthly_rent,
                'default_month': default_month,
                'error': str(exc),
            })

    return render(request, 'generate_bill.html', {
        'tenant': tenant,
        'default_rent': tenant.property_assigned.monthly_rent,
        'default_month': default_month,
    })


@owner_required
def bulk_generate_bills(request):
    raw_month = (request.POST.get('month_input') or request.GET.get('month') or '').strip()
    if not raw_month:
        raw_month = timezone.localdate().strftime('%Y-%m')

    try:
        month_year = parse_month_year(raw_month, None)
    except ValueError:
        raw_month = timezone.localdate().strftime('%Y-%m')
        month_year = timezone.localdate().strftime('%B %Y')

    existing_tenant_ids = set(
        RentRecord.objects.filter(month_year=month_year).values_list('tenant_id', flat=True)
    )
    pending_tenants = list(
        Tenant.objects.filter(is_active=True)
        .exclude(id__in=existing_tenant_ids)
        .select_related('property_assigned')
        .order_by('billing_day', 'name')
    )

    if request.method == 'POST':
        selected_ids = request.POST.getlist('tenant_ids')
        try:
            if not selected_ids:
                raise ValueError('Please select at least one tenant to generate bills.')

            bill_items = []
            for tid_str in selected_ids:
                tid = parse_int(tid_str, min_val=1, field_name='Tenant ID')
                tenant = get_object_or_404(Tenant, id=tid, is_active=True)
                bill_items.append({
                    'tenant': tenant,
                    'rent_amount': parse_decimal(
                        request.POST.get(f'rent_{tid}'),
                        default=tenant.property_assigned.monthly_rent,
                        min_val=Decimal('0'),
                        field_name=f'Rent for {tenant.name}',
                    ),
                    'units': parse_int(
                        request.POST.get(f'units_{tid}'),
                        default=0,
                        min_val=0,
                        field_name=f'Units for {tenant.name}',
                    ),
                    'rate_per_unit': parse_decimal(
                        request.POST.get(f'rate_{tid}'),
                        default='8',
                        min_val=Decimal('0'),
                        field_name=f'Rate for {tenant.name}',
                    ),
                })

            bulk_create_bills(bill_items, month_year=month_year)
            return redirect('dashboard')
        except ValueError as exc:
            return render(request, 'bulk_bills.html', {
                'pending_tenants': pending_tenants,
                'month_input': raw_month,
                'month_year': month_year,
                'error': str(exc),
            })

    return render(request, 'bulk_bills.html', {
        'pending_tenants': pending_tenants,
        'month_input': raw_month,
        'month_year': month_year,
    })


@rental_viewer_required
def tenant_bills(request, tenant_id):
    tenant = get_object_or_404(Tenant, id=tenant_id)
    records = sort_records_newest_first(
        list(RentRecord.objects.filter(tenant=tenant).prefetch_related('payments'))
    )

    total_paid = sum((r.amount_paid for r in records), Decimal('0.00'))
    total_pending = sum((r.remaining for r in records), Decimal('0.00'))
    total_bills = len(records)

    context = {
        'tenant': tenant,
        'records': records,
        'total_paid': total_paid,
        'total_pending': total_pending,
        'total_bills': total_bills,
    }
    return render(request, 'tenant_bills.html', context)


@login_required
def bill_receipt(request, record_id):
    record = get_object_or_404(
        RentRecord.objects.select_related('tenant__property_assigned').prefetch_related('payments'),
        id=record_id,
    )
    if not can_access_tenant(request.user, record.tenant):
        return HttpResponseForbidden('Access denied.')
    return render(request, 'receipt.html', {
        'record': record,
        'payments': record.payments.all(),
        'owner_name': settings.UPI_NAME or 'Property Owner',
        'generated_on': timezone.localdate(),
    })


@owner_required
def record_payment(request, record_id):
    record = get_object_or_404(RentRecord, id=record_id)

    if request.method == 'POST':
        try:
            payment_date = parse_date(
                request.POST.get('payment_date'),
                default=timezone.now().date(),
                field_name='Payment date',
            )
            note = (request.POST.get('note') or '').strip()
            record_bill_payment(
                record_id,
                amount_raw=request.POST.get('amount'),
                payment_method=request.POST.get('payment_method'),
                payment_date=payment_date,
                note=note,
            )
            return redirect('tenant_bills', tenant_id=record.tenant.id)
        except ValueError as exc:
            record.refresh_from_db()
            return render(request, 'record_payment.html', {
                'record': record,
                'today': timezone.now().date().isoformat(),
                'remaining': record.remaining,
                'error': str(exc),
            })

    return render(request, 'record_payment.html', {
        'record': record,
        'today': timezone.now().date().isoformat(),
        'remaining': record.remaining,
    })


@owner_required
def edit_payment(request, record_id):
    record = get_object_or_404(RentRecord, id=record_id)

    if request.method == 'POST':
        try:
            payment_date = parse_date(
                request.POST.get('payment_date'),
                default=record.payment_date or timezone.now().date(),
                field_name='Payment date',
            )
            edit_bill_total_payment(
                record_id,
                target_paid_raw=request.POST.get('amount_paid'),
                payment_method=request.POST.get('payment_method'),
                payment_date=payment_date,
            )
            return redirect('tenant_bills', tenant_id=record.tenant.id)
        except ValueError as exc:
            record.refresh_from_db()
            return render(request, 'edit_payment.html', {
                'record': record,
                'today': timezone.now().date().isoformat(),
                'error': str(exc),
            })

    return render(request, 'edit_payment.html', {
        'record': record,
        'today': timezone.now().date().isoformat(),
    })


@owner_required
def edit_single_payment(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id)
    record = payment.rent_record

    if request.method == 'POST':
        try:
            payment_date = parse_date(
                request.POST.get('payment_date'),
                default=payment.payment_date,
                field_name='Payment date',
            )
            note = (request.POST.get('note') or '').strip()
            edit_single_bill_payment(
                payment_id,
                amount_raw=request.POST.get('amount'),
                payment_method=request.POST.get('payment_method'),
                payment_date=payment_date,
                note=note,
            )
            return redirect('tenant_bills', tenant_id=record.tenant.id)
        except ValueError as exc:
            return render(request, 'edit_single_payment.html', {
                'payment': payment,
                'record': record,
                'today': timezone.now().date().isoformat(),
                'error': str(exc),
            })

    return render(request, 'edit_single_payment.html', {
        'payment': payment,
        'record': record,
        'today': timezone.now().date().isoformat(),
    })


@owner_required
@require_POST
def delete_payment(request, payment_id):
    tenant_id, _ = delete_bill_payment(payment_id)
    return redirect('tenant_bills', tenant_id=tenant_id)


@owner_required
def move_out_tenant(request, tenant_id):
    tenant = get_object_or_404(Tenant, id=tenant_id)

    if request.method == 'POST':
        try:
            move_out_date = parse_date(
                request.POST.get('move_out_date'),
                default=timezone.now().date(),
                field_name='Move out date',
            )
            security_refunded = parse_decimal(
                request.POST.get('security_refunded'),
                default='0',
                min_val=Decimal('0.00'),
                field_name='Security refunded',
            )
            move_out_note = (request.POST.get('move_out_note') or '').strip()
            move_out_tenant_record(
                tenant,
                move_out_date=move_out_date,
                security_refunded=security_refunded,
                move_out_note=move_out_note,
            )
            return redirect('dashboard')
        except ValueError as exc:
            return render(request, 'move_out.html', {
                'tenant': tenant,
                'today': timezone.now().date().isoformat(),
                'error': str(exc),
            })

    return render(request, 'move_out.html', {
        'tenant': tenant,
        'today': timezone.now().date().isoformat(),
    })


@owner_required
@require_POST
def reactivate_tenant(request, tenant_id):
    tenant = get_object_or_404(Tenant, id=tenant_id)
    reactivate_tenant_record(tenant)
    return redirect('dashboard')


@rental_viewer_required
def inactive_tenants(request):
    tenants = Tenant.objects.filter(is_active=False).select_related('property_assigned').order_by('-move_out_date')
    return render(request, 'inactive_tenants.html', {'tenants': tenants})


@owner_required
def send_whatsapp_bill(request, record_id):
    record = get_object_or_404(RentRecord, id=record_id)
    wa_data = build_whatsapp_reminder_data(record)
    return redirect(wa_data['whatsapp_url'])


@login_required
def generate_upi_qr(request, record_id):
    record = get_object_or_404(RentRecord, id=record_id)
    if not can_access_tenant(request.user, record.tenant):
        return HttpResponseForbidden('Access denied.')

    try:
        upi_data = build_upi_payment_data(record)
    except ValueError as exc:
        return render(request, 'upi_qr.html', {
            'record': record,
            'amount': record.remaining,
            'note': f'{record.tenant.name} - {record.month_year}',
            'error': str(exc),
        })

    return render(request, 'upi_qr.html', {
        'record': record,
        'amount': upi_data['amount'],
        'qr_code': upi_data['qr_code'],
        'upi_link': upi_data['upi_link'],
        'note': upi_data['note'],
    })


@rental_viewer_required
def expense_list(request):
    expenses, filters = _filtered_expenses(request)
    total_expense = expenses.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    return render(request, 'expense_list.html', {
        'expenses': expenses,
        'total_expense': total_expense,
        'properties': Property.objects.all(),
        'categories': Expense.CATEGORY_CHOICES,
        'filters': filters,
    })


@owner_required
def add_expense(request):
    properties = Property.objects.all()
    ctx = {
        'properties': properties,
        'categories': Expense.CATEGORY_CHOICES,
        'payment_methods': Expense.PAYMENT_METHOD_CHOICES,
        'today': timezone.now().date().isoformat(),
    }

    if request.method == 'POST':
        try:
            expense = _save_expense_from_post(request)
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
            return redirect('expense_list')
        except ValueError as exc:
            ctx['error'] = str(exc)
            return render(request, 'add_expense.html', ctx)

    return render(request, 'add_expense.html', ctx)


@owner_required
def edit_expense(request, expense_id):
    expense = get_object_or_404(Expense, id=expense_id)
    ctx = {
        'expense': expense,
        'properties': Property.objects.all(),
        'categories': Expense.CATEGORY_CHOICES,
        'payment_methods': Expense.PAYMENT_METHOD_CHOICES,
    }

    if request.method == 'POST':
        try:
            _save_expense_from_post(request, expense=expense)
            return redirect('expense_list')
        except ValueError as exc:
            ctx['error'] = str(exc)
            return render(request, 'edit_expense.html', ctx)

    return render(request, 'edit_expense.html', ctx)


@owner_required
@require_POST
def delete_expense(request, expense_id):
    expense = get_object_or_404(Expense, id=expense_id)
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
    return redirect('expense_list')


@rental_viewer_required
def export_bills_csv(request):
    records = RentRecord.objects.select_related('tenant__property_assigned').order_by('-id')
    tenant_id = (request.GET.get('tenant_id') or '').strip()
    if tenant_id.isdigit():
        records = records.filter(tenant_id=int(tenant_id))

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="bills_export.csv"'
    response.write('\ufeff')  # UTF-8 BOM for Excel compatibility

    writer = csv.writer(response)
    writer.writerow([
        'Tenant', 'Phone', 'Property', 'Month/Year', 'Rent',
        'Electricity Units', 'Electricity Charge', 'Total Due',
        'Amount Paid', 'Remaining', 'Status', 'Last Payment Method', 'Last Payment Date',
    ])
    for r in records:
        writer.writerow([
            r.tenant.name,
            r.tenant.phone,
            r.tenant.property_assigned.property_name,
            r.month_year,
            r.rent_amount,
            r.electricity_units,
            r.electricity_charge,
            r.total_due,
            r.amount_paid,
            r.remaining,
            r.status,
            r.payment_method or '',
            r.payment_date.isoformat() if r.payment_date else '',
        ])
    return response


@rental_viewer_required
def export_expenses_csv(request):
    expenses, _ = _filtered_expenses(request)

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="expenses_export.csv"'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(['Date', 'Category', 'Property', 'Amount', 'Payment Method', 'Description'])
    for exp in expenses:
        writer.writerow([
            exp.date.isoformat(),
            exp.get_category_display(),
            exp.property.property_name if exp.property else 'Common',
            exp.amount,
            exp.payment_method,
            exp.description,
        ])
    return response


@rental_viewer_required
def tenant_documents(request, tenant_id):
    tenant = get_object_or_404(Tenant, id=tenant_id)
    documents = tenant.documents.all().order_by('-uploaded_at')

    if request.method == 'POST':
        if not is_owner(request.user):
            return HttpResponseForbidden('Owner access required.')
        try:
            document_type = validate_choice(
                request.POST.get('document_type'),
                TenantDocument.DOCUMENT_TYPES,
                field_name='document type',
            )
            title = (request.POST.get('title') or '').strip()
            uploaded_file = request.FILES.get('file')
            validate_document_upload(uploaded_file)

            TenantDocument.objects.create(
                tenant=tenant,
                document_type=document_type,
                title=title,
                file=uploaded_file,
            )
            return redirect('tenant_documents', tenant_id=tenant.id)
        except ValueError as exc:
            return render(request, 'tenant_documents.html', {
                'tenant': tenant,
                'documents': documents,
                'error': str(exc),
            })

    return render(request, 'tenant_documents.html', {
        'tenant': tenant,
        'documents': documents,
    })


@login_required
def view_document(request, document_id):
    document = get_object_or_404(TenantDocument.objects.select_related('tenant'), id=document_id)
    if not can_access_tenant(request.user, document.tenant):
        return HttpResponseForbidden('Access denied.')
    if not document.file or not document.file.storage.exists(document.file.name):
        raise Http404('Document file not found.')
    ext = os.path.splitext(document.file.name)[1].lower()
    inline_safe = ext in ALLOWED_DOCUMENT_EXTENSIONS
    return FileResponse(document.file.open('rb'), as_attachment=not inline_safe)


@owner_required
@require_POST
def delete_document(request, document_id):
    document = get_object_or_404(TenantDocument, id=document_id)
    tenant_id = document.tenant.id
    if document.file:
        document.file.delete(save=False)
    document.delete()
    return redirect('tenant_documents', tenant_id=tenant_id)


def pwa_manifest(request):
    icon_192 = static('rental/icons/icon-192.png')
    icon_512 = static('rental/icons/icon-512.png')
    manifest = {
        'id': '/',
        'name': 'किराया प्रबंधन - Tenant & Rent Manager',
        'short_name': 'किराया ऐप',
        'description': 'Manage properties, rent bills, payments, expenses, and tenant rent portal.',
        'lang': 'hi',
        'dir': 'ltr',
        'start_url': '/',
        'scope': '/',
        'display': 'standalone',
        'orientation': 'portrait',
        'background_color': '#f8f9fa',
        'theme_color': '#212529',
        'categories': ['business', 'finance', 'productivity'],
        'icons': [
            {
                'src': icon_192,
                'sizes': '192x192',
                'type': 'image/png',
                'purpose': 'any',
            },
            {
                'src': icon_192,
                'sizes': '192x192',
                'type': 'image/png',
                'purpose': 'maskable',
            },
            {
                'src': icon_512,
                'sizes': '512x512',
                'type': 'image/png',
                'purpose': 'any',
            },
            {
                'src': icon_512,
                'sizes': '512x512',
                'type': 'image/png',
                'purpose': 'maskable',
            },
        ],
    }
    response = JsonResponse(manifest, content_type='application/manifest+json')
    response['Cache-Control'] = 'no-cache'
    return response


def pwa_service_worker(request):
    response = render(request, 'pwa/sw.js', {
        'offline_url': reverse('pwa_offline'),
        'manifest_url': reverse('pwa_manifest'),
        'icon_192_url': static('rental/icons/icon-192.png'),
        'icon_512_url': static('rental/icons/icon-512.png'),
    }, content_type='application/javascript')
    response['Cache-Control'] = 'no-cache'
    response['Service-Worker-Allowed'] = '/'
    return response


def pwa_offline(request):
    return render(request, 'pwa/offline.html')


def assetlinks_json(request):
    """Serve Digital Asset Links JSON for Android Trusted Web Activity (Play Store)."""
    fingerprints = getattr(settings, 'ANDROID_ASSETLINKS_SHA256', [])
    package_name = getattr(settings, 'ANDROID_PACKAGE_NAME', 'com.kbulbul.kirayaapp')
    payload = []
    if fingerprints and package_name:
        payload.append({
            'relation': ['delegate_permission/common.handle_all_urls'],
            'target': {
                'namespace': 'android_app',
                'package_name': package_name,
                'sha256_cert_fingerprints': fingerprints,
            },
        })
    response = JsonResponse(payload, safe=False, content_type='application/json')
    response['Cache-Control'] = 'no-cache'
    return response


def privacy_policy(request):
    """Public privacy policy page required for Google Play Store listings."""
    return render(request, 'privacy_policy.html')
