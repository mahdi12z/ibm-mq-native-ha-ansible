# راهنمای آفلاین مدیریت Queue Manager

این راهنما برای مسیر مدیریت‌شده سه‌نودی Native HA است. همه فرمان‌ها روی کنترلر Ansible اجرا می‌شوند. مقادیر محیط را از Inventory و فایل‌های خصوصی همان محیط بگیرید. فایل‌های CA، کلید، Vault، رمز، Inventory واقعی و خروجی‌های خصوصی را وارد Git نکنید.

## وضعیت و انتخاب مسیر

| وضعیت | مسیر |
|---|---|
| QM جدید در کلاستر مدیریت‌شده | `bin/bulk-managed-lifecycle.sh` با سیاست صریح App، Monitoring، Federation و Web |
| QM ساخته‌شده توسط همین پروژه، App هنوز آماده نیست | راهنمای `OS-APPLICATION-PASSWORDS.md` و `EXISTING-QM-WEB.md`؛ حفظ state اصلی |
| App آماده و QM سازگار با قرارداد مدیریت‌شده | `bin/enroll-managed-existing-web.sh` یا batch ثبت Web |
| QM خارجی با TLS و سیاست ناشناخته | ابتدا audit؛ مهاجرت جداگانه با بررسی امنیت. ثبت خودکار برای هر پیکربندی تضمین نشده است |

FARA در تاریخچه با مسیر اولیه و با امنیت و Web موجود کار می‌کرد. MAHDI و TESTQM قبلاً فقط بخش ساخت و HA را داشتند و App و Web جداگانه تکمیل شدند. تفاوت مشاهده‌شده مربوط به وضعیت اولیه و مسیر اجراست. علت قطعی هر تفاوت باید از checkpoint و تنظیمات همان زمان استخراج شود.

## آماده‌سازی آفلاین

* از کنترلر متصل مجاز، آرشیو سورس یا Git bundle و digest معتبر را منتقل کنید. نسخه کد و فایل‌های مستندات باید یکسان باشند.
* مطابق [AIRGAP](AIRGAP.md) وابستگی‌های Python، بسته‌های DEB، رسانه مجاز IBM و ابزارهای سیستم را از منابع تأییدشده تهیه و checksum را بررسی کنید. بسته‌های باینری در Git قرار نمی‌گیرند.
* SSH host keyها، DNS هر سه نود، پورت‌های آزاد، ظرفیت دیسک و مجوز تغییر را بررسی کنید. CAهای موجود را با pin معتبر مستقل نگه دارید.
* برای Password از حساب OS محدود و رمز Vault استفاده کنید. برای mTLS درخواست CSR کلاینت لازم است. Web همیشه کانال مستقل با mTLS دارد. تنظیمات سراسری CONNAUTH و CHLAUTH را برای دور زدن خطا تغییر ندهید.

نصب Python روی کنترلر آفلاین، پس از انتقال wheelhouse تأییدشده

```bash
umask 077
read -r -p 'Absolute wheelhouse directory: ' WHEELHOUSE
(cd "$WHEELHOUSE" && sha256sum -c SHA256SUMS) || exit 1
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --no-index --find-links "$WHEELHOUSE" -r requirements.txt
python -m unittest discover -s tests -p 'test*managed*lifecycle*.py' -v
```

برای نصب اولیه از راهنمای [INSTALLATION](INSTALLATION.md) استفاده کنید. روی محیط موجود نصب پاک اجرا نکنید.

## ساخت QM جدید با همه مراحل

در ریشه ریپو، مسیرهای خصوصی مطلق را وارد کنید. Inventory باید همه QMهای فعلی و متغیرهای `group_vars/all/site.yml` را داشته باشد.

```bash
source .venv/bin/activate
umask 077
read -r -p 'Authoritative inventory directory: ' INV_BASE
read -r -p 'Private working parent directory: ' PRIVATE_ROOT
export INV_BASE PRIVATE_ROOT
export BULK="$(mktemp "$PRIVATE_ROOT/bulk-XXXXXXXX.yml")"
export POLICY="$(mktemp "$PRIVATE_ROOT/lifecycle-XXXXXXXX.yml")"
cp bulk-qm.example.yml "$BULK"
cp bulk-managed-lifecycle.example.yml "$POLICY"
chmod 600 "$BULK" "$POLICY"
```

در ویرایشگر محلی فایل‌ها را تنظیم کنید. مسیرها باید مطلق، canonical و خارج از checkout باشند. برای `state_dir` و `work_dir` دو دایرکتوری جدا با مالکیت کاربر کنترلر و مجوز 0700 بسازید. state اولیه خالی باشد. از همان فایل‌ها در ادامه و retry استفاده کنید.

در فایل bulk، نام QMهای جدید، پورت‌های موجود تمام QMها، pool پورت‌ها، ظرفیت واقعی، پورت discovery، پورت‌های رزروشده و pin CA replication را وارد کنید. پورت roster سیاست را در `additional_reserved_ports` رزرو کنید. در بخش `integrations`، مسیر خصوصی `monitoring_config` و نگاشت `applications` از نام هر QM جدید به فایل درخواست App را قرار دهید. الگوهای App و Monitoring در `add-qm-application.example.yml` و [MONITORING](MONITORING.md) هستند.

