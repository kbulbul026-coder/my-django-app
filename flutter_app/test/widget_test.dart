import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:kiraya_app/main.dart';
import 'package:kiraya_app/models/rental_models.dart';
import 'package:kiraya_app/screens/home_shell.dart';
import 'package:kiraya_app/services/api_client.dart';
import 'package:kiraya_app/services/rental_service.dart';

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  test('ApiClient logs in and automatically refreshes token on 401', () async {
    var dashboardCalls = 0;
    final mockClient = MockClient((request) async {
      if (request.url.path == '/api/auth/login/') {
        return http.Response(
          jsonEncode({
            'access': 'access_1',
            'refresh': 'refresh_1',
            'user': {
              'id': 1,
              'username': 'owner',
              'first_name': 'Owner',
              'role': 'owner',
              'is_owner': true,
              'is_viewer': false,
              'can_view_rental': true,
              'tenant_id': null,
            },
          }),
          200,
        );
      }
      if (request.url.path == '/api/auth/refresh/') {
        return http.Response(jsonEncode({'access': 'access_2'}), 200);
      }
      if (request.url.path == '/api/dashboard/') {
        dashboardCalls += 1;
        if (request.headers['Authorization'] == 'Bearer access_1') {
          return http.Response('{"detail":"Token expired"}', 401);
        }
        return http.Response(
          jsonEncode({
            'metrics': {
              'total_tenants': 1,
              'total_collected': '5000.00',
              'total_pending': '0.00',
              'total_expense': '500.00',
              'net_profit': '4500.00',
              'month_collected': '5000.00',
              'month_expense': '500.00',
              'month_net': '4500.00',
              'current_month_label': 'December 2026',
              'due_count': 0,
            },
            'properties': [],
            'tenants': [],
          }),
          200,
        );
      }
      return http.Response('Not found', 404);
    });

    final api = ApiClient(httpClient: mockClient);
    await api.init();
    final user = await api.login('owner', 'secret');
    expect(user.role, 'owner');
    expect(user.isOwner, isTrue);

    final service = RentalService(api);
    final dashboard = await service.fetchDashboard();
    expect(dashboardCalls, 2);
    expect(dashboard.metrics.netProfit, '4500.00');
  });

  testWidgets('Shows LoginScreen when unauthenticated', (tester) async {
    final api = ApiClient(httpClient: MockClient((_) async => http.Response('{}', 200)));
    await tester.pumpWidget(KirayaFlutterApp(apiClient: api));
    await tester.pumpAndSettle();

    expect(find.text('किराया प्रबंधन'), findsOneWidget);
    expect(find.text('Sign In'), findsOneWidget);
  });

  testWidgets('View Only user sees View Only badge and no Add Tenant button', (tester) async {
    final mockClient = MockClient((request) async {
      if (request.url.path == '/api/dashboard/') {
        return http.Response(
          jsonEncode({
            'metrics': {
              'total_tenants': 0,
              'total_collected': '0.00',
              'total_pending': '0.00',
              'total_expense': '0.00',
              'net_profit': '0.00',
              'month_collected': '0.00',
              'month_expense': '0.00',
              'month_net': '0.00',
              'current_month_label': 'December 2026',
              'due_count': 0,
            },
            'properties': [],
            'tenants': [],
          }),
          200,
        );
      }
      return http.Response('[]', 200);
    });

    final service = RentalService(ApiClient(httpClient: mockClient));
    const viewer = UserProfile(
      id: 2,
      username: 'viewer',
      firstName: 'Staff',
      role: 'viewer',
      isOwner: false,
      isViewer: true,
      canViewRental: true,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: HomeShell(service: service, user: viewer, onLogout: () {}),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('View Only'), findsOneWidget);
    expect(find.text('Add Tenant'), findsNothing);
  });

  testWidgets('Tenant user routes directly to Tenant Portal', (tester) async {
    final mockClient = MockClient((request) async {
      if (request.url.path == '/api/my-rent/') {
        return http.Response(
          jsonEncode({
            'tenant': {
              'id': 10,
              'name': 'Amit Kumar',
              'phone': '9876543210',
              'property_assigned': 1,
              'property_name': 'Room 101',
              'property_rent': '5000.00',
              'move_in_date': '2026-01-01',
              'advance_security': '5000.00',
              'security_refunded': '0.00',
              'move_out_note': '',
              'is_active': true,
              'billing_day': 5,
              'latest_status': 'PAID',
              'has_login': true,
              'login_username': 'amit',
              'login_active': true,
            },
            'summary': {
              'total_paid': '5000.00',
              'total_pending': '0.00',
              'total_bills': 1,
            },
            'records': [],
            'documents': [],
          }),
          200,
        );
      }
      return http.Response('{}', 404);
    });

    final service = RentalService(ApiClient(httpClient: mockClient));
    const tenantUser = UserProfile(
      id: 3,
      username: 'amit',
      firstName: 'Amit',
      role: 'tenant',
      isOwner: false,
      isViewer: false,
      canViewRental: false,
      tenantId: 10,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: HomeShell(service: service, user: tenantUser, onLogout: () {}),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('My Rent (मेरा किराया)'), findsOneWidget);
    expect(find.text('Amit Kumar'), findsOneWidget);
  });
}
