import base64
from datetime import datetime
from decimal import Decimal, InvalidOperation
import io
import os
import urllib.parse

import qrcode
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction
from django.db.models import F, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .ai_helpers import generate_smart_whatsapp_message
from .models import Expense, Payment, Property, RentRecord, Tenant
from .roles import can_view_rental, is_viewer
from .sheets_helper import log_to_sheet

ALLOWED_DOCUMENT_EXTENSIONS = {'.pdf', '.jpg', '.jpeg', '.png', '.webp'}
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024  # 5 MB
User = get_user_model()


def get_tenant_profile(user):
    """Return the linked Tenant profile for a user, or None."""
    if not user or not user.is_authenticated:
        return None
    try:
        return user.tenant_profile
    except ObjectDoesNotExist:
        return None


def can_access_tenant(user, tenant):
    """Return True if user is management/viewer or the tenant themselves."""
    return can_view_rental(user) or (tenant.user_id is not None and tenant.user_id == user.id)


def sort_records_newest_first(records):
    """Sort RentRecord items by parsed Month Year descending."""
    def parse_month_year_key(record):
        try:
            return datetime.strptime(record.month_year, '%B %Y')
        except ValueError:
            return datetime.min
    return sorted(records, key=parse_month_year_key, reverse=True)


def parse_decimal(raw, *, default=None, min_val=None, max_val=None, field_name='Amount'):
    """Parse and validate a finite Decimal within optional bounds."""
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


def parse_int(raw, *, default=None, min_val=None, max_val=None, field_name='Value'):
    """Parse and validate an integer within optional bounds."""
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


def parse_date(raw, *, default=None, field_name='Date'):
    """Parse a YYYY-MM-DD date string or return default."""
    text = '' if raw is None else str(raw).strip()
    if not text:
        if default is not None:
            return default
        raise ValueError(f'{field_name} is required.')
    try:
        return datetime.strptime(text, '%Y-%m-%d').date()
    except ValueError as exc:
        raise ValueError(f'{field_name} must be in YYYY-MM-DD format.') from exc


def parse_month_year(month_input, month_year_text=None):
    """Normalize YYYY-MM month input or freeform Month Year label."""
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


def parse_month_filter(raw_month):
    """Parse YYYY-MM filter string into (year, month, normalized_str)."""
    text = (raw_month or '').strip()
    if not text:
        return None, None, ''
    try:
        parsed = datetime.strptime(text, '%Y-%m')
        return parsed.year, parsed.month, text
    except ValueError:
        return None, None, ''


def validate_choice(value, choices, *, field_name='Selection'):
    """Ensure value matches one of the choice keys."""
    valid_keys = {key for key, _ in choices}
    if value not in valid_keys:
        raise ValueError(f'Invalid {field_name}.')
    return value


def validate_document_upload(uploaded_file):
    """Validate uploaded document presence, allowed extension, and size."""
    if not uploaded_file:
        raise ValueError('Please select a file to upload.')
    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        allowed = ', '.join(sorted(ALLOWED_DOCUMENT_EXTENSIONS))
        raise ValueError(f'Unsupported file type "{ext or "none"}". Allowed types: {allowed}.')
    if uploaded_file.size > MAX_DOCUMENT_BYTES:
        raise ValueError('File size must be 5 MB or less.')


def normalize_whatsapp_phone(raw_phone):
    """Normalize an Indian mobile number to 91XXXXXXXXXX for wa.me links."""
    digits = ''.join(ch for ch in (raw_phone or '') if ch.isdigit())
    if len(digits) == 11 and digits.startswith('0'):
        digits = digits[1:]
    if len(digits) == 10:
        return '91' + digits
    return digits


def filter_expenses_queryset(month_raw='', category_raw='', property_raw=''):
    """Return filtered Expense queryset and normalized filter dictionary."""
    expenses = Expense.objects.select_related('property').order_by('-date', '-id')
    year, month, month_str = parse_month_filter(month_raw)
    category = (category_raw or '').strip()
    property_id = (property_raw or '').strip()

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


