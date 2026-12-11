class UserProfile {
  final int id;
  final String username;
  final String firstName;
  final String role; // 'owner' | 'viewer' | 'tenant' | 'none'
  final bool isOwner;
  final bool isViewer;
  final bool canViewRental;
  final int? tenantId;

  const UserProfile({
    required this.id,
    required this.username,
    required this.firstName,
    required this.role,
    required this.isOwner,
    required this.isViewer,
    required this.canViewRental,
    this.tenantId,
  });

  factory UserProfile.fromJson(Map<String, dynamic> json) {
    return UserProfile(
      id: json['id'] as int,
      username: (json['username'] ?? '') as String,
      firstName: (json['first_name'] ?? '') as String,
      role: (json['role'] ?? 'none') as String,
      isOwner: (json['is_owner'] ?? false) as bool,
      isViewer: (json['is_viewer'] ?? false) as bool,
      canViewRental: (json['can_view_rental'] ?? false) as bool,
      tenantId: json['tenant_id'] as int?,
    );
  }

  Map<String, dynamic> toJson() => {
        'id': id,
        'username': username,
        'first_name': firstName,
        'role': role,
        'is_owner': isOwner,
        'is_viewer': isViewer,
        'can_view_rental': canViewRental,
        'tenant_id': tenantId,
      };
}

class PropertyItem {
  final int id;
  final String propertyName;
  final String address;
  final String monthlyRent;
  final int activeTenantsCount;

  const PropertyItem({
    required this.id,
    required this.propertyName,
    required this.address,
    required this.monthlyRent,
    required this.activeTenantsCount,
  });

  factory PropertyItem.fromJson(Map<String, dynamic> json) {
    return PropertyItem(
      id: json['id'] as int,
      propertyName: (json['property_name'] ?? '') as String,
      address: (json['address'] ?? '') as String,
      monthlyRent: (json['monthly_rent'] ?? '0.00').toString(),
      activeTenantsCount: (json['active_tenants_count'] ?? 0) as int,
    );
  }
}

class TenantItem {
  final int id;
  final String name;
  final String phone;
  final int propertyAssigned;
  final String propertyName;
  final String propertyRent;
  final String moveInDate;
  final String? moveOutDate;
  final String advanceSecurity;
  final String securityRefunded;
  final String moveOutNote;
  final bool isActive;
  final int billingDay;
  final String latestStatus;
  final bool hasLogin;
  final String? loginUsername;
  final bool loginActive;
  final bool isBillDue;

  const TenantItem({
    required this.id,
    required this.name,
    required this.phone,
    required this.propertyAssigned,
    required this.propertyName,
    required this.propertyRent,
    required this.moveInDate,
    this.moveOutDate,
    required this.advanceSecurity,
    required this.securityRefunded,
    required this.moveOutNote,
    required this.isActive,
    required this.billingDay,
    required this.latestStatus,
    required this.hasLogin,
    this.loginUsername,
    required this.loginActive,
    this.isBillDue = false,
  });

  factory TenantItem.fromJson(Map<String, dynamic> json) {
    return TenantItem(
      id: json['id'] as int,
      name: (json['name'] ?? '') as String,
      phone: (json['phone'] ?? '') as String,
      propertyAssigned: (json['property_assigned'] ?? 0) as int,
      propertyName: (json['property_name'] ?? '') as String,
      propertyRent: (json['property_rent'] ?? '0.00').toString(),
      moveInDate: (json['move_in_date'] ?? '') as String,
      moveOutDate: json['move_out_date'] as String?,
      advanceSecurity: (json['advance_security'] ?? '0.00').toString(),
      securityRefunded: (json['security_refunded'] ?? '0.00').toString(),
      moveOutNote: (json['move_out_note'] ?? '') as String,
      isActive: (json['is_active'] ?? true) as bool,
      billingDay: (json['billing_day'] ?? 1) as int,
      latestStatus: (json['latest_status'] ?? 'No Bill') as String,
      hasLogin: (json['has_login'] ?? false) as bool,
      loginUsername: json['login_username'] as String?,
      loginActive: (json['login_active'] ?? false) as bool,
      isBillDue: (json['is_bill_due'] ?? false) as bool,
    );
  }
}

class DashboardMetrics {
  final int totalTenants;
  final String totalCollected;
  final String totalPending;
  final String totalExpense;
  final String netProfit;
  final String monthCollected;
  final String monthExpense;
  final String monthNet;
  final String currentMonthLabel;
  final int dueCount;

