# محیط موجود، حفظ Application و اضافه کردن Web و Monitoring

## دامنه

QM و Application موجود را حفظ کنید. هیچ تغییر رمز، کانال App، SSLKEYR، CONNAUTH، CHLAUTH مربوط به App، صف یا replication انجام ندهید. افزودن Web می‌تواند به CMS اعتماد Remote Admin، کانال مستقل، OAM و TLS refresh نیاز داشته باشد. این تغییرات روی QM منتخب اثر دارند و refresh ممکن است اتصال‌های آن را قطع کند.

اگر CA «همان» به معنی استفاده مجدد CAهای قبلی در همه QMهاست، قرارداد فعلی پشتیبانی می‌کند. اگر یک کلید CA برای تمام نقش‌های replication، application و remote admin دارید، پیش‌بررسی فعلی آن را رد می‌کند. دامنه اعتماد را بدون بررسی امنیتی تغییر ندهید.

## پیدا کردن CA موجود

روی کنترلر، فقط مسیرهای مجاز PKI را جستجو کنید. کلید خصوصی باید PEM بدون رمز، متعلق به کاربر اجراکننده و با مجوز 0600 باشد. برای HSM یا کلید رمزدار به مسیر امضای سازمانی نیاز است. اثرانگشت‌ها باید از رکورد مستقل و تأییدشده PKI دریافت شوند.

فایل JSON خصوصی اثرانگشت‌ها باید دقیقاً چهار کلید `replication`، `application_server`، `application_client` و `remote_admin` داشته باشد. مقدار هر کدام SHA256 گواهی در قالب DER به صورت ۶۴ رقم hex کوچک است. صرف پیدا کردن فایل به معنی تأیید CA نیست.

```bash
source .venv/bin/activate
umask 077
read -r -p 'Private PKI search directory (absolute): ' PKI_ROOT
read -r -p 'Approved pins JSON (absolute): ' APPROVED_PINS
read -r -p 'Private output parent directory (0700): ' PRIVATE_ROOT
export CA_CONFIG="$PRIVATE_ROOT/existing-ca.yml"
python bin/discover-existing-ca.py \
  --search-dir "$PKI_ROOT" \
  --approved-pins "$APPROVED_PINS" --output "$CA_CONFIG"
python bin/check-existing-ca.py --config "$CA_CONFIG"
```

برای چند مسیر مجاز، `--search-dir` را تکرار کنید. اسکریپت فایل‌های PEM با پسوند crt، cer، pem و key را بررسی می‌کند. symlink را دنبال نمی‌کند، انتخاب مبهم را رد می‌کند، CA جدید نمی‌سازد و خروجی موجود را بازنویسی نمی‌کند. اگر فایل‌ها قالب دیگری دارند یا چند نسخه یکسان پیدا شد، مسیرهای دقیق را طبق [EXISTING-CA-REUSE](EXISTING-CA-REUSE.md) دستی تعیین کنید. محتویات کلید را چاپ نکنید.

## بررسی فقط خواندنی

```bash
read -r -p 'Current complete inventory directory: ' INV
export AUDIT_DIR="$(mktemp -d "$PRIVATE_ROOT/audit-XXXXXXXX")"
ansible-playbook -i "$INV/hosts.yml" inspect-existing-qms.yml \
  -e "mq_audit_report_path=$AUDIT_DIR/report.json" --ask-pass --ask-become-pass
```

در اجرای دوم، نام واقعی کانال‌های App و Web هر QM را با `mq_audit_expectations` طبق [EXISTING-QM-OBSERVATION](EXISTING-QM-OBSERVATION.md) ارائه کنید. گزارش خصوصی است. وضعیت HA، Active هر QM، همگام بودن replicaها، ظرفیت و پورت‌ها را بررسی کنید. مشاهده کانال به معنی اثبات اتصال نیست.

## انتخاب مسیر