def get_dashboard_summary(search_q='', status_filter='', property_filter='', due_only=False):
    """Compute dashboard tenant rows, due counts, and financial metrics."""
    today = timezone.localdate()
    current_month_label = today.strftime('%B %Y')

    all_active = (
        Tenant.objects.filter(is_active=True)
        .select_related('property_assigned')
        .prefetch_related('rentrecord_set')
    )
    total_tenants = all_active.count()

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

    return {
        'tenant_rows': tenant_rows,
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


def create_bill(tenant, *, month_year, rent_amount, units, rate_per_unit, log_prefix=''):
    """Create a RentRecord for a tenant/month with duplicate protection and Sheets logging."""
    if RentRecord.objects.filter(tenant=tenant, month_year=month_year).exists():
        raise ValueError(f'A bill for "{month_year}" already exists for this tenant.')

    elec_charge = Decimal(units) * rate_per_unit
    total_due = rent_amount + elec_charge

    with transaction.atomic():
        record = RentRecord.objects.create(
            tenant=tenant,
            month_year=month_year,
            rent_amount=rent_amount,
            electricity_units=units,
            electricity_charge=elec_charge,
            total_due=total_due,
            amount_paid=Decimal('0.00'),
            status='PENDING',
        )

    note = f'Rent: ₹{rent_amount} | Electricity: ₹{elec_charge}'
    if log_prefix:
        note = f'{log_prefix} | {note}'

    log_to_sheet(
        action='Bill Generated',
        tenant_name=tenant.name,
        room=tenant.property_assigned.property_name,
        bill_month=month_year,
        amount=total_due,
        payment_method='',
        note=note,
        status='Pending',
    )
    return record


def bulk_create_bills(bill_items, *, month_year):
    """Create bills for multiple active tenants atomically and log after commit.

    Each item in bill_items is a dict with keys: tenant, rent_amount, units, rate_per_unit.
    Existing bills for (tenant, month_year) are skipped.
    """
    if not bill_items:
        raise ValueError('Please select at least one tenant to generate bills.')

    created_records = []
    with transaction.atomic():
        for item in bill_items:
            tenant = item['tenant']
            if RentRecord.objects.filter(tenant=tenant, month_year=month_year).exists():
                continue

            rent_amount = item['rent_amount']
            units = item['units']
            rate_per_unit = item['rate_per_unit']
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
            action='Bill Generated',
            tenant_name=rec.tenant.name,
            room=rec.tenant.property_assigned.property_name,
            bill_month=rec.month_year,
            amount=rec.total_due,
            payment_method='',
            note=f'Bulk | Rent: ₹{rec.rent_amount} | Electricity: ₹{rec.electricity_charge}',
            status='Pending',
        )
    return created_records


def record_bill_payment(record_id, *, amount_raw, payment_method, payment_date, note=''):
    """Atomically record a payment against a RentRecord and sync totals."""
    method = validate_choice(payment_method, Payment.PAYMENT_METHOD_CHOICES, field_name='payment method')

    with transaction.atomic():
        locked_record = get_object_or_404(RentRecord.objects.select_for_update(), id=record_id)
        locked_record.sync_from_payments()

        if locked_record.remaining <= 0:
            raise ValueError('This bill is already fully paid.')

        amount = parse_decimal(
            amount_raw,
            min_val=Decimal('0.01'),
            max_val=locked_record.remaining,
            field_name='Payment amount',
        )

        payment = Payment.objects.create(
            rent_record=locked_record,
            amount=amount,
            payment_method=method,
            payment_date=payment_date,
            note=note,
        )
        locked_record.sync_from_payments()

        transaction.on_commit(lambda: log_to_sheet(
            action='Payment Received',
            tenant_name=locked_record.tenant.name,
            room=locked_record.tenant.property_assigned.property_name,
            bill_month=locked_record.month_year,
            amount=amount,
            payment_method=method,
            note=note,
            status='Success',
        ))
    return payment, locked_record


def edit_bill_total_payment(record_id, *, target_paid_raw, payment_method, payment_date):
    """Update a RentRecord's aggregate paid amount while keeping Payment rows in sync."""
    method = validate_choice(payment_method, Payment.PAYMENT_METHOD_CHOICES, field_name='payment method')

    with transaction.atomic():
        locked_record = get_object_or_404(RentRecord.objects.select_for_update(), id=record_id)
        target_paid = parse_decimal(
            target_paid_raw,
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
    return locked_record


def edit_single_bill_payment(payment_id, *, amount_raw, payment_method, payment_date, note=''):
    """Atomically edit a single Payment entry and resync its parent RentRecord."""
    method = validate_choice(payment_method, Payment.PAYMENT_METHOD_CHOICES, field_name='payment method')

    with transaction.atomic():
        payment = get_object_or_404(Payment, id=payment_id)
        locked_record = get_object_or_404(RentRecord.objects.select_for_update(), id=payment.rent_record_id)
        locked_payment = get_object_or_404(Payment, id=payment_id, rent_record=locked_record)
        old_amount = locked_payment.amount

        other_paid = (
            locked_record.payments.exclude(id=locked_payment.id).aggregate(total=Sum('amount'))['total']
            or Decimal('0.00')
        )
        max_allowed = max(Decimal('0.00'), locked_record.total_due - other_paid)

        new_amount = parse_decimal(
            amount_raw,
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
            action='Payment Edited',
            tenant_name=locked_record.tenant.name,
            room=locked_record.tenant.property_assigned.property_name,
            bill_month=locked_record.month_year,
            amount=new_amount,
            payment_method=method,
            note=f'Changed from ₹{old_amount} to ₹{new_amount}. {note}',
            status='Updated',
        ))
    return locked_payment, locked_record


def delete_bill_payment(payment_id):
    """Atomically delete a Payment and resync its parent RentRecord."""
    with transaction.atomic():
        payment = get_object_or_404(Payment, id=payment_id)
        locked_record = get_object_or_404(RentRecord.objects.select_for_update(), id=payment.rent_record_id)
        amount = payment.amount
        method = payment.payment_method
        tenant_id = locked_record.tenant_id

        payment.delete()
        locked_record.sync_from_payments()

        transaction.on_commit(lambda: log_to_sheet(
            action='Payment Deleted',
            tenant_name=locked_record.tenant.name,
            room=locked_record.tenant.property_assigned.property_name,
            bill_month=locked_record.month_year,
            amount=amount,
            payment_method=method,
            note=f'Deleted payment of ₹{amount}',
            status='Deleted',
        ))
    return tenant_id, locked_record


