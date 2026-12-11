from decimal import Decimal
from django.urls import reverse
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from rental.models import Expense, Payment, Property, RentRecord, Tenant, TenantDocument
from rental.roles import can_view_rental, is_owner, is_viewer
from rental.services import get_tenant_profile, validate_document_upload


def user_role_payload(user):
    """Build a consistent user + role summary dict for auth and profile responses."""
    tenant = get_tenant_profile(user)
    owner = is_owner(user)
    viewer = is_viewer(user)
    if owner:
        role = 'owner'
    elif viewer:
        role = 'viewer'
    elif tenant is not None:
        role = 'tenant'
    else:
        role = 'none'

    return {
        'id': user.id,
        'username': user.username,
        'first_name': user.first_name,
        'role': role,
        'is_owner': owner,
        'is_viewer': viewer,
        'can_view_rental': can_view_rental(user),
        'tenant_id': tenant.id if tenant else None,
    }


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Include user profile & role metadata alongside JWT access/refresh tokens."""

    def validate(self, attrs):
        data = super().validate(attrs)
        data['user'] = user_role_payload(self.user)
        return data


class PropertySerializer(serializers.ModelSerializer):
    active_tenants_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Property
        fields = ['id', 'property_name', 'address', 'monthly_rent', 'active_tenants_count']

    def validate_property_name(self, value):
        clean = value.strip()
        if not clean:
            raise serializers.ValidationError('Property name is required.')
        return clean

    def validate_address(self, value):
        clean = value.strip()
        if not clean:
            raise serializers.ValidationError('Address is required.')
        return clean

    def validate_monthly_rent(self, value):
        if value < Decimal('0.00'):
            raise serializers.ValidationError('Monthly rent must be at least 0.00.')
        return value


class TenantSerializer(serializers.ModelSerializer):
    property_name = serializers.CharField(source='property_assigned.property_name', read_only=True)
    property_rent = serializers.DecimalField(
        source='property_assigned.monthly_rent',
        max_digits=10,
        decimal_places=2,
        read_only=True,
    )
    latest_status = serializers.CharField(read_only=True)
    has_login = serializers.SerializerMethodField()
    login_username = serializers.SerializerMethodField()
    login_active = serializers.SerializerMethodField()

    class Meta:
        model = Tenant
        fields = [
            'id', 'name', 'phone', 'property_assigned', 'property_name', 'property_rent',
            'move_in_date', 'move_out_date', 'advance_security', 'security_refunded',
            'move_out_note', 'is_active', 'billing_day', 'latest_status',
            'has_login', 'login_username', 'login_active',
        ]
        read_only_fields = ['move_out_date', 'security_refunded', 'move_out_note', 'is_active']

    def get_has_login(self, obj):
        return obj.user_id is not None

    def get_login_username(self, obj):
        return obj.user.username if obj.user_id else None

    def get_login_active(self, obj):
        return bool(obj.user.is_active) if obj.user_id else False

    def validate_name(self, value):
        clean = value.strip()
        if not clean:
            raise serializers.ValidationError('Tenant name is required.')
        return clean

    def validate_phone(self, value):
        clean = value.strip()
        if not clean:
            raise serializers.ValidationError('Phone number is required.')
        return clean

    def validate_billing_day(self, value):
        if value < 1 or value > 28:
            raise serializers.ValidationError('Billing day must be between 1 and 28.')
        return value

    def validate_advance_security(self, value):
        if value < Decimal('0.00'):
            raise serializers.ValidationError('Advance security cannot be negative.')
        return value


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ['id', 'rent_record', 'amount', 'payment_method', 'payment_date', 'note', 'created_at']
        read_only_fields = ['id', 'rent_record', 'created_at']


class RentRecordSerializer(serializers.ModelSerializer):
    tenant_name = serializers.CharField(source='tenant.name', read_only=True)
    tenant_phone = serializers.CharField(source='tenant.phone', read_only=True)
    property_name = serializers.CharField(source='tenant.property_assigned.property_name', read_only=True)
    remaining = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)

    class Meta:
        model = RentRecord
        fields = [
            'id', 'tenant', 'tenant_name', 'tenant_phone', 'property_name',
            'month_year', 'rent_amount', 'electricity_units', 'electricity_charge',
            'total_due', 'amount_paid', 'remaining', 'status', 'payment_method',
            'payment_date', 'created_at', 'payments',
        ]


class ExpenseSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    property_name = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = [
            'id', 'date', 'amount', 'category', 'category_display',
            'property', 'property_name', 'description', 'payment_method', 'created_at',
        ]

    def get_property_name(self, obj):
        return obj.property.property_name if obj.property_id else 'Common'

    def validate_amount(self, value):
        if value < Decimal('0.01'):
            raise serializers.ValidationError('Expense amount must be at least 0.01.')
        return value


class TenantDocumentSerializer(serializers.ModelSerializer):
    document_type_display = serializers.CharField(source='get_document_type_display', read_only=True)
    download_url = serializers.SerializerMethodField()
    file = serializers.FileField(write_only=True)

    class Meta:
        model = TenantDocument
        fields = [
            'id', 'tenant', 'document_type', 'document_type_display',
            'title', 'file', 'download_url', 'uploaded_at',
        ]
        read_only_fields = ['id', 'tenant', 'uploaded_at']

    def get_download_url(self, obj):
        request = self.context.get('request')
        url = reverse('api_document_download', args=[obj.id])
        return request.build_absolute_uri(url) if request else url

    def validate_file(self, value):
        try:
            validate_document_upload(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return value