  const DashboardMetrics({
    required this.totalTenants,
    required this.totalCollected,
    required this.totalPending,
    required this.totalExpense,
    required this.netProfit,
    required this.monthCollected,
    required this.monthExpense,
    required this.monthNet,
    required this.currentMonthLabel,
    required this.dueCount,
  });

  factory DashboardMetrics.fromJson(Map<String, dynamic> json) {
    return DashboardMetrics(
      totalTenants: (json['total_tenants'] ?? 0) as int,
      totalCollected: (json['total_collected'] ?? '0.00').toString(),
      totalPending: (json['total_pending'] ?? '0.00').toString(),
      totalExpense: (json['total_expense'] ?? '0.00').toString(),
      netProfit: (json['net_profit'] ?? '0.00').toString(),
      monthCollected: (json['month_collected'] ?? '0.00').toString(),
      monthExpense: (json['month_expense'] ?? '0.00').toString(),
      monthNet: (json['month_net'] ?? '0.00').toString(),
      currentMonthLabel: (json['current_month_label'] ?? '') as String,
      dueCount: (json['due_count'] ?? 0) as int,
    );
  }
}

class DashboardData {
  final DashboardMetrics metrics;
  final List<PropertyItem> properties;
  final List<TenantItem> tenants;

  const DashboardData({
    required this.metrics,
    required this.properties,
    required this.tenants,
  });

