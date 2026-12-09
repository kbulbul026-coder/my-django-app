import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
import base64
import io
import os
import urllib.parse

import qrcode
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.http import FileResponse, Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .ai_helpers import generate_smart_whatsapp_message
from .models import Expense, Payment, Property, RentRecord, Tenant, TenantDocument
from .roles import can_view_rental, is_owner, is_viewer
from .sheets_helper import log_to_sheet

ALLOWED_DOCUMENT_EXTENSIONS = {'.pdf', '.jpg', '.jpeg', '.png', '.webp'}
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024  # 5 MB
User = get_user_model()


def _is_owner(user):
    return is_owner(user)


def _get_tenant_profile(user):
    if not user or not user.is_authenticated:
        return None
    try:
        return user.tenant_profile
    except ObjectDoesNotExist:
        return None


def _can_access_tenant(user, tenant):
    return can_view_rental(user) or (tenant.user_id is not None and tenant.user_id == user.id)


def owner_required(view_func):
    """Restrict view to full owner/admin users; return 403 to tenants and View Only users."""
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if not _is_owner(request.user):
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


def _sort_records_newest_first(records):
    def parse_month_year(record):
        try:
            return datetime.strptime(record.month_year, "%B %Y")
        except ValueError:
            return datetime.min
    return sorted(records, key=parse_month_year, reverse=True)


def _parse_decimal(raw, *, default=None, min_val=None, max_val=None, field_name='Amount'):
    text = '' if raw is None else str(raw).strip()
    if not text:
        if default is not None:
            value = Decimal(default)
        else:
            raise ValueError(f'{field_name} is required.')
    else:
        try:
            value = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f'{field_name} must be a valid number.') from exc
    if not value.is_finite():
        raise ValueError(f'{field_name} must be a finite number.')
    if min_val is not None and value < min_val:
        raise ValueError(f'{field_name} must be at least {min_val}.')
    if max_val is not None and value > max_val:
        raise ValueError(f'{field_name} cannot exceed {max_val}.')
    return value


def _parse_int(raw, *, default=None, min_val=None, max_val=None, field_name='Value'):
    text = '' if raw is None else str(raw).strip()
    if not text:
        if default is not None:
            value = int(default)
        else:
            raise ValueError(f'{field_name} is required.')
    else:
        try:
            value = int(text)
        except ValueError as exc:
            raise ValueError(f'{field_name} must be a whole number.') from exc
    if min_val is not None and value < min_val:
        raise ValueError(f'{field_name} must be at least {min_val}.')
    if max_val is not None and value > max_val:
        raise ValueError(f'{field_name} cannot exceed {max_val}.')
    return value


def _parse_date(raw, *, default=None, field_name='Date'):
    text = '' if raw is None else str(raw).strip()
    if not text:
        if default is not None:
            return default
        raise ValueError(f'{field_name} is required.')
    try:
        return datetime.strptime(text, '%Y-%m-%d').date()
    except ValueError as exc:
        raise ValueError(f'{field_name} must be in YYYY-MM-DD format.') from exc


def _parse_month_year(month_input, month_year_text):
    raw_input = (month_input or '').strip()
    if raw_input:
        try:
            return datetime.strptime(raw_input, '%Y-%m').strftime('%B %Y')
        except ValueError as exc:
            raise ValueError('Month must be a valid YYYY-MM value.') from exc
    raw_text = (month_year_text or '').strip()
    if not raw_text:
        raise ValueError('Month / Year is required.')
    return raw_text


def _parse_month_filter(raw_month):
    text = (raw_month or '').strip()
    if not text:
        return None, None, ''
    try:
        parsed = datetime.strptime(text, '%Y-%m')
        return parsed.year, parsed.month, text
    except ValueError:
        return None, None, ''


def _validate_choice(value, choices, *, field_name='Selection'):
    valid_keys = {key for key, _ in choices}
    if value not in valid_keys:
        raise ValueError(f'Invalid {field_name}.')
    return value


def _validate_document_upload(uploaded_file):
    if not uploaded_file:
        raise ValueError('Please select a file to upload.')
    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        allowed = ', '.join(sorted(ALLOWED_DOCUMENT_EXTENSIONS))
        raise ValueError(f'Unsupported file type "{ext or "none"}". Allowed types: {allowed}.')
    if uploaded_file.size > MAX_DOCUMENT_BYTES:
        raise ValueError('File size must be 5 MB or less.')


