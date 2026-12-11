import 'dart:typed_data';

import '../models/rental_models.dart';
import 'api_client.dart';

class RentalService {
  final ApiClient api;

  RentalService(this.api);

  Future<UserProfile> fetchMe() async {
    final data = await api.requestJson('GET', '/api/auth/me/') as Map<String, dynamic>;
    return UserProfile.fromJson(data);
  }

  Future<DashboardData> fetchDashboard({
    String query = '',
    String status = '',
    String propertyId = '',
    bool dueOnly = false,
  }) async {
    final params = <String, String>{};
    if (query.trim().isNotEmpty) params['q'] = query.trim();
    if (status.isNotEmpty) params['status'] = status;
    if (propertyId.isNotEmpty) params['property'] = propertyId;
    if (dueOnly) params['due_only'] = '1';

    final data = await api.requestJson('GET', '/api/dashboard/', queryParams: params) as Map<String, dynamic>;
    return DashboardData.fromJson(data);
  }

  Future<List<PropertyItem>> fetchProperties() async {
    final data = await api.requestJson('GET', '/api/properties/') as List<dynamic>;
    return data.map((e) => PropertyItem.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<PropertyItem> createProperty({
    required String propertyName,
    required String address,
    required String monthlyRent,
  }) async {
    final data = await api.requestJson('POST', '/api/properties/', body: {
      'property_name': propertyName,
      'address': address,
      'monthly_rent': monthlyRent,
    }) as Map<String, dynamic>;
    return PropertyItem.fromJson(data);
  }

  Future<PropertyItem> updateProperty(
    int propertyId, {
    required String propertyName,
    required String address,
    required String monthlyRent,
  }) async {
    final data = await api.requestJson('PUT', '/api/properties/$propertyId/', body: {
      'property_name': propertyName,
      'address': address,
      'monthly_rent': monthlyRent,
    }) as Map<String, dynamic>;
    return PropertyItem.fromJson(data);
  }

  Future<List<TenantItem>> fetchTenants({bool active = true}) async {
    final data = await api.requestJson(
      'GET',
      '/api/tenants/',
      queryParams: {'is_active': active ? 'true' : 'false'},
    ) as List<dynamic>;
    return data.map((e) => TenantItem.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<TenantItem> createTenant({
    required String name,
    required String phone,
    required int propertyId,
    required String advanceSecurity,
    required int billingDay,
  }) async {
    final data = await api.requestJson('POST', '/api/tenants/', body: {
      'name': name,
      'phone': phone,
      'property_assigned': propertyId,
      'advance_security': advanceSecurity,
      'billing_day': billingDay,
    }) as Map<String, dynamic>;
    return TenantItem.fromJson(data);
  }

  Future<TenantItem> updateTenant(
    int tenantId, {
    required String name,
    required String phone,
    required int propertyId,
    required String advanceSecurity,
    required int billingDay,
  }) async {
    final data = await api.requestJson('PUT', '/api/tenants/$tenantId/', body: {
      'name': name,
      'phone': phone,
      'property_assigned': propertyId,
      'advance_security': advanceSecurity,
      'billing_day': billingDay,
    }) as Map<String, dynamic>;
    return TenantItem.fromJson(data);
  }

  Future<void> moveOutTenant(
    int tenantId, {
    required String moveOutDate,
    required String securityRefunded,
    required String moveOutNote,
  }) async {
    await api.requestJson('POST', '/api/tenants/$tenantId/move-out/', body: {
      'move_out_date': moveOutDate,
      'security_refunded': securityRefunded,
      'move_out_note': moveOutNote,
    });
  }

  Future<void> reactivateTenant(int tenantId) async {
    await api.requestJson('POST', '/api/tenants/$tenantId/reactivate/', body: {});
  }

  Future<Map<String, dynamic>> fetchTenantAccount(int tenantId) async {
    return await api.requestJson('GET', '/api/tenants/$tenantId/login/') as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> manageTenantAccount(
    int tenantId, {
    required String action,
    String username = '',
    String password = '',
  }) async {
    return await api.requestJson('POST', '/api/tenants/$tenantId/login/', body: {
      'action': action,
      'username': username,
      'password': password,
    }) as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> fetchTenantBills(int tenantId) async {
    final data = await api.requestJson('GET', '/api/tenants/$tenantId/bills/') as Map<String, dynamic>;
    return {
      'tenant': TenantItem.fromJson(data['tenant'] as Map<String, dynamic>),
      'summary': data['summary'] as Map<String, dynamic>,
      'records': (data['records'] as List<dynamic>)
          .map((e) => RentRecordItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    };
  }

  Future<RentRecordItem> generateBill(
    int tenantId, {
    required String monthInput,
    required String rentAmount,
    required int units,
    required String rate,
  }) async {
    final data = await api.requestJson('POST', '/api/tenants/$tenantId/bills/generate/', body: {
      'month_input': monthInput,
      'rent_amount': rentAmount,
      'units': units,
      'rate': rate,
    }) as Map<String, dynamic>;
    return RentRecordItem.fromJson(data);
  }

  Future<Map<String, dynamic>> fetchBulkPending({String? monthInput}) async {
    final params = <String, String>{};
    if (monthInput != null && monthInput.isNotEmpty) {
      params['month'] = monthInput;
    }
    final data = await api.requestJson('GET', '/api/bills/bulk-generate/', queryParams: params)
        as Map<String, dynamic>;
    return {
      'month_input': data['month_input'] as String,
      'month_year': data['month_year'] as String,
      'pending_tenants': (data['pending_tenants'] as List<dynamic>)
          .map((e) => TenantItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    };
  }

  Future<int> bulkGenerateBills({
    required String monthInput,
    required List<Map<String, dynamic>> bills,
  }) async {
    final data = await api.requestJson('POST', '/api/bills/bulk-generate/', body: {
      'month_input': monthInput,
      'bills': bills,
    }) as Map<String, dynamic>;
    return (data['created_count'] ?? 0) as int;
  }

  Future<void> recordPayment(
    int recordId, {
    required String amount,
    required String paymentMethod,
    required String paymentDate,
    String note = '',
  }) async {
    await api.requestJson('POST', '/api/bills/$recordId/payments/', body: {
      'amount': amount,
      'payment_method': paymentMethod,
      'payment_date': paymentDate,
      'note': note,
    });
  }

  Future<void> updatePayment(
    int paymentId, {
    required String amount,
    required String paymentMethod,
    required String paymentDate,
    String note = '',
  }) async {
    await api.requestJson('PATCH', '/api/payments/$paymentId/', body: {
      'amount': amount,
      'payment_method': paymentMethod,
      'payment_date': paymentDate,
      'note': note,
    });
  }

  Future<void> deletePayment(int paymentId) async {
    await api.requestJson('DELETE', '/api/payments/$paymentId/');
  }

  Future<Map<String, dynamic>> fetchBillReceipt(int recordId) async {
    final data = await api.requestJson('GET', '/api/bills/$recordId/receipt/') as Map<String, dynamic>;
    return {
      'record': RentRecordItem.fromJson(data['record'] as Map<String, dynamic>),
      'owner_name': (data['owner_name'] ?? 'Property Owner') as String,
      'generated_on': (data['generated_on'] ?? '') as String,
    };
  }

  Future<UpiPaymentData> fetchUpiQr(int recordId) async {
    final data = await api.requestJson('GET', '/api/bills/$recordId/upi-qr/') as Map<String, dynamic>;
    return UpiPaymentData.fromJson(data);
  }

  Future<Map<String, dynamic>> fetchWhatsAppReminder(int recordId) async {
    return await api.requestJson('GET', '/api/bills/$recordId/whatsapp/') as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> fetchExpenses({
    String month = '',
    String category = '',
    String property = '',
  }) async {
    final params = <String, String>{};
    if (month.isNotEmpty) params['month'] = month;
    if (category.isNotEmpty) params['category'] = category;
    if (property.isNotEmpty) params['property'] = property;

    final data = await api.requestJson('GET', '/api/expenses/', queryParams: params) as Map<String, dynamic>;
    return {
      'total_expense': (data['total_expense'] ?? '0.00').toString(),
      'categories': data['categories'] as List<dynamic>? ?? [],
      'expenses': (data['expenses'] as List<dynamic>? ?? [])
          .map((e) => ExpenseItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    };
  }

  Future<void> createExpense({
    required String date,
    required String amount,
    required String category,
    int? propertyId,
    required String description,
    required String paymentMethod,
  }) async {
    await api.requestJson('POST', '/api/expenses/', body: {
      'date': date,
      'amount': amount,
      'category': category,
      'property': propertyId,
      'description': description,
      'payment_method': paymentMethod,
    });
  }

  Future<void> updateExpense(
    int expenseId, {
    required String date,
    required String amount,
    required String category,
    int? propertyId,
    required String description,
    required String paymentMethod,
  }) async {
    await api.requestJson('PUT', '/api/expenses/$expenseId/', body: {
      'date': date,
      'amount': amount,
      'category': category,
      'property': propertyId,
      'description': description,
      'payment_method': paymentMethod,
    });
  }

  Future<void> deleteExpense(int expenseId) async {
    await api.requestJson('DELETE', '/api/expenses/$expenseId/');
  }

  Future<List<DocumentItem>> fetchTenantDocuments(int tenantId) async {
    final data = await api.requestJson('GET', '/api/tenants/$tenantId/documents/') as Map<String, dynamic>;
    return (data['documents'] as List<dynamic>? ?? [])
        .map((e) => DocumentItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<DocumentItem> uploadTenantDocument(
    int tenantId, {
    required String documentType,
    required String title,
    required String filename,
    required Uint8List bytes,
  }) async {
    final data = await api.uploadMultipart(
      '/api/tenants/$tenantId/documents/',
      fields: {
        'document_type': documentType,
        'title': title,
      },
      fileField: 'file',
      filename: filename,
      bytes: bytes,
    ) as Map<String, dynamic>;
    return DocumentItem.fromJson(data);
  }

  Future<void> deleteDocument(int documentId) async {
    await api.requestJson('DELETE', '/api/documents/$documentId/');
  }

  Future<Uint8List> downloadDocumentBytes(String downloadUrl) {
    return api.downloadBytes(downloadUrl);
  }

  Future<TenantPortalData> fetchTenantPortal() async {
    final data = await api.requestJson('GET', '/api/my-rent/') as Map<String, dynamic>;
    return TenantPortalData.fromJson(data);
  }
}
