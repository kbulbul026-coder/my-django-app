# किराया प्रबंधन — Flutter Mobile App

Native Flutter client connected to the Django REST API (`/api/...`) using JWT authentication (`SimpleJWT`).

## Supported Roles
- **Owner / Admin**: Full dashboard, properties, tenants, bills, bulk bills, payments, WhatsApp reminders, UPI QR, document uploads, expenses, and tenant login management.
- **View Only**: Read-only access across Dashboard, Properties, Bills, Receipts, UPI QR, Expenses, Documents, and Previous Tenants.
- **Tenant**: Self-service **My Rent** portal with bill history, receipts, UPI QR payment deep-links, and uploaded documents.

## Local Build & Run (PC / Mac / Android Studio)
```bash
cd flutter_app
flutter create --platforms=android --org com.kbulbul --project-name kiraya_app .
flutter pub get
flutter analyze
flutter test
flutter run
```

## Cloud APK Build (GitHub Actions)
Push to `main` (affecting `flutter_app/**`) or trigger **Actions → Build Flutter Android APK** in GitHub to download `kiraya-flutter-apk`.