* QM ساخته‌شده توسط همین پروژه با state اصلی و App تأییدشده، از مسیر managed Web در [EXISTING-QM-WEB](EXISTING-QM-WEB.md) استفاده می‌کند. همان state اصلی، Vault، CA و درخواست تأییدشده لازم است.
* QM خارجی با Web bridge و CMS و JKS سازگار که از قبل آماده‌اند، می‌تواند از مسیر registration-only همان راهنما استفاده کند. ابتدا پروفایل، pinها و CCDT schema را بررسی کنید.
* QM خارجی بدون Web bridge یا با ساختار CMS متفاوت، با این ابزار به صورت عمومی قابل تبدیل نیست. ساخت state جعلی یا اجرای add-QM روی آن ممنوع است. برای افزودن فقط Web باید طرح امنیتی اختصاصی با کانال mTLS مستقل، CA، OAM و JKS بررسی و پیاده‌سازی شود. App موجود را تغییر ندهید.

برای ثبت Web از قبل آماده، درخواست خصوصی `existing-qm-web.example.yml` را با نام و pinهای واقعی تکمیل کنید. پس از بررسی و تأیید صریح registration، مسیر زیر را اجرا کنید. این مسیر TLS یا App را بازپیکربندی نمی‌کند.

```bash
read -r -p 'Private approved Web request: ' WEB_REQUEST
bash bin/existing-qm-web.sh plan "$INV" "$WEB_REQUEST"
bash bin/existing-qm-web.sh apply "$INV" "$WEB_REQUEST" --ask-pass --ask-become-pass
bash bin/existing-qm-web.sh verify "$INV" "$WEB_REQUEST" --ask-pass --ask-become-pass
```

در محیط مدیریت‌شده، TLS refresh نیازمند پنجره نگهداری است. هنگام خطا journal را حذف نکنید. rollback ثبت فقط تعریف متعلق به همان عملیات را برمی‌گرداند و جای بازیابی TLS/OAM را نمی‌گیرد.

## Monitoring

اگر سرویس مانیتورینگ از قبل وجود دارد، ابتدا فایل تنظیمات و پورت‌ها و مجوزهای مؤثر آن را ثبت کنید. فایل خصوصی از `monitoring.example.yml` بسازید و `monitoring_ports` را برای همه QMهای Inventory با پورت‌های واقعی پر کنید. مسیر بسته آفلاین، cluster label، discovery و سیاست شبکه را با محیط تطبیق دهید. گزینه‌های مهاجرت legacy را فعال نکنید.

```bash
read -r -p 'Private reviewed monitoring config: ' MON
ansible-playbook -i "$INV/hosts.yml" monitoring.yml -e "@$MON" --syntax-check
```

پس از بررسی تغییرات و تأیید پنجره اجرا، فرمان نصب و verify در [MONITORING](MONITORING.md) آمده است. این نصب ممکن است OAM و تنظیمات monitoring روی Active را تغییر دهد. اگر مانیتورینگ خارجی موجود است ابتدا اثر تغییر و مالکیت سرویس را بررسی کنید. از روی پورت باز به تنهایی نتیجه نگیرید.

در Prometheus، scrape و federation و roster را با inventory کامل تطبیق دهید. در Grafana، QMهای قبلی و جدید را بررسی کنید. اگر dashboard دیده می‌شود ولی متریک ندارد، target، label، discovery و نقش Active را بررسی کنید. هیچ تغییر firewall خودکار انجام نمی‌شود.

## ریسک‌های محیط دوم

* تفاوت مسیر نصب، نسخه MQ، نام Native HA instance و Installation mqweb
* دسترسی DNS و SAN، اعتبار CA، key match، trust domain و مجوز امضا
* اتصال TCP به listener، پورت replication و discovery و exporter
* JKS و CMS، aliasها، مالکیت و دسترسی و رمزهای Vault
* CHLAUTH/CONNAUTH و OAM موجود، هویت گروه OS و محدودیت مجوز Web
* TLS refresh و اتصال‌های زنده، ظرفیت دیسک و I/O و quorum
* exporter یا Prometheus موجود و احتمال تداخل سرویس‌ها و labelها
* اختلاف موجودی Inventory با واقعیت، هم‌زمانی چند کنترلر و state ناقص
* دسترسی مرورگر از NGINX و نمایش واقعی صف‌ها در هر backend

تغییر Active را فقط در پنجره مصوب و روی یک QM انجام دهید. سایر QMها را متوقف نکنید. پس از آن Web و متریک را بررسی کنید. تا زمان آزمون عملی، failover را تأییدشده ثبت نکنید.