def move_out_tenant_record(tenant, *, move_out_date, security_refunded, move_out_note=''):
    """Mark a tenant inactive with move-out settlement details and log to Sheets."""
    tenant.is_active = False
    tenant.move_out_date = move_out_date
    tenant.security_refunded = security_refunded
    tenant.move_out_note = move_out_note
    tenant.save()

    log_to_sheet(
        action='Tenant Moved Out',
        tenant_name=tenant.name,
        room=tenant.property_assigned.property_name,
        bill_month='',
        amount=security_refunded,
        payment_method='',
        note=f'Move out: {tenant.move_out_date} | Refunded: ₹{security_refunded} | {move_out_note}',
        status='Completed',
    )
    return tenant


def reactivate_tenant_record(tenant):
    """Reactivate an inactive tenant and log to Sheets."""
    tenant.is_active = True
    tenant.move_out_date = None
    tenant.save(update_fields=['is_active', 'move_out_date'])

    log_to_sheet(
        action='Tenant Reactivated',
        tenant_name=tenant.name,
        room=tenant.property_assigned.property_name,
        bill_month='',
        amount='',
        payment_method='',
        note='Reactivated from Previous Tenants',
        status='Success',
    )
    return tenant


def build_upi_payment_data(record):
    """Build UPI deep link and base64 QR PNG for a RentRecord's remaining balance."""
    amount = record.remaining
    note = f'{record.tenant.name} - {record.month_year}'

    if not settings.UPI_ID:
        raise ValueError('UPI_ID is not configured in environment settings.')
    if amount <= 0:
        raise ValueError('No remaining balance is due on this bill.')

    params = urllib.parse.urlencode({
        'pa': settings.UPI_ID,
        'pn': settings.UPI_NAME,
        'am': f'{amount:.2f}',
        'cu': 'INR',
        'tn': note,
    })
    upi_link = f'upi://pay?{params}'

    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(upi_link)
    qr.make(fit=True)

    img = qr.make_image(fill_color='black', back_color='white')
    buffer = io.BytesIO()
    img.save(buffer, format='PNG')
    qr_base64 = base64.b64encode(buffer.getvalue()).decode()

    return {
        'amount': amount,
        'note': note,
        'upi_link': upi_link,
        'qr_code': qr_base64,
    }


def build_whatsapp_reminder_data(record):
    """Generate smart WhatsApp reminder message and wa.me URL for a RentRecord."""
    message = generate_smart_whatsapp_message(record)
    encoded_message = urllib.parse.quote(message)
    phone = normalize_whatsapp_phone(record.tenant.phone)
    whatsapp_url = f'https://wa.me/{phone}?text={encoded_message}'
    return {
        'message': message,
        'phone': phone,
        'whatsapp_url': whatsapp_url,
    }


def manage_tenant_account(tenant, *, action='save', username='', password=''):
    """Create, reset password, toggle active, or unlink a Tenant's portal login."""
    if action == 'toggle_active':
        if not tenant.user:
            raise ValueError('No login account linked to this tenant.')
        tenant.user.is_active = not tenant.user.is_active
        tenant.user.save(update_fields=['is_active'])
        state = 'activated' if tenant.user.is_active else 'disabled'
        return f'Tenant login {state}.'

    if action == 'unlink':
        if not tenant.user:
            raise ValueError('No login account linked to this tenant.')
        linked_user = tenant.user
        tenant.user = None
        tenant.save(update_fields=['user'])
        if not linked_user.is_staff and not linked_user.is_superuser and not is_viewer(linked_user):
            linked_user.is_active = False
            linked_user.save(update_fields=['is_active'])
        return 'Tenant login unlinked.'

    if action != 'save':
        raise ValueError('Invalid account action.')

    if tenant.user is None:
        clean_username = (username or '').strip()
        if not clean_username:
            raise ValueError('Username is required.')
        if User.objects.filter(username=clean_username).exists():
            raise ValueError(f'Username "{clean_username}" is already taken.')
        if not password:
            raise ValueError('Password is required.')
        temp_user = User(username=clean_username)
        try:
            validate_password(password, user=temp_user)
        except ValidationError as exc:
            raise ValueError(' '.join(exc.messages)) from exc

        user = User.objects.create_user(
            username=clean_username,
            password=password,
            first_name=tenant.name[:150],
        )
        tenant.user = user
        tenant.save(update_fields=['user'])
        return f'Login created for username "{clean_username}".'

    if not password:
        raise ValueError('Enter a new password to reset.')
    try:
        validate_password(password, user=tenant.user)
    except ValidationError as exc:
        raise ValueError(' '.join(exc.messages)) from exc
    tenant.user.set_password(password)
    tenant.user.is_active = True
    tenant.user.save()
    return f'Password updated for "{tenant.user.username}".'
