from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    BillReceiptAPIView,
    BillUpiQrAPIView,
    BillWhatsAppAPIView,
    BulkGenerateBillsAPIView,
    CustomTokenObtainPairView,
    DashboardAPIView,
    DocumentDeleteAPIView,
    DocumentDownloadAPIView,
    ExpenseDetailAPIView,
    ExpenseListCreateAPIView,
    GenerateBillAPIView,
    MeAPIView,
    PaymentDetailAPIView,
    PropertyDetailAPIView,
    PropertyListCreateAPIView,
    RecordPaymentAPIView,
    TenantAccountAPIView,
    TenantBillsAPIView,
    TenantDetailAPIView,
    TenantDocumentsAPIView,
    TenantListCreateAPIView,
    TenantMoveOutAPIView,
    TenantPortalAPIView,
    TenantReactivateAPIView,
)

urlpatterns = [
    # Auth
    path('auth/login/', CustomTokenObtainPairView.as_view(), name='api_login'),
    path('auth/refresh/', TokenRefreshView.as_view(), name='api_token_refresh'),
    path('auth/me/', MeAPIView.as_view(), name='api_me'),

    # Management Dashboard & Tenant Portal
    path('dashboard/', DashboardAPIView.as_view(), name='api_dashboard'),
    path('my-rent/', TenantPortalAPIView.as_view(), name='api_tenant_portal'),

    # Properties
    path('properties/', PropertyListCreateAPIView.as_view(), name='api_properties'),
    path('properties/<int:property_id>/', PropertyDetailAPIView.as_view(), name='api_property_detail'),

    # Tenants
    path('tenants/', TenantListCreateAPIView.as_view(), name='api_tenants'),
    path('tenants/<int:tenant_id>/', TenantDetailAPIView.as_view(), name='api_tenant_detail'),
    path('tenants/<int:tenant_id>/move-out/', TenantMoveOutAPIView.as_view(), name='api_tenant_move_out'),
    path('tenants/<int:tenant_id>/reactivate/', TenantReactivateAPIView.as_view(), name='api_tenant_reactivate'),
    path('tenants/<int:tenant_id>/login/', TenantAccountAPIView.as_view(), name='api_tenant_login'),
    path('tenants/<int:tenant_id>/bills/', TenantBillsAPIView.as_view(), name='api_tenant_bills'),
    path('tenants/<int:tenant_id>/bills/generate/', GenerateBillAPIView.as_view(), name='api_generate_bill'),
    path('tenants/<int:tenant_id>/documents/', TenantDocumentsAPIView.as_view(), name='api_tenant_documents'),

    # Bills & Payments
    path('bills/bulk-generate/', BulkGenerateBillsAPIView.as_view(), name='api_bulk_generate_bills'),
    path('bills/<int:record_id>/receipt/', BillReceiptAPIView.as_view(), name='api_bill_receipt'),
    path('bills/<int:record_id>/upi-qr/', BillUpiQrAPIView.as_view(), name='api_bill_upi_qr'),
    path('bills/<int:record_id>/whatsapp/', BillWhatsAppAPIView.as_view(), name='api_bill_whatsapp'),
    path('bills/<int:record_id>/payments/', RecordPaymentAPIView.as_view(), name='api_record_payment'),
    path('payments/<int:payment_id>/', PaymentDetailAPIView.as_view(), name='api_payment_detail'),

    # Expenses
    path('expenses/', ExpenseListCreateAPIView.as_view(), name='api_expenses'),
    path('expenses/<int:expense_id>/', ExpenseDetailAPIView.as_view(), name='api_expense_detail'),

    # Documents
    path('documents/<int:document_id>/download/', DocumentDownloadAPIView.as_view(), name='api_document_download'),
    path('documents/<int:document_id>/', DocumentDeleteAPIView.as_view(), name='api_document_delete'),
]
