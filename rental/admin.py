from django.contrib import admin
from .models import Property, Tenant, RentRecord, Payment, Expense, TenantDocument

admin.site.register(Property)
admin.site.register(Tenant)
admin.site.register(RentRecord)
admin.site.register(Payment)
admin.site.register(Expense)
admin.site.register(TenantDocument)
