# Btalk Watch for Windows

Unofficial Windows tray app for the Zeblaze Btalk 3 Plus smartwatch.
Not affiliated with Zeblaze.

تطبيق غير رسمي يعرض إشعارات Windows على ساعة Btalk 3 Plus، ويتحكم بالحاسوب من أزرارها.

## Features / المزايا
- Windows notifications on the watch (Arabic works) / إشعارات الحاسوب على الساعة
- Camera button: next slide or play/pause / زر التصوير يقلب الشرائح أو يشغّل الوسائط
- Music buttons (not tested yet) / أزرار الموسيقى (لم تُجرَّب بعد)
- Start with Windows / التشغيل التلقائي

## Install / التثبيت
    pip install -r requirements.txt
    python watch_notify.py     (first time: link the watch / أول مرة لربط الساعة)
    pythonw watch_app.pyw

**Warning / تنبيه:** linking the watch to the PC may remove its link with the
phone app. / ربط الساعة بالحاسوب قد يلغي ربطها بتطبيق الهاتف.

## Credits and license / المصدر والرخصة
The watch protocol comes from [Gadgetbridge](https://codeberg.org/Freeyourgadget/Gadgetbridge)
FitCloud (AK102) support, Copyright (C) 2026 Vladimir Tasic.
This project is released under AGPL-3.0.
Built with help from Claude (Anthropic).