  factory DashboardData.fromJson(Map<String, dynamic> json) {
    return DashboardData(
      metrics: DashboardMetrics.fromJson(json['metrics'] as Map<String, dynamic>),
      properties: (json['properties'] as List<dynamic>? ?? [])
          .map((e) => PropertyItem.fromJson(e as Map<String, dynamic>))
          .toList(),
      tenants: (json['tenants'] as List<dynamic>? ?? [])
          .map((e) => TenantItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }
}

class PaymentItem {
  final int id;
  final int rentRecord;
  final String amount;
  final String paymentMethod;
  final String paymentDate;
  final String note;

  const PaymentItem({
    required this.id,
    required this.rentRecord,
    required this.amount,
    required this.paymentMethod,
    required this.paymentDate,
    required this.note,
  });

  factory PaymentItem.fromJson(Map<String, dynamic> json) {
    return PaymentItem(
      id: json['id'] as int,
      rentRecord: json['rent_record'] as int,
      amount: (json['amount'] ?? '0.00').toString(),
      paymentMethod: (json['payment_method'] ?? 'CASH') as String,
      paymentDate: (json['payment_date'] ?? '') as String,
      note: (json['note'] ?? '') as String,
    );
  }
}

class RentRecordItem {
  final int id;
  final int tenant;
  final String tenantName;
  final String tenantPhone;
  final String propertyName;
  final String monthYear;
  final String rentAmount;
  final int electricityUnits;
  final String electricityCharge;
  final String totalDue;
  final String amountPaid;
  final String remaining;
  final String status;
  final String? paymentMethod;
  final String? paymentDate;
  final List<PaymentItem> payments;

  const RentRecordItem({
    required this.id,
    required this.tenant,
    required this.tenantName,
    required this.tenantPhone,
    required this.propertyName,
    required this.monthYear,
    required this.rentAmount,
    required this.electricityUnits,
    required this.electricityCharge,
    required this.totalDue,
    required this.amountPaid,
    required this.remaining,
    required this.status,
    this.paymentMethod,
    this.paymentDate,
    required this.payments,
  });

  factory RentRecordItem.fromJson(Map<String, dynamic> json) {
    return RentRecordItem(
      id: json['id'] as int,
      tenant: json['tenant'] as int,
      tenantName: (json['tenant_name'] ?? '') as String,
      tenantPhone: (json['tenant_phone'] ?? '') as String,
      propertyName: (json['property_name'] ?? '') as String,
      monthYear: (json['month_year'] ?? '') as String,
      rentAmount: (json['rent_amount'] ?? '0.00').toString(),
      electricityUnits: (json['electricity_units'] ?? 0) as int,
      electricityCharge: (json['electricity_charge'] ?? '0.00').toString(),
      totalDue: (json['total_due'] ?? '0.00').toString(),
      amountPaid: (json['amount_paid'] ?? '0.00').toString(),
      remaining: (json['remaining'] ?? '0.00').toString(),
      status: (json['status'] ?? 'PENDING') as String,
      paymentMethod: json['payment_method'] as String?,
      paymentDate: json['payment_date'] as String?,
      payments: (json['payments'] as List<dynamic>? ?? [])
          .map((e) => PaymentItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }
}

class ExpenseItem {
  final int id;
  final String date;
  final String amount;
  final String category;
  final String categoryDisplay;
  final int? property;
  final String propertyName;
  final String description;
  final String paymentMethod;

  const ExpenseItem({
    required this.id,
    required this.date,
    required this.amount,
    required this.category,
    required this.categoryDisplay,
    this.property,
    required this.propertyName,
    required this.description,
    required this.paymentMethod,
  });

  factory ExpenseItem.fromJson(Map<String, dynamic> json) {
    return ExpenseItem(
      id: json['id'] as int,
      date: (json['date'] ?? '') as String,
      amount: (json['amount'] ?? '0.00').toString(),
      category: (json['category'] ?? 'OTHER') as String,
      categoryDisplay: (json['category_display'] ?? '') as String,
      property: json['property'] as int?,
      propertyName: (json['property_name'] ?? 'Common') as String,
      description: (json['description'] ?? '') as String,
      paymentMethod: (json['payment_method'] ?? 'CASH') as String,
    );
  }
}

class DocumentItem {
  final int id;
  final int tenant;
  final String documentType;
  final String documentTypeDisplay;
  final String title;
  final String downloadUrl;
  final String uploadedAt;

  const DocumentItem({
    required this.id,
    required this.tenant,
    required this.documentType,
    required this.documentTypeDisplay,
    required this.title,
    required this.downloadUrl,
    required this.uploadedAt,
  });

  factory DocumentItem.fromJson(Map<String, dynamic> json) {
    return DocumentItem(
      id: json['id'] as int,
      tenant: json['tenant'] as int,
      documentType: (json['document_type'] ?? 'OTHER') as String,
      documentTypeDisplay: (json['document_type_display'] ?? '') as String,
      title: (json['title'] ?? '') as String,
      downloadUrl: (json['download_url'] ?? '') as String,
      uploadedAt: (json['uploaded_at'] ?? '') as String,
    );
  }
}

class UpiPaymentData {
  final int recordId;
  final String tenantName;
  final String monthYear;
  final String amount;
  final String note;
  final String upiLink;
  final String qrCodeBase64;

  const UpiPaymentData({
    required this.recordId,
    required this.tenantName,
    required this.monthYear,
    required this.amount,
    required this.note,
    required this.upiLink,
    required this.qrCodeBase64,
  });

  factory UpiPaymentData.fromJson(Map<String, dynamic> json) {
    return UpiPaymentData(
      recordId: json['record_id'] as int,
      tenantName: (json['tenant_name'] ?? '') as String,
      monthYear: (json['month_year'] ?? '') as String,
      amount: (json['amount'] ?? '0.00').toString(),
      note: (json['note'] ?? '') as String,
      upiLink: (json['upi_link'] ?? '') as String,
      qrCodeBase64: (json['qr_code_base64'] ?? '') as String,
    );
  }
}

class TenantPortalData {
  final TenantItem tenant;
  final String totalPaid;
  final String totalPending;
  final int totalBills;
  final List<RentRecordItem> records;
  final List<DocumentItem> documents;

  const TenantPortalData({
    required this.tenant,
    required this.totalPaid,
    required this.totalPending,
    required this.totalBills,
    required this.records,
    required this.documents,
  });

  factory TenantPortalData.fromJson(Map<String, dynamic> json) {
    final summary = json['summary'] as Map<String, dynamic>? ?? {};
    return TenantPortalData(
      tenant: TenantItem.fromJson(json['tenant'] as Map<String, dynamic>),
      totalPaid: (summary['total_paid'] ?? '0.00').toString(),
      totalPending: (summary['total_pending'] ?? '0.00').toString(),
      totalBills: (summary['total_bills'] ?? 0) as int,
      records: (json['records'] as List<dynamic>? ?? [])
          .map((e) => RentRecordItem.fromJson(e as Map<String, dynamic>))
          .toList(),
      documents: (json['documents'] as List<dynamic>? ?? [])
          .map((e) => DocumentItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }
}
