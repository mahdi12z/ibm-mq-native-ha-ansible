# نصب، ساخت QM و بهره‌برداری آفلاین

## انتخاب مسیر

۱. محیط کاملاً تازه از چهار VM خالی، طبق [INSTALLATION](INSTALLATION.md) نصب می‌شود. ۲. محیط دارای MQ باید طبق [راهنمای محیط موجود](EXISTING-SITE-WEB-MONITORING-FA.md) بررسی شود. نصب clean روی محیط موجود اجرا نشود. ۳. برای افزودن QM جدید به کلاستر مدیریت‌شده از lifecycle یکپارچه استفاده کنید.

پروفایل فعلی سه نود MQ، یک NGINX و Native HA با مسیرهای قابل تنظیم Inventory است. نسخه و محدودیت‌های پشتیبانی در [Inventory](INVENTORY.md) و [Validation](VALIDATION.md) آمده‌اند. معماری متفاوت به بررسی نیاز دارد.

## آماده‌سازی نصب تازه

از [AIRGAP](AIRGAP.md) رسانه IBM با مجوز معتبر، بسته‌های سیستم‌عامل، wheelhouse و checksumهای تأییدشده را به کنترلر منتقل کنید. هیچ نصب آنلاین روی VM لازم نیست. مسیرهای واقعی را در فایل‌های خصوصی بنویسید. کلید و Vault در Git قرار نگیرند.

```bash
umask 077
read -r -p 'New absolute private environment directory: ' ENV_DIR
[[ "$ENV_DIR" == /* && ! -e "$ENV_DIR" ]] || { echo 'STOP: invalid directory'; exit 1; }
install -d -m 0700 "$ENV_DIR"
export ENV_DIR INV="$ENV_DIR/inventory" CFG="$ENV_DIR/deployment.yml"
cp -a inventories/example "$INV"
install -m 0600 deployment.example.yml "$CFG"
install -m 0600 security.example.yml "$ENV_DIR/security-inputs.yml"
${EDITOR:-vi} "$INV/hosts.yml"
${EDITOR:-vi} "$INV/group_vars/all/site.yml"
${EDITOR:-vi} "$ENV_DIR/security-inputs.yml"
${EDITOR:-vi} "$CFG"
```

آدرس، DNS، مسیر نصب و داده، پورت‌ها، نسخه و hash رسانه و مسیر بسته‌های آفلاین را طبق محیط وارد کنید. فایل‌های YAML مقادیر واقعی می‌خواهند و متغیر shell را خودکار بسط نمی‌دهند. `release_state_dir` باید مسیر تازه خارج از Git باشد. در نصب تازه، مطابق فرایند مجاز پروژه، PKI آزمایشگاه و Vault تازه تهیه می‌شوند. برای استفاده از CA موجود راهنمای محیط موجود را دنبال کنید.

```bash
source .venv/bin/activate
python bin/check_contract.py "$INV"
python bin/security_plan.py "$INV" "$ENV_DIR/security-inputs.yml"
python bin/init-vault.py "$INV" "$ENV_DIR/security-inputs.yml" "$ENV_DIR/mqweb.vault.yml"
ansible-vault view "$ENV_DIR/mqweb.vault.yml" >/dev/null
bin/run validate "$INV"
bin/run audit "$INV" --ask-pass --ask-become-pass
```

خروجی audit همه میزبان‌ها باید clean باشد. پنج تأیید لازم در deployment.yml در [INSTALLATION](INSTALLATION.md) توضیح داده شده‌اند. فقط پس از بررسی لایسنس، PKI، OAM و مجوز تغییر آن‌ها را فعال کنید. فرمان زیر نصب واقعی روی میزبان‌ها را شروع می‌کند.

```bash
bin/run deploy "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run verify "$INV" --ask-pass --ask-become-pass
bin/run web "$INV" "$CFG" --ask-pass --ask-become-pass
bin/run security "$INV" "$CFG" --ask-pass --ask-become-pass
```

نصب پایه از تنظیمات امنیتی الگوی deployment استفاده می‌کند. برای تغییر مدل App به password از روی یک App فعال mTLS به صورت خودکار استفاده نکنید. برای نصب جدید که هدف آن password است، قرارداد App را پیش از ساخت QM در مسیر managed bulk انتخاب کنید. مسیر نصب پایه ممکن است QM اولیه را با الگوی امنیتی خودش ایجاد کند.

## ساخت تعداد بیشتری QM با Password و Web mTLS

پیش‌نیاز کلاستر سالم و Inventory کامل و CAهای تأییدشده، حساب محدود OS با رمز هماهنگ و monitoring و federation موجود است. تنظیمات سراسری امنیت باید برای password سازگار باشند. از [راهنمای lifecycle](BULK-MANAGED-LIFECYCLE.md) و [راهنمای آفلاین فارسی](OPERATIONS-OFFLINE-LIFECYCLE.md) برای ساخت فایل‌های خصوصی و انتخاب پورت استفاده کنید.

```bash
read -r -p 'Original authoritative inventory directory: ' INV_BASE
read -r -p 'Private approved bulk manifest: ' BULK
read -r -p 'Private lifecycle policy: ' POLICY
export INV_BASE BULK POLICY
bash bin/bulk-qm.sh plan "$INV_BASE" "$BULK"
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" --plan
```

برای هر QM در درخواست App، `authentication: os_password`، هویت و مجوز صف‌ها و CA pinها را مشخص کنید. در policy نام کانال مستقل Web، CAها، Vault، پورت roster و تنظیمات Prometheus را مشخص کنید. `client_csrs` در حالت فقط password خالی است. اگر App از نوع mTLS است CSRهای مجاز لازم‌اند. برای مجوزها و گزینه‌های دقیق به راهنمای lifecycle مراجعه کنید.

پس از بررسی plan و تأیید تغییر و TLS refresh:

```bash
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" \
  --ask-pass --ask-become-pass
```

این مسیر به ترتیب ساخت HA، monitoring، App، roster/federation و Web را اجرا می‌کند. ساخت معمولی QM به‌تنهایی این مراحل را فعال نمی‌کند. Inventory نهایی را پس از بررسی به مرجع تبدیل کنید و state اولیه را نگه دارید. برای Grafana، datasource و dashboardهای موجود باید با labelهای جدید سازگار باشند.

## پذیرش و بازیابی

در MQ Console هر QM را باز کنید و صف‌ها را ببینید. در Prometheus متریک‌های Active و سلامت discovery و در Grafana داده واقعی را بررسی کنید. تنظیمات App در MQSC و OAM قابل بررسی است؛ موفقیت اتصال واقعی تنها با تست مجاز کلاینت اثبات می‌شود. failover فقط در پنجره مصوب و برای یک QM طبق [FAILOVER](FAILOVER.md) انجام شود.

هنگام خطا state، Vault و journal را نگه دارید. دستور resume یا lifecycle را فقط با همان ورودی‌ها و پس از بررسی مرحله شکست تکرار کنید. TLS refresh ممکن است اتصال‌ها را قطع کند. [RECOVERY](RECOVERY.md) و [EXISTING-QM-WEB](EXISTING-QM-WEB.md) محدوده بازیابی را توضیح می‌دهند. هیچ حذف خودکار QM یا بازگردانی کامل داده انجام ندهید.
