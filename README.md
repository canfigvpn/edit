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

## مدل‌های همراه APK

- مدل‌های Real-ESRGAN، Real-CUGAN و شیدرهای Anime4K داخل APK باقی می‌مانند.
- فقط پنج مدل RIFE زیر به‌صورت پیش‌فرض بسته‌بندی می‌شوند: `rife-v4`، `rife-v4.25`، `rife-v4.25-lite`، `rife-v4.26` و `rife-v4.6`.
- سایر مدل‌های RIFE همچنان از طریق فایل ZIP و بخش مدیریت مدل‌ها قابل واردکردن هستند.
- وزن باینری سه مدل `realesr-animevideov3-x2/x3/x4` یکسان است؛ APK فقط یک نسخه نگه می‌دارد و برنامه هنگام استخراج، نام‌های موردنیاز را در حافظه خصوصی ایجاد می‌کند.

## نسخه‌های ثابت وابستگی‌های ساخت

- Video2X: `7db9c18d6278bbad9c3eda0e4e4ae210f9a688eb`
- ncnn: `a6d3ef5a0bb59fb496c553c3ef54d141642b4fc5`
- Vulkan-Headers: `27673755cc88467e5d201001df7152475275a97f`
- FFmpeg: `7.1`، glslang: `14.3.0`، libplacebo: `v7.349.0`، spdlog: `v1.15.0`
- x264 از Commit ثابت تعریف‌شده در `scripts/config.sh` دریافت می‌شود. زیرماژول‌های Video2X نیز از Commitهای ثبت‌شده در مخزن بالادستی دریافت می‌شوند.

## سازگاری
- Android 8.0 یا بالاتر
- معماری arm64-v8a
- Vulkan 1.1 یا بالاتر برای موتور ncnn
- عملکرد و پایداری به GPU، درایور Vulkan، حافظه و دمای دستگاه وابسته است.

## مجوز و انتساب
سورس برنامه از [peanutandwine/video2x-android](https://github.com/peanutandwine/video2x-android) در commit پین‌شده استفاده می‌کند. پروژه بالادستی تحت **AGPL-3.0** منتشر شده است؛ مجوز و اعلان‌های حقوقی آن در پوشه submodule حفظ می‌شود. این مخزن یک build wrapper است و مالک کد بالادستی یا مدل‌های شخص ثالث نیست.

Real-ESRGAN: [xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN)  
ncnn: [Tencent/ncnn](https://github.com/Tencent/ncnn)
