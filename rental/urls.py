from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard, name='dashboard'),

    # PWA & Play Store TWA
    path('manifest.webmanifest', views.pwa_manifest, name='pwa_manifest'),
    path('sw.js', views.pwa_service_worker, name='pwa_sw'),
    path('offline/', views.pwa_offline, name='pwa_offline'),
    path('.well-known/assetlinks.json', views.assetlinks_json, name='assetlinks_json'),
    path('privacy-policy/', views.privacy_policy, name='privacy_policy'),

    # Properties
    path('properties/', views.property_list, name='property_list'),
    path('properties/add/', views.add_property, name='add_property'),
    path('properties/<int:property_id>/edit/', views.edit_property, name='edit_property'),

    # Tenants
    path('my-rent/', views.tenant_portal, name='tenant_portal'),
    path('add-tenant/', views.add_tenant, name='add_tenant'),
    path('edit-tenant/<int:tenant_id>/', views.edit_tenant, name='edit_tenant'),
    path('tenant-login/<int:tenant_id>/', views.manage_tenant_login, name='manage_tenant_login'),
    path('move-out/<int:tenant_id>/', views.move_out_tenant, name='move_out'),
    path('reactivate-tenant/<int:tenant_id>/', views.reactivate_tenant, name='reactivate_tenant'),
    path('inactive-tenants/', views.inactive_tenants, name='inactive_tenants'),

    # Billing & Payments
    path('bulk-bills/', views.bulk_generate_bills, name='bulk_generate_bills'),
    path('generate-bill/<int:tenant_id>/', views.generate_bill, name='generate_bill'),
    path('bills/<int:tenant_id>/', views.tenant_bills, name='tenant_bills'),
    path('receipt/<int:record_id>/', views.bill_receipt, name='bill_receipt'),
    path('send-whatsapp/<int:record_id>/', views.send_whatsapp_bill, name='send_whatsapp'),
    path('record-payment/<int:record_id>/', views.record_payment, name='record_payment'),
    path('edit-payment/<int:record_id>/', views.edit_payment, name='edit_payment'),
    path('edit-single-payment/<int:payment_id>/', views.edit_single_payment, name='edit_single_payment'),
    path('delete-payment/<int:payment_id>/', views.delete_payment, name='delete_payment'),
    path('upi-qr/<int:record_id>/', views.generate_upi_qr, name='upi_qr'),

    # Documents
    path('documents/<int:tenant_id>/', views.tenant_documents, name='tenant_documents'),
    path('view-document/<int:document_id>/', views.view_document, name='view_document'),
    path('delete-document/<int:document_id>/', views.delete_document, name='delete_document'),

    # Expenses
    path('expenses/', views.expense_list, name='expense_list'),
    path('add-expense/', views.add_expense, name='add_expense'),
    path('expenses/<int:expense_id>/edit/', views.edit_expense, name='edit_expense'),
    path('expenses/<int:expense_id>/delete/', views.delete_expense, name='delete_expense'),

    # CSV Exports
    path('export/bills/', views.export_bills_csv, name='export_bills_csv'),
    path('export/expenses/', views.export_expenses_csv, name='export_expenses_csv'),
]