در درخواست هر App، `authentication: os_password` یا `authentication: mtls` را صریح انتخاب کنید. در حالت password، حساب OS از قبل روی همه نودها با گروه محدود و رمز هماهنگ آماده باشد و `reuse_existing_users` فقط شامل حساب‌های مجاز باشد. تنظیم مؤثر ChlauthEarlyAdopt و IDPWOS/ADOPTCTX را بررسی کنید. راهنمای [OS passwords](OS-APPLICATION-PASSWORDS.md) روش Vault را توضیح می‌دهد. برای mTLS، CSRهای تأییدشده را در مسیر خصوصی آماده کنید. pinهای App باید با CAهای موجود تطابق داشته باشند.

در policy مسیر CA موجود، Vault رمزگذاری‌شده Web، تنظیمات Prometheus و roster، روزهای اعتبار، نام کانال Web جدا از App برای هر QM و در حالت mTLS مسیر CSRها را وارد کنید. `client_csrs` برای password خالی است. تنظیمات Prometheus و federation و datasource موجود Grafana پیش‌نیاز این مسیر هستند. هیچ CA جدیدی ایجاد نمی‌شود. تغییرات DNS و firewall خارج از این مسیر هستند.

پس از بررسی ظرفیت، مجوزها و پنجره نگهداری، گزینه‌های تأیید لازم در فایل‌های خصوصی را true کنید. TLS refresh ممکن است اتصال‌های QM انتخاب‌شده را موقتاً قطع کند. تأیید HTTP federation فقط برای شبکه مورد اعتماد مجاز است. `--plan` این قرارداد و CA را بررسی می‌کند و روی VM تغییری نمی‌دهد.

```bash
bash bin/bulk-qm.sh plan "$INV_BASE" "$BULK" > "$PRIVATE_ROOT/bulk-plan-review.json"
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" --plan
```

فقط پس از موفقیت هر دو فرمان و بررسی plan اجرا کنید.

```bash
bash bin/bulk-managed-lifecycle.sh "$INV_BASE" "$BULK" "$POLICY" \
  --ask-pass --ask-become-pass
```

این مسیر ساخت، HA، Monitoring، App، roster/federation و Web را به ترتیب اجرا می‌کند. نام‌ها از manifest می‌آیند. مراحل انتخابی و هویت‌ها باید صریح باشند. inventory نهایی در state خصوصی ایجاد می‌شود؛ پس از پذیرش آن را طبق فرایند تغییرات خود به Inventory مرجع ارتقا دهید. inventory اولیه بازنویسی نمی‌شود.

## بررسی پس از اجرا

مسیر state را از manifest بخوانید و برای مراحل بعد استفاده کنید.

```bash
export STATE="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["BULK"]))["state_dir"])')"
export CURRENT="$STATE/final-inventory"
ansible-inventory -i "$CURRENT/hosts.yml" --graph
```

در Web Console، QM جدید و قبلی را ببینید و Queues را باز کنید. در Prometheus هدف‌های discovery، roster و متریک Active هر QM را بررسی کنید و داشبورد Grafana را با انتخاب QM ببینید. این بررسی‌ها جای آزمون اتصال واقعی App یا failover را نمی‌گیرند. اگر کاربر آزمون ارسال پیام را نمی‌خواهد، آن را اجرا نکنید و نتیجه را فقط در حد پیکربندی ثبت کنید.

برای Web ثبت‌شده، مسیر WORK همان دایرکتوری اختصاصی QM زیر work_dir سیاست است.

```bash
read -r -p 'Selected QM name: ' QM
export WORK="$(python -c 'import os,yaml; print(yaml.safe_load(open(os.environ["POLICY"]))["work_dir"])')/$QM"
bash bin/existing-qm-web.sh verify "$CURRENT" "$WORK/existing.yml" \
  --ask-pass --ask-become-pass
```

## خطا، ادامه و برگشت

در خطا state، journal، CA و فایل‌های خصوصی را حفظ کنید. وضعیت Active و سلامت سه عضو را بررسی کنید. اجرای مجدد با همان ورودی‌ها فقط پس از بررسی مرحله متوقف‌شده مجاز است. اگر security refresh نیمه‌تمام باشد، راهنمای بازیابی [EXISTING-QM-WEB](EXISTING-QM-WEB.md) را دنبال کنید. journal را برای دور زدن guard پاک نکنید.

Rollback ثبت Web فقط تعریف متعلق به همان عملیات را حذف می‌کند و همه تغییرات TLS/OAM را برنمی‌گرداند. برای تغییرات امنیتی برنامه بازیابی جداگانه لازم است. QM، CA یا کل registry مشترک را حذف نکنید. Failover تنها در پنجره مجاز و طبق [FAILOVER](FAILOVER.md) انجام شود.

## حدود شواهد

نام QM، IP، DNS، پورت و مسیر محیط باید از ورودی‌ها بیایند. برخی پیش‌فرض‌ها و قراردادهای فنی مانند تعداد سه نود، aliasهای CMS، الگوی کانال و پروفایل IBM MQ همچنان ثابت‌اند. سازگاری محیط متفاوت به بررسی نیاز دارد. آزمون محلی کد اثبات اجرای واقعی روی محیط جدید نیست.