def _normalize_whatsapp_phone(raw_phone):
    digits = ''.join(ch for ch in (raw_phone or '') if ch.isdigit())
    if len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if len(digits) == 10:
        return '91' + digits
    return digits


def _filtered_expenses(request):
    expenses = Expense.objects.select_related('property').order_by('-date', '-id')
    year, month, month_str = _parse_month_filter(request.GET.get('month'))
    category = (request.GET.get('category') or '').strip()
    property_id = (request.GET.get('property') or '').strip()

    if year and month:
        expenses = expenses.filter(date__year=year, date__month=month)
    if category and category in {key for key, _ in Expense.CATEGORY_CHOICES}:
        expenses = expenses.filter(category=category)
    else:
        category = ''
    if property_id == 'common':
        expenses = expenses.filter(property__isnull=True)
    elif property_id.isdigit():
        expenses = expenses.filter(property_id=int(property_id))
    else:
        property_id = ''

    return expenses, {
        'month': month_str,
        'category': category,
        'property': property_id,
    }


def _save_property_from_post(request, prop=None):
    property_name = (request.POST.get('property_name') or '').strip()
    address = (request.POST.get('address') or '').strip()
    if not property_name:
        raise ValueError('Property name is required.')
    if not address:
        raise ValueError('Address is required.')
    monthly_rent = _parse_decimal(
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
    property_id = _parse_int(request.POST.get('property'), min_val=1, field_name='Property')
    if not name:
        raise ValueError('Tenant name is required.')
    if not phone:
        raise ValueError('Phone number is required.')

    advance_security = _parse_decimal(
        request.POST.get('advance_security'),
        default='0',
        min_val=Decimal('0'),
        field_name='Advance security',
    )
    billing_day = _parse_int(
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
    date = _parse_date(request.POST.get('date'), field_name='Expense date')
    amount = _parse_decimal(
        request.POST.get('amount'),
        min_val=Decimal('0.01'),
        field_name='Expense amount',
    )
    category = _validate_choice(
        request.POST.get('category'),
        Expense.CATEGORY_CHOICES,
        field_name='category',
    )
    payment_method = _validate_choice(
        request.POST.get('payment_method'),
        Expense.PAYMENT_METHOD_CHOICES,
        field_name='payment method',
    )
    description = (request.POST.get('description') or '').strip()

    property_raw = (request.POST.get('property') or '').strip()
    property_obj = None
    if property_raw:
        property_id = _parse_int(property_raw, min_val=1, field_name='Property')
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
        if _get_tenant_profile(request.user):
            return redirect('tenant_portal')
        return HttpResponseForbidden('Owner access required.')

    today = timezone.localdate()
    current_month_label = today.strftime('%B %Y')

    all_active = (
        Tenant.objects.filter(is_active=True)
        .select_related('property_assigned')
        .prefetch_related('rentrecord_set')
    )
    total_tenants = all_active.count()

    search_q = (request.GET.get('q') or '').strip()
    status_filter = (request.GET.get('status') or '').strip()
    property_filter = (request.GET.get('property') or '').strip()
    due_only = request.GET.get('due_only') == '1'

    tenants_qs = all_active
    if search_q:
        tenants_qs = tenants_qs.filter(Q(name__icontains=search_q) | Q(phone__icontains=search_q))
    if property_filter.isdigit():
        tenants_qs = tenants_qs.filter(property_assigned_id=int(property_filter))
    else:
        property_filter = ''

    tenant_rows = []
    due_count = 0
    for tenant in tenants_qs:
        records = list(tenant.rentrecord_set.all())
        has_current_bill = any(r.month_year == current_month_label for r in records)
        is_bill_due = (not has_current_bill) and (tenant.billing_day <= today.day)
        if is_bill_due:
            due_count += 1

        status_val = tenant.latest_status
        if status_filter == 'NO_BILL' and status_val != 'No Bill':
            continue
        if status_filter in ('PAID', 'PARTIAL', 'PENDING') and status_val != status_filter:
            continue
        if due_only and not is_bill_due:
            continue

        tenant_rows.append({
            'tenant': tenant,
            'is_bill_due': is_bill_due,
        })

    totals = RentRecord.objects.aggregate(
        total_collected=Sum('amount_paid'),
        total_pending=Sum(F('total_due') - F('amount_paid')),
    )
    total_collected = totals['total_collected'] or Decimal('0.00')
    total_pending = totals['total_pending'] or Decimal('0.00')
    total_expense = Expense.objects.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    net_profit = total_collected - total_expense

    month_collected = (
        Payment.objects.filter(payment_date__year=today.year, payment_date__month=today.month)
        .aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )
    month_expense = (
        Expense.objects.filter(date__year=today.year, date__month=today.month)
        .aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )

    context = {
        'tenant_rows': tenant_rows,
        'properties': Property.objects.all(),
        'total_tenants': total_tenants,
        'total_collected': total_collected,
        'total_pending': total_pending,
        'total_expense': total_expense,
        'net_profit': net_profit,
        'month_collected': month_collected,
        'month_expense': month_expense,
        'month_net': month_collected - month_expense,
        'current_month_label': current_month_label,
        'due_count': due_count,
        'filters': {
            'q': search_q,
            'status': status_filter,
            'property': property_filter,
            'due_only': due_only,
        },
    }
    return render(request, 'dashboard.html', context)


@login_required
def tenant_portal(request):
    tenant = _get_tenant_profile(request.user)
    if tenant is None:
        if can_view_rental(request.user):
            return redirect('dashboard')
        return HttpResponseForbidden('No tenant profile linked to this account.')

    records = _sort_records_newest_first(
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
            if action == 'toggle_active' and tenant.user:
                tenant.user.is_active = not tenant.user.is_active
                tenant.user.save(update_fields=['is_active'])
                return redirect('manage_tenant_login', tenant_id=tenant.id)

            if action == 'unlink' and tenant.user:
                linked_user = tenant.user
                tenant.user = None
                tenant.save(update_fields=['user'])
                if not linked_user.is_staff and not linked_user.is_superuser and not is_viewer(linked_user):
                    linked_user.is_active = False
                    linked_user.save(update_fields=['is_active'])
                return redirect('manage_tenant_login', tenant_id=tenant.id)

            password = request.POST.get('password') or ''
            if tenant.user is None:
                username = (request.POST.get('username') or '').strip()
                if not username:
                    raise ValueError('Username is required.')
                if User.objects.filter(username=username).exists():
                    raise ValueError(f'Username "{username}" is already taken.')
                if not password:
                    raise ValueError('Password is required.')
                temp_user = User(username=username)
                try:
                    validate_password(password, user=temp_user)
                except ValidationError as exc:
                    raise ValueError(' '.join(exc.messages)) from exc

                user = User.objects.create_user(
                    username=username,
                    password=password,
                    first_name=tenant.name[:150],
                )
                tenant.user = user
                tenant.save(update_fields=['user'])
                ctx['success'] = f'Login created for username "{username}".'
            else:
                if not password:
                    raise ValueError('Enter a new password to reset.')
                try:
                    validate_password(password, user=tenant.user)
                except ValidationError as exc:
                    raise ValueError(' '.join(exc.messages)) from exc
                tenant.user.set_password(password)
                tenant.user.is_active = True
                tenant.user.save()
                ctx['success'] = f'Password updated for "{tenant.user.username}".'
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
                action="New Tenant Added",
                tenant_name=tenant.name,
                room=tenant.property_assigned.property_name,
                bill_month="",
                amount=tenant.advance_security,
                payment_method="",
                note=f"Phone: {tenant.phone} | Billing Day: {tenant.billing_day}",
                status="Success",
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

    if request.method == 'POST':
        try:
            month_year = _parse_month_year(
                request.POST.get('month_input'),
                request.POST.get('month_year'),
            )
            rent_amount = _parse_decimal(
                request.POST.get('rent_amount'),
                default=tenant.property_assigned.monthly_rent,
                min_val=Decimal('0'),
                field_name='Rent amount',
            )
            units = _parse_int(
                request.POST.get('units'),
                default=0,
                min_val=0,
                field_name='Electricity units',
            )
            rate_per_unit = _parse_decimal(
                request.POST.get('rate'),
                default='8',
                min_val=Decimal('0'),
                field_name='Rate per unit',
            )

            if RentRecord.objects.filter(tenant=tenant, month_year=month_year).exists():
                raise ValueError(f'A bill for "{month_year}" already exists for this tenant.')

            elec_charge = Decimal(units) * rate_per_unit
            total_due = rent_amount + elec_charge

            with transaction.atomic():
                RentRecord.objects.create(
                    tenant=tenant,
                    month_year=month_year,
                    rent_amount=rent_amount,
                    electricity_units=units,
                    electricity_charge=elec_charge,
                    total_due=total_due,
                    amount_paid=Decimal('0.00'),
                    status='PENDING',
                )

            log_to_sheet(
                action="Bill Generated",
                tenant_name=tenant.name,
                room=tenant.property_assigned.property_name,
                bill_month=month_year,
                amount=total_due,
                payment_method="",
                note=f"Rent: ₹{rent_amount} | Electricity: ₹{elec_charge}",
                status="Pending",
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
        month_year = _parse_month_year(raw_month, None)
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
        created_records = []
        try:
            if not selected_ids:
                raise ValueError('Please select at least one tenant to generate bills.')

            with transaction.atomic():
                for tid_str in selected_ids:
                    tid = _parse_int(tid_str, min_val=1, field_name='Tenant ID')
                    tenant = get_object_or_404(Tenant, id=tid, is_active=True)

                    if RentRecord.objects.filter(tenant=tenant, month_year=month_year).exists():
                        continue

                    rent_amount = _parse_decimal(
                        request.POST.get(f'rent_{tid}'),
                        default=tenant.property_assigned.monthly_rent,
                        min_val=Decimal('0'),
                        field_name=f'Rent for {tenant.name}',
                    )
                    units = _parse_int(
                        request.POST.get(f'units_{tid}'),
                        default=0,
                        min_val=0,
                        field_name=f'Units for {tenant.name}',
                    )
                    rate_per_unit = _parse_decimal(
                        request.POST.get(f'rate_{tid}'),
                        default='8',
                        min_val=Decimal('0'),
                        field_name=f'Rate for {tenant.name}',
                    )

                    elec_charge = Decimal(units) * rate_per_unit
                    total_due = rent_amount + elec_charge

                    rec = RentRecord.objects.create(
                        tenant=tenant,
                        month_year=month_year,
                        rent_amount=rent_amount,
                        electricity_units=units,
                        electricity_charge=elec_charge,
                        total_due=total_due,
                        amount_paid=Decimal('0.00'),
                        status='PENDING',
                    )
                    created_records.append(rec)

            for rec in created_records:
                log_to_sheet(
                    action="Bill Generated",
                    tenant_name=rec.tenant.name,
                    room=rec.tenant.property_assigned.property_name,
                    bill_month=rec.month_year,
                    amount=rec.total_due,
                    payment_method="",
                    note=f"Bulk | Rent: ₹{rec.rent_amount} | Electricity: ₹{rec.electricity_charge}",
                    status="Pending",
                )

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
    records = _sort_records_newest_first(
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
    if not _can_access_tenant(request.user, record.tenant):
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
            method = _validate_choice(
                request.POST.get('payment_method'),
                Payment.PAYMENT_METHOD_CHOICES,
                field_name='payment method',
            )
            payment_date = _parse_date(
                request.POST.get('payment_date'),
                default=timezone.now().date(),
                field_name='Payment date',
            )
            note = (request.POST.get('note') or '').strip()

            with transaction.atomic():
                locked_record = get_object_or_404(RentRecord.objects.select_for_update(), id=record_id)
                locked_record.sync_from_payments()

                if locked_record.remaining <= 0:
                    raise ValueError('This bill is already fully paid.')

                amount = _parse_decimal(
                    request.POST.get('amount'),
                    min_val=Decimal('0.01'),
                    max_val=locked_record.remaining,
                    field_name='Payment amount',
                )

                Payment.objects.create(
                    rent_record=locked_record,
                    amount=amount,
                    payment_method=method,
                    payment_date=payment_date,
                    note=note,
                )
                locked_record.sync_from_payments()

                transaction.on_commit(lambda: log_to_sheet(
                    action="Payment Received",
                    tenant_name=locked_record.tenant.name,
                    room=locked_record.tenant.property_assigned.property_name,
                    bill_month=locked_record.month_year,
                    amount=amount,
                    payment_method=method,
                    note=note,
                    status="Success",
                ))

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
            method = _validate_choice(
                request.POST.get('payment_method'),
                Payment.PAYMENT_METHOD_CHOICES,
                field_name='payment method',
            )
            payment_date = _parse_date(
                request.POST.get('payment_date'),
                default=record.payment_date or timezone.now().date(),
                field_name='Payment date',
            )

            with transaction.atomic():
                locked_record = get_object_or_404(RentRecord.objects.select_for_update(), id=record_id)
                target_paid = _parse_decimal(
                    request.POST.get('amount_paid'),
                    min_val=Decimal('0.00'),
                    max_val=locked_record.total_due,
                    field_name='Amount paid',
                )

                payments = list(locked_record.payments.order_by('id'))
                current_paid = sum((p.amount for p in payments), Decimal('0.00'))

                if target_paid == 0:
                    locked_record.payments.all().delete()
                elif len(payments) == 0:
                    Payment.objects.create(
                        rent_record=locked_record,
                        amount=target_paid,
                        payment_method=method,
                        payment_date=payment_date,
                        note='Recorded via Edit Payment',
                    )
                elif len(payments) == 1:
                    only_payment = payments[0]
                    only_payment.amount = target_paid
                    only_payment.payment_method = method
                    only_payment.payment_date = payment_date
                    only_payment.save()
                elif target_paid > current_paid:
                    Payment.objects.create(
                        rent_record=locked_record,
                        amount=target_paid - current_paid,
                        payment_method=method,
                        payment_date=payment_date,
                        note='Adjustment via Edit Payment',
                    )
                elif target_paid < current_paid:
                    raise ValueError(
                        'Multiple payment entries exist for this bill. '
                        'Please edit or delete individual payments to reduce the total paid.'
                    )

                locked_record.sync_from_payments()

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
            method = _validate_choice(
                request.POST.get('payment_method'),
                Payment.PAYMENT_METHOD_CHOICES,
                field_name='payment method',
            )
            payment_date = _parse_date(
                request.POST.get('payment_date'),
                default=payment.payment_date,
                field_name='Payment date',
            )
            note = (request.POST.get('note') or '').strip()

            with transaction.atomic():
                locked_record = get_object_or_404(RentRecord.objects.select_for_update(), id=record.id)
                locked_payment = get_object_or_404(Payment, id=payment_id, rent_record=locked_record)
                old_amount = locked_payment.amount

                other_paid = (
                    locked_record.payments.exclude(id=locked_payment.id).aggregate(total=Sum('amount'))['total']
                    or Decimal('0.00')
                )
                max_allowed = max(Decimal('0.00'), locked_record.total_due - other_paid)

                new_amount = _parse_decimal(
                    request.POST.get('amount'),
                    min_val=Decimal('0.01'),
                    max_val=max_allowed,
                    field_name='Payment amount',
                )

                locked_payment.amount = new_amount
                locked_payment.payment_method = method
                locked_payment.payment_date = payment_date
                locked_payment.note = note
                locked_payment.save()

                locked_record.sync_from_payments()

                transaction.on_commit(lambda: log_to_sheet(
                    action="Payment Edited",
                    tenant_name=locked_record.tenant.name,
                    room=locked_record.tenant.property_assigned.property_name,
                    bill_month=locked_record.month_year,
                    amount=new_amount,
                    payment_method=method,
                    note=f"Changed from ₹{old_amount} to ₹{new_amount}. {note}",
                    status="Updated",
                ))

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
    with transaction.atomic():
        payment = get_object_or_404(Payment, id=payment_id)
        locked_record = get_object_or_404(RentRecord.objects.select_for_update(), id=payment.rent_record_id)
        amount = payment.amount
        method = payment.payment_method
        tenant_id = locked_record.tenant_id

        payment.delete()
        locked_record.sync_from_payments()

        transaction.on_commit(lambda: log_to_sheet(
            action="Payment Deleted",
            tenant_name=locked_record.tenant.name,
            room=locked_record.tenant.property_assigned.property_name,
            bill_month=locked_record.month_year,
            amount=amount,
            payment_method=method,
            note=f"Deleted payment of ₹{amount}",
            status="Deleted",
        ))

    return redirect('tenant_bills', tenant_id=tenant_id)


@owner_required
def move_out_tenant(request, tenant_id):
    tenant = get_object_or_404(Tenant, id=tenant_id)

    if request.method == 'POST':
        try:
            move_out_date = _parse_date(
                request.POST.get('move_out_date'),
                default=timezone.now().date(),
                field_name='Move out date',
            )
            security_refunded = _parse_decimal(
                request.POST.get('security_refunded'),
                default='0',
                min_val=Decimal('0.00'),
                field_name='Security refunded',
            )
            move_out_note = (request.POST.get('move_out_note') or '').strip()

            tenant.is_active = False
            tenant.move_out_date = move_out_date
            tenant.security_refunded = security_refunded
            tenant.move_out_note = move_out_note
            tenant.save()

            log_to_sheet(
                action="Tenant Moved Out",
                tenant_name=tenant.name,
                room=tenant.property_assigned.property_name,
                bill_month="",
                amount=security_refunded,
                payment_method="",
                note=f"Move out: {tenant.move_out_date} | Refunded: ₹{security_refunded} | {move_out_note}",
                status="Completed",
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
    tenant.is_active = True
    tenant.move_out_date = None
    tenant.save(update_fields=['is_active', 'move_out_date'])

    log_to_sheet(
        action="Tenant Reactivated",
        tenant_name=tenant.name,
        room=tenant.property_assigned.property_name,
        bill_month="",
        amount="",
        payment_method="",
        note="Reactivated from Previous Tenants",
        status="Success",
    )
    return redirect('dashboard')


@rental_viewer_required
def inactive_tenants(request):
    tenants = Tenant.objects.filter(is_active=False).select_related('property_assigned').order_by('-move_out_date')
    return render(request, 'inactive_tenants.html', {'tenants': tenants})


@owner_required
def send_whatsapp_bill(request, record_id):
    record = get_object_or_404(RentRecord, id=record_id)
    message = generate_smart_whatsapp_message(record)

    encoded_message = urllib.parse.quote(message)
    phone = _normalize_whatsapp_phone(record.tenant.phone)

    whatsapp_url = f"https://wa.me/{phone}?text={encoded_message}"
    return redirect(whatsapp_url)


@login_required
def generate_upi_qr(request, record_id):
    record = get_object_or_404(RentRecord, id=record_id)
    if not _can_access_tenant(request.user, record.tenant):
        return HttpResponseForbidden('Access denied.')
    amount = record.remaining
    note = f"{record.tenant.name} - {record.month_year}"

    if not settings.UPI_ID:
        return render(request, 'upi_qr.html', {
            'record': record,
            'amount': amount,
            'note': note,
            'error': 'UPI_ID is not configured in environment settings.',
        })

    if amount <= 0:
        return render(request, 'upi_qr.html', {
            'record': record,
            'amount': amount,
            'note': note,
            'error': 'No remaining balance is due on this bill.',
        })

    params = urllib.parse.urlencode({
        'pa': settings.UPI_ID,
        'pn': settings.UPI_NAME,
        'am': f'{amount:.2f}',
        'cu': 'INR',
        'tn': note,
    })
    upi_link = f"upi://pay?{params}"

    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(upi_link)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    qr_base64 = base64.b64encode(buffer.getvalue()).decode()

    context = {
        'record': record,
        'amount': amount,
        'qr_code': qr_base64,
        'upi_link': upi_link,
        'note': note,
    }
    return render(request, 'upi_qr.html', context)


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
                action="Expense Added",
                tenant_name="",
                room=expense.property.property_name if expense.property else "Common",
                bill_month="",
                amount=expense.amount,
                payment_method=expense.payment_method,
                note=f"{expense.category} - {expense.description}",
                status="Success",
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
    room = expense.property.property_name if expense.property else "Common"
    amount = expense.amount
    method = expense.payment_method
    category = expense.category
    expense.delete()

    log_to_sheet(
        action="Expense Deleted",
        tenant_name="",
        room=room,
        bill_month="",
        amount=amount,
        payment_method=method,
        note=f"Deleted expense ({category})",
        status="Deleted",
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
        if not _is_owner(request.user):
            return HttpResponseForbidden('Owner access required.')
        try:
            document_type = _validate_choice(
                request.POST.get('document_type'),
                TenantDocument.DOCUMENT_TYPES,
                field_name='document type',
            )
            title = (request.POST.get('title') or '').strip()
            uploaded_file = request.FILES.get('file')
            _validate_document_upload(uploaded_file)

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
    if not _can_access_tenant(request.user, document.tenant):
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
