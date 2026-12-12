# AI Video Enhancer — Offline Android

اپلیکیشن اندرویدی ارتقای ویدئو با پردازش کاملاً محلی و مدل واقعی **Real-ESRGAN (ncnn/Vulkan)**.

## سورس اصلی
کد کامل برنامه در پوشه `video2x-android/` به‌صورت Git submodule قرار می‌گیرد و به نسخه مشخصی از پروژه متن‌باز Video2X for Android متصل است. برای دریافت کامل سورس:

```bash
git clone --recurse-submodules https://github.com/canfigvpn/edit.git
```

یا پس از clone:
```bash
git submodule update --init --recursive
```

## ساخت APK از طریق GitHub Actions
1. وارد تب **Actions** همین مخزن شو.
2. گردش‌کار **Build Offline Android APK** را انتخاب کن.
3. روی **Run workflow** بزن.
4. بعد از موفقیت، از بخش Artifacts فایل `AI-Video-Enhancer-APK` را دانلود کن.

با هر push به شاخه `main` نیز ساخت خودکار اجرا می‌شود. ساخت شامل کامپایل وابستگی‌های native، دریافت مدل‌ها، بسته‌بندی مدل‌ها داخل APK و ساخت نسخه Release است. دانلود وابستگی‌ها فقط در زمان Build لازم است؛ پردازش ویدئو پس از نصب آفلاین انجام می‌شود.

## قابلیت‌های موتور
- Real-ESRGAN با ncnn/Vulkan برای Super Resolution واقعی ویدئو
- Anime4K، Real-CUGAN و RIFE نیز در سورس بالادستی پشتیبانی می‌شوند
- پردازش ویدئو با FFmpeg و MediaCodec
- مدل‌ها در APK قرار می‌گیرند و برای پردازش به اینترنت نیاز نیست
- خروجی MP4 و حفظ/کپی مستقیم صدا و زیرنویس در مسیرهای پشتیبانی‌شده

## سازگاری
- Android 8.0 یا بالاتر
- معماری arm64-v8a
- Vulkan 1.1 یا بالاتر برای موتور ncnn
- عملکرد و پایداری به GPU، درایور Vulkan، حافظه و دمای دستگاه وابسته است.

## مجوز و انتساب
سورس برنامه از [peanutandwine/video2x-android](https://github.com/peanutandwine/video2x-android) در commit پین‌شده استفاده می‌کند. پروژه بالادستی تحت **AGPL-3.0** منتشر شده است؛ مجوز و اعلان‌های حقوقی آن در پوشه submodule حفظ می‌شود. این مخزن یک build wrapper است و مالک کد بالادستی یا مدل‌های شخص ثالث نیست.

Real-ESRGAN: [xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN)  
ncnn: [Tencent/ncnn](https://github.com/Tencent/ncnn)
