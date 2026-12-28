# دو مسیر بهره‌برداری

## QM موجود با Application سالم

ابتدا `inspect-existing-qms.yml` را طبق `EXISTING-QM-OBSERVATION.md` با نام کانال‌های واقعی اجرا کنید. گزارش فقط خواندنی است. برای دسته‌بندی انتخابی می‌توانید دستور زیر را اجرا کنید.

```bash
read -r -p 'Audit report path: ' REPORT
read -r -p 'Queue manager name: ' QM
python bin/classify-qm-workflow.py --report "$REPORT" --qm "$QM"
```

برای چند QM گزینه `--qm` را تکرار کنید. نتیجه فقط راهنمای بررسی است و اجازه اعمال تغییر نمی‌دهد. مشاهده سیاست App اثبات اتصال واقعی نیست. گزارش Monitoring را هم برای هر سه نود بررسی کنید.

Application، رمز، کانال، OAM و SSLKEYR موجود را حفظ کنید. Web به کانال mTLS مستقل، اعتماد CA تأییدشده، هویت‌های محدود، CCDT و ثبت روی همه backendها نیاز دارد. تغییر trust یا refresh ممکن است اتصال‌های زنده را قطع کند. برای QM خارجی فاقد Web bridge، ثبت ساده کافی نیست. تا زمان پیاده‌سازی و آزمون مسیر امنیتی سازگار با CMS موجود، از مسیر ساخت QM جدید یا بازنویسی App استفاده نکنید. راهنمای `EXISTING-SITE-WEB-MONITORING-FA.md` محدودیت‌ها را شرح می‌دهد.

## QM جدید

برای کلاستر مدیریت‌شده از `bin/bulk-managed-lifecycle.sh` و قراردادهای `BULK-MANAGED-LIFECYCLE.md` استفاده کنید. در درخواست هر QM، روش `os_password` را برای Application، کانال مستقل Web با mTLS و تنظیمات monitoring را تعیین کنید. قبل از اجرا پورت‌های آزاد، CA، Vault و DNS را بررسی کنید. راهنمای فارسی `INSTALL-TO-OPERATIONS-FA.md` مسیر نصب و ساخت را توضیح می‌دهد.

در هر دو مسیر، تأیید واقعی شامل مشاهده صف در Web، متریک‌های Active و آزمون failover در پنجره مجاز است. هنگام خطا journal و state را حفظ کنید. اجرای classifier هیچ تغییر راه دور انجام نمی‌دهد.
