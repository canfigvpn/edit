#!/usr/bin/env python3
"""Apply deterministic APK-size optimizations to the pinned upstream submodule."""
from pathlib import Path
import sys

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()


def replace_once(path: Path, old: str, new: str, marker: str) -> None:
    text = path.read_text(encoding="utf-8")
    if marker in text:
        print(f"[optimize] already patched: {path.relative_to(ROOT)}")
        return
    count = text.count(old)
    if count != 1:
        raise SystemExit(
            f"[optimize] refusing unsafe patch in {path}: "
            f"expected one anchor, found {count}"
        )
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[optimize] patched: {path.relative_to(ROOT)}")


# Pin mutable source clones to reviewed immutable commits/tags.
fetch = ROOT / "scripts/fetch_sources.sh"
clone_old = '''  if [ -n "$ref" ]; then
    git clone --depth 1 --branch "$ref" "$url" "$name"
  else
    git clone --depth 1 "$url" "$name"
  fi
'''
clone_new = '''  if [ -n "$ref" ] && [[ "$ref" =~ ^[0-9a-fA-F]{40}$ ]]; then
    git init "$name"
    git -C "$name" remote add origin "$url"
    git -C "$name" fetch --depth 1 origin "$ref"
    git -C "$name" checkout --detach FETCH_HEAD
  elif [ -n "$ref" ]; then
    git clone --depth 1 --branch "$ref" "$url" "$name"
  else
    git clone --depth 1 "$url" "$name"
  fi
'''
replace_once(fetch, clone_old, clone_new, 'git fetch --depth 1 origin "$ref"')

video_old = '''if [ ! -d video2x ]; then
  log "clone video2x (含 submodule) ..."
  git clone --depth 1 --recurse-submodules --shallow-submodules \\
    https://github.com/k4yt3x/video2x.git video2x
fi
'''
video_new = '''if [ ! -d video2x ]; then
  : "${VIDEO2X_COMMIT:?VIDEO2X_COMMIT must be set to an immutable 40-character commit}"
  [[ "$VIDEO2X_COMMIT" =~ ^[0-9a-fA-F]{40}$ ]] || die "VIDEO2X_COMMIT is not a full commit SHA"
  log "clone pinned video2x $VIDEO2X_COMMIT (含 pinned submodules) ..."
  git init video2x
  git -C video2x remote add origin https://github.com/k4yt3x/video2x.git
  git -C video2x fetch --depth 1 origin "$VIDEO2X_COMMIT"
  git -C video2x checkout --detach FETCH_HEAD
  git -C video2x submodule sync --recursive
  git -C video2x submodule update --init --recursive --depth 1
fi
'''
replace_once(fetch, video_old, video_new, 'clone pinned video2x')

replace_once(
    fetch,
    'clone vulkan-headers https://github.com/KhronosGroup/Vulkan-Headers.git ""  # 提供 registry/vk.xml',
    'clone vulkan-headers https://github.com/KhronosGroup/Vulkan-Headers.git "$VULKAN_HEADERS_COMMIT"  # pinned commit; 提供 registry/vk.xml',
    'VULKAN_HEADERS_COMMIT"  # pinned commit',
)
replace_once(
    fetch,
    'clone ncnn      https://github.com/Tencent/ncnn.git          ""',
    'clone ncnn      https://github.com/Tencent/ncnn.git          "$NCNN_COMMIT"',
    'ncnn.git          "$NCNN_COMMIT"',
)
replace_once(
    fetch,
    'clone x264      https://code.videolan.org/videolan/x264.git  ""',
    'clone x264      https://code.videolan.org/videolan/x264.git  "$X264_COMMIT"',
    'x264.git  "$X264_COMMIT"',
)

# Copy the model tree once, retaining only the five built-in RIFE v4 models.
build = ROOT / "scripts/build_video2x.sh"
models_old = '''# 资源（RealESRGAN / RealCUGAN / Anime4K 着色器）→ 供 app 打包进 assets
mkdir -p "$PREFIX/res"
if [ -d "$WORK_DIR/video2x/models" ]; then
  cp -r "$WORK_DIR/video2x/models/." "$PREFIX/res/"
fi
# RIFE 模型位于其子模块内
for d in "$WORK_DIR"/video2x/third_party/librife_ncnn_vulkan/models; do
  [ -d "$d" ] && cp -r "$d" "$PREFIX/res/rife" 2>/dev/null || true
done
'''
models_new = '''# Bundle RealESRGAN / RealCUGAN / Anime4K and only the five selected RIFE v4 models.
# Remove old output first so incremental builds cannot retain duplicate/stale assets.
rm -rf "$PREFIX/res"
mkdir -p "$PREFIX/res"
MODEL_SOURCE="$WORK_DIR/video2x/models"
[ -d "$MODEL_SOURCE" ] || die "Model directory missing: $MODEL_SOURCE"
cp -a "$MODEL_SOURCE/." "$PREFIX/res/"

RIFE_ROOT="$PREFIX/res/rife"
[ -d "$RIFE_ROOT" ] || die "RIFE model directory missing: $RIFE_ROOT"
for model in rife-v4.25-lite rife-v4.6; do
  [ -s "$RIFE_ROOT/$model/flownet.param" ] || die "Missing required RIFE model file: $model/flownet.param"
  [ -s "$RIFE_ROOT/$model/flownet.bin" ] || die "Missing required RIFE model file: $model/flownet.bin"
done

for model_dir in "$RIFE_ROOT"/*; do
  [ -d "$model_dir" ] || continue
  case "$(basename "$model_dir")" in
    rife-v4.25-lite|rife-v4.6) ;;
    *) rm -rf "$model_dir" ;;
  esac
done

# librife_ncnn_vulkan/models duplicates the RIFE weights already present above.
# Do not copy the second tree into the APK.
rm -rf "$RIFE_ROOT/models"

log "Bundled RIFE models:"
printf '  %s\n' "$RIFE_ROOT"/*
du -sh "$PREFIX/res"
'''
replace_once(build, models_old, models_new, 'Do not copy the second tree into the APK')

# Keep one physical AnimeVideoV3 weight in the APK; materialize aliases on-device.
assets = ROOT / "app/src/main/java/com/video2x/android/ModelAssets.kt"
replace_once(
    assets,
    'private const val VERSION = "2"',
    'private const val VERSION = "3"',
    'private const val VERSION = "3"',
)
copy_old = '''            assets.open(assetPath).use { input ->
                dest.outputStream().use { output ->
                    input.copyTo(output, bufferSize = 1 shl 16)
                }
            }
'''
copy_new = '''            // These AnimeVideoV3 files have byte-identical weights.
            // Keep only x2.bin in the APK and materialize x3/x4 aliases locally.
            val sourceAssetPath = when (assetPath) {
                "$ASSET_ROOT/realesrgan/realesr-animevideov3-x3.bin",
                "$ASSET_ROOT/realesrgan/realesr-animevideov3-x4.bin" ->
                    "$ASSET_ROOT/realesrgan/realesr-animevideov3-x2.bin"
                else -> assetPath
            }
            assets.open(sourceAssetPath).use { input ->
                dest.outputStream().use { output ->
                    input.copyTo(output, bufferSize = 1 shl 16)
                }
            }
'''
replace_once(assets, copy_old, copy_new, 'val sourceAssetPath = when (assetPath)')

# Localize the remaining Android app/resource labels to Persian.
strings = ROOT / "app/src/main/res/values/strings.xml"
strings_old = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="app_name">Video2X</string>
    <string name="channel_name">视频处理</string>
    <string name="channel_desc">Video2X 视频超分 / 插帧任务</string>
</resources>
"""
strings_new = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="app_name">بهبوددهنده ویدئو</string>
    <string name="channel_name">پردازش ویدئو</string>
    <string name="channel_desc">وظیفه افزایش وضوح ویدئو و افزایش نرخ فریم</string>
</resources>
"""
replace_once(strings, strings_old, strings_new, "بهبوددهنده ویدئو")


# ---------------------------------------------------------------------------
# Three-language UI localization (original Chinese, English, Persian).
localization = r'''package com.video2x.android

import androidx.compose.material3.Text as MaterialText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.TextUnit

val LocalAppLanguage = compositionLocalOf { "zh" }

object AppLocalization {
    private val en = mapOf(
        "菜单" to "Menu", "设置" to "Settings", "视频旋转" to "Video rotation",
        "视频超分 / 插帧（基于 libvideo2x + FFmpeg + ncnn/Vulkan）" to "Video upscaling / frame interpolation (libvideo2x + FFmpeg + ncnn/Vulkan)",
        "未知" to "Unknown", "输入图片" to "Input image", "输入视频" to "Input video",
        "选择" to "Choose", "系统文件" to "System files", "去授权" to "Grant permission",
        "算法" to "Algorithm", "着色器" to "Shader", "输出倍率" to "Output scale",
        "手动宽（可选）" to "Custom width (optional)", "手动高（可选）" to "Custom height (optional)",
        "模型" to "Model", "超分倍率" to "Upscaling factor",
        "模型组合（变体 · 倍率 · 降噪）" to "Model preset (variant · scale · denoise)",
        "尚未导入补帧模型，请到右上角「设置」页导入。" to "No frame interpolation model imported. Import one from Settings.",
        "插帧倍数" to "Frame multiplier", "视频编码器" to "Video encoder",
        "码率（bit/s，0 = 自动）" to "Bitrate (bit/s, 0 = automatic)",
        "输出文件" to "Output file", "开始" to "Start", "中止" to "Cancel",
        "返回" to "Back", "补帧模型（RIFE）" to "Frame interpolation models (RIFE)",
        "尚未导入任何模型，插帧功能暂不可用。" to "No models imported. Frame interpolation is unavailable.",
        "删除" to "Delete", "导入中…" to "Importing…", "导入模型包" to "Import model package",
        "更新" to "Updates", "当前版本：" to "Current version: ", "自动检查更新" to "Check for updates automatically",
        "检查中…" to "Checking…", "检查更新" to "Check for updates", "关于" to "About",
        "版本：" to "Version: ", "模型目录：" to "Model directory: ", "输出目录：" to "Output directory: ",
        "变换（可多选组合）" to "Transform (multiple selections allowed)",
        "顺时针旋转 90°" to "Rotate clockwise 90°", "逆时针旋转 90°" to "Rotate counterclockwise 90°",
        "水平翻转" to "Flip horizontally", "垂直翻转" to "Flip vertically",
        "开始旋转" to "Start rotation", "选择视频" to "Choose video",
        "最新版本：" to "Latest version: ", "不再提示" to "Don't remind me", "跳过" to "Skip",
        "Anime4K（GLSL 着色器）" to "Anime4K (GLSL shader)",
        "Real-ESRGAN（ncnn）" to "Real-ESRGAN (ncnn)",
        "Real-CUGAN（ncnn）" to "Real-CUGAN (ncnn)", "RIFE（插帧）" to "RIFE (frame interpolation)",
        "H.264 / libx264（软编码，最稳）" to "H.264 / libx264 (software, most reliable)",
        "MPEG-4（软编码，兼容性最好）" to "MPEG-4 (software, widest compatibility)",
        "H.264 / MediaCodec（硬件编码，挑设备）" to "H.264 / MediaCodec (hardware, device-dependent)",
        "H.265 / MediaCodec（硬件编码，挑设备）" to "H.265 / MediaCodec (hardware, device-dependent)",
        "点击「更新」将打开浏览器，跳转到 GitHub Release 页面下载。" to "Choose Update to open the browser and download from GitHub Releases."
    )
    private val fa = mapOf(
        "菜单" to "منو", "设置" to "تنظیمات", "视频旋转" to "چرخش ویدئو",
        "视频超分 / 插帧（基于 libvideo2x + FFmpeg + ncnn/Vulkan）" to "افزایش وضوح ویدئو / میان‌یابی فریم",
        "未知" to "نامشخص", "输入图片" to "تصویر ورودی", "输入视频" to "ویدئوی ورودی",
        "选择" to "انتخاب", "系统文件" to "فایل‌های سیستم", "去授权" to "اعطای مجوز",
        "算法" to "الگوریتم", "着色器" to "شیدر", "输出倍率" to "ضریب خروجی",
        "手动宽（可选）" to "عرض دستی (اختیاری)", "手动高（可选）" to "ارتفاع دستی (اختیاری)",
        "模型" to "مدل", "超分倍率" to "ضریب افزایش وضوح",
        "模型组合（变体 · 倍率 · 降噪）" to "ترکیب مدل (گونه · ضریب · نویزگیری)",
        "尚未导入补帧模型，请到右上角「设置」页导入。" to "مدل میان‌یابی فریم وارد نشده؛ از بخش تنظیمات آن را وارد کنید.",
        "插帧倍数" to "ضریب میان‌یابی فریم", "视频编码器" to "کدک ویدئو",
        "码率（bit/s，0 = 自动）" to "نرخ بیت (bit/s، صفر = خودکار)",
        "输出文件" to "فایل خروجی", "开始" to "شروع", "中止" to "توقف",
        "返回" to "بازگشت", "补帧模型（RIFE）" to "مدل‌های میان‌یابی فریم (RIFE)",
        "尚未导入任何模型，插帧功能暂不可用。" to "هنوز مدلی وارد نشده و میان‌یابی فریم در دسترس نیست.",
        "删除" to "حذف", "导入中…" to "در حال وارد کردن…", "导入模型包" to "وارد کردن بسته مدل",
        "更新" to "به‌روزرسانی", "当前版本：" to "نسخه فعلی: ", "自动检查更新" to "بررسی خودکار به‌روزرسانی",
        "检查中…" to "در حال بررسی…", "检查更新" to "بررسی به‌روزرسانی", "关于" to "درباره",
        "版本：" to "نسخه: ", "模型目录：" to "مسیر مدل‌ها: ", "输出目录：" to "مسیر خروجی: ",
        "变换（可多选组合）" to "تغییر (امکان انتخاب چند مورد)",
        "顺时针旋转 90°" to "چرخش ۹۰ درجه ساعت‌گرد", "逆时针旋转 90°" to "چرخش ۹۰ درجه پادساعت‌گرد",
        "水平翻转" to "وارونگی افقی", "垂直翻转" to "وارونگی عمودی",
        "开始旋转" to "شروع چرخش", "选择视频" to "انتخاب ویدئو",
        "最新版本：" to "آخرین نسخه: ", "不再提示" to "دیگر یادآوری نکن", "跳过" to "رد کردن",
        "点击「更新」将打开浏览器，跳转到 GitHub Release 页面下载。" to "با انتخاب به‌روزرسانی، صفحه انتشار GitHub برای دانلود باز می‌شود.",
        "Anime4K（GLSL 着色器）" to "Anime4K (شیدر GLSL)",
        "Real-ESRGAN（ncnn）" to "Real-ESRGAN (ncnn)",
        "Real-CUGAN（ncnn）" to "Real-CUGAN (ncnn)", "RIFE（插帧）" to "RIFE (میان‌یابی فریم)",
        "H.264 / libx264（软编码，最稳）" to "H.264 / libx264 (نرم‌افزاری، پایدارتر)",
        "MPEG-4（软编码，兼容性最好）" to "MPEG-4 (نرم‌افزاری، سازگاری بیشتر)",
        "H.264 / MediaCodec（硬件编码，挑设备）" to "H.264 / MediaCodec (سخت‌افزاری)",
        "H.265 / MediaCodec（硬件编码，挑设备）" to "H.265 / MediaCodec (سخت‌افزاری)"
    )

    fun translate(source: String, language: String): String {
        if (language == "zh") return source
        val table = if (language == "fa") fa else en
        table[source]?.let { return it }
        val faMode = language == "fa"
        fun label(zh: String, enText: String, faText: String) = if (faMode) faText else enText
        if (source.startsWith("native 初始化失败：")) return label("", "Native initialization failed: ", "راه‌اندازی native ناموفق: ") + source.substringAfter("：")
        if (source.startsWith("本次日志：")) return label("", "Current log: ", "گزارش این اجرا: ") + source.substringAfter("：")
        if (source.startsWith("日志目录：")) return label("", "Log directory: ", "مسیر گزارش‌ها: ") + source.substringAfter("：")
        if (source.startsWith("当前版本：")) return label("", "Current version: ", "نسخه فعلی: ") + source.substringAfter("：")
        if (source.startsWith("版本：")) return label("", "Version: ", "نسخه: ") + source.substringAfter("：")
        if (source.startsWith("模型目录：")) return label("", "Model directory: ", "مسیر مدل‌ها: ") + source.substringAfter("：")
        if (source.startsWith("输出目录：")) return label("", "Output directory: ", "مسیر خروجی: ") + source.substringAfter("：")
        if (source.startsWith("已安装 ") && source.contains(" 个模型，占用 ")) {
            val p = source.removePrefix("已安装 ").split(" 个模型，占用 ")
            if (p.size == 2) return if (faMode) p[0] + " مدل نصب شده، حجم: " + p[1] else p[0] + " models installed, using " + p[1]
        }
        if (source.startsWith("已导入 ") && source.contains(" 个模型：")) {
            val p = source.removePrefix("已导入 ").split(" 个模型：")
            if (p.size == 2) return if (faMode) p[0] + " مدل وارد شد: " + p[1] else "Imported " + p[0] + " models: " + p[1]
        }
        if (source.startsWith("已删除 ")) return label("", "Deleted: ", "حذف شد: ") + source.removePrefix("已删除 ")
        if (source.startsWith("删除失败：")) return label("", "Delete failed: ", "حذف ناموفق: ") + source.substringAfter("：")
        if (source.startsWith("导入失败：")) return label("", "Import failed: ", "وارد کردن ناموفق: ") + source.substringAfter("：")
        if (source.startsWith("发现新版本 ")) return label("", "New version available: ", "نسخه جدید پیدا شد: ") + source.removePrefix("发现新版本 ")
        if (source.startsWith("检查失败：")) return label("", "Check failed: ", "بررسی ناموفق: ") + source.substringAfter("：")
        if (source.startsWith("已是最新版本")) return source.replace("已是最新版本", label("", "Already up to date", "آخرین نسخه نصب است"))
        if (source.startsWith("正在准备模型")) return label("", "Preparing models…", "در حال آماده‌سازی مدل‌ها…")
        if (source.startsWith("模型准备失败：")) return label("", "Model preparation failed: ", "آماده‌سازی مدل ناموفق: ") + source.substringAfter("：")
        if (source.startsWith("日志文件创建失败：")) return label("", "Could not create log file: ", "ساخت فایل گزارش ناموفق: ") + source.substringAfter("：")
        if (source.startsWith("处理中 ")) return source.replace("处理中 ", label("", "Processing ", "در حال پردازش ")).replace(" 帧（", label("", " frames (", " فریم ("))
        if (source == "处理中…") return label("", "Processing…", "در حال پردازش…")
        if (source == "启动中…") return label("", "Starting…", "در حال شروع…")
        if (source == "准备中…") return label("", "Preparing…", "در حال آماده‌سازی…")
        if (source == "初始化模型…") return label("", "Initializing model…", "در حال راه‌اندازی مدل…")
        if (source == "导入输入图片…") return label("", "Importing input image…", "در حال وارد کردن تصویر…")
        if (source == "导入输入视频…") return label("", "Importing input video…", "در حال وارد کردن ویدئو…")
        if (source.startsWith("完成：")) return label("", "Completed: ", "انجام شد: ") + source.substringAfter("：")
        if (source.startsWith("失败（错误码 ")) return if (faMode) source.replace("失败（错误码 ", "ناموفق (کد خطا ").replace("），详情见日志文件", ")؛ جزئیات در فایل گزارش") else source.replace("失败（错误码 ", "Failed (error ").replace("），详情见日志文件", "); see log file")
        if (source.startsWith("异常：")) return label("", "Error: ", "خطا: ") + source.substringAfter("：")
        if (source.startsWith("处理异常：")) return label("", "Processing error: ", "خطای پردازش: ") + source.substringAfter("：")
        return source
    }
}

@Composable
fun LocalizedText(
    text: String, modifier: Modifier = Modifier, color: Color = Color.Unspecified,
    fontSize: TextUnit = TextUnit.Unspecified, fontStyle: FontStyle? = null,
    fontWeight: FontWeight? = null, fontFamily: FontFamily? = null,
    letterSpacing: TextUnit = TextUnit.Unspecified, textDecoration: TextDecoration? = null,
    textAlign: TextAlign? = null, lineHeight: TextUnit = TextUnit.Unspecified,
    overflow: TextOverflow = TextOverflow.Clip, softWrap: Boolean = true,
    maxLines: Int = Int.MAX_VALUE, minLines: Int = 1,
    onTextLayout: (TextLayoutResult) -> Unit = {}, style: TextStyle = TextStyle.Default
) {
    MaterialText(
        text = AppLocalization.translate(text, LocalAppLanguage.current), modifier = modifier,
        color = color, fontSize = fontSize, fontStyle = fontStyle, fontWeight = fontWeight,
        fontFamily = fontFamily, letterSpacing = letterSpacing, textDecoration = textDecoration,
        textAlign = textAlign, lineHeight = lineHeight, overflow = overflow, softWrap = softWrap,
        maxLines = maxLines, minLines = minLines, onTextLayout = onTextLayout, style = style
    )
}
'''
(ROOT / "app/src/main/java/com/video2x/android/Localization.kt").write_text(localization, encoding="utf-8")
for ui_name in ("MainActivity.kt", "SettingsScreen.kt", "RotationScreen.kt", "UpdateDialog.kt"):
    ui_path = ROOT / "app/src/main/java/com/video2x/android" / ui_name
    ui_text = ui_path.read_text(encoding="utf-8")
    ui_text = ui_text.replace("import androidx.compose.material3.Text\n", "")
    ui_text = ui_text.replace("Text(", "LocalizedText(")
    ui_path.write_text(ui_text, encoding="utf-8")
    print("[i18n] wrapped visible text in " + ui_name)

settings_path = ROOT / "app/src/main/java/com/video2x/android/AppSettings.kt"
settings_text = settings_path.read_text(encoding="utf-8")
settings_text = settings_text.replace(
    '    private const val KEY_AUTO_CHECK_UPDATE = "auto_check_update"\n',
    '    private const val KEY_AUTO_CHECK_UPDATE = "auto_check_update"\n    private const val KEY_LANGUAGE = "app_language"\n'
)
settings_text = settings_text.replace(
    '    fun setAutoCheckUpdate(context: Context, enabled: Boolean) {\n        prefs(context).edit().putBoolean(KEY_AUTO_CHECK_UPDATE, enabled).apply()\n    }\n',
    '    fun setAutoCheckUpdate(context: Context, enabled: Boolean) {\n        prefs(context).edit().putBoolean(KEY_AUTO_CHECK_UPDATE, enabled).apply()\n    }\n\n    fun language(context: Context): String = prefs(context).getString(KEY_LANGUAGE, "zh") ?: "zh"\n\n    fun setLanguage(context: Context, language: String) {\n        if (language in setOf("zh", "en", "fa")) prefs(context).edit().putString(KEY_LANGUAGE, language).apply()\n    }\n'
)
settings_path.write_text(settings_text, encoding="utf-8")

main_path = ROOT / "app/src/main/java/com/video2x/android/MainActivity.kt"
main_text = main_path.read_text(encoding="utf-8")
main_text = main_text.replace(
    'import androidx.compose.runtime.Composable\n',
    'import androidx.compose.runtime.Composable\nimport androidx.compose.runtime.CompositionLocalProvider\n'
)
main_text = main_text.replace(
    'import androidx.compose.ui.platform.LocalContext\n',
    'import androidx.compose.ui.platform.LocalContext\nimport androidx.compose.ui.platform.LocalLayoutDirection\nimport androidx.compose.ui.unit.LayoutDirection\n'
)
main_text = main_text.replace(
    '        setContent {\n            MaterialTheme {',
    '        setContent {\n            var appLanguage by remember { mutableStateOf(AppSettings.language(this@MainActivity)) }\n            MaterialTheme {'
)
main_text = main_text.replace(
    '                        MainScreen()\n',
    '                        CompositionLocalProvider(\n                            LocalAppLanguage provides appLanguage,\n                            LocalLayoutDirection provides if (appLanguage == "fa") LayoutDirection.Rtl else LayoutDirection.Ltr,\n                        ) {\n                            MainScreen(onLanguageChange = { selected ->\n                                appLanguage = selected\n                                AppSettings.setLanguage(this@MainActivity, selected)\n                            })\n                        }\n'
)
main_text = main_text.replace(
    'private fun MainScreen(vm: MainViewModel = viewModel()) {',
    'private fun MainScreen(onLanguageChange: (String) -> Unit, vm: MainViewModel = viewModel()) {'
)
main_text = main_text.replace(
    '    var showMenu by remember { mutableStateOf(false) }\n',
    '    var showMenu by remember { mutableStateOf(false) }\n    var showLanguageMenu by remember { mutableStateOf(false) }\n'
)
toolbar_old = '''            Box {
                IconButton(onClick = { showMenu = true }) {
                    Icon(Icons.Default.MoreVert, contentDescription = "菜单")
                }
'''
toolbar_new = '''            Box {
                OutlinedButton(onClick = { showLanguageMenu = true }) {
                    LocalizedText(when (LocalAppLanguage.current) {
                        "fa" -> "فارسی"
                        "en" -> "English"
                        else -> "中文"
                    })
                }
                DropdownMenu(expanded = showLanguageMenu, onDismissRequest = { showLanguageMenu = false }) {
                    DropdownMenuItem(text = { LocalizedText("中文") }, onClick = {
                        showLanguageMenu = false
                        onLanguageChange("zh")
                    })
                    DropdownMenuItem(text = { LocalizedText("English") }, onClick = {
                        showLanguageMenu = false
                        onLanguageChange("en")
                    })
                    DropdownMenuItem(text = { LocalizedText("فارسی") }, onClick = {
                        showLanguageMenu = false
                        onLanguageChange("fa")
                    })
                }
            }
            Box {
                IconButton(onClick = { showMenu = true }) {
                    Icon(Icons.Default.MoreVert, contentDescription = "菜单")
                }
'''
if toolbar_old not in main_text:
    raise SystemExit("[i18n] toolbar anchor not found")
main_text = main_text.replace(toolbar_old, toolbar_new, 1)
main_path.write_text(main_text, encoding="utf-8")

service_path = ROOT / "app/src/main/java/com/video2x/android/ProcessingService.kt"
service_text = service_path.read_text(encoding="utf-8")
service_text = service_text.replace(
    '.setContentText(text)',
    '.setContentText(AppLocalization.translate(text, AppSettings.language(this)))'
)
service_text = service_text.replace(
    '                    getString(R.string.channel_name),',
    '                    AppLocalization.translate("视频处理", AppSettings.language(this)),'
).replace(
    ').apply { description = getString(R.string.channel_desc) }',
    ').apply { description = AppLocalization.translate("Video2X 视频超分 / 插帧任务", AppSettings.language(this@ProcessingService)) }'
)
service_path.write_text(service_text, encoding="utf-8")


# Fill in concatenated and parameterized strings, chooser titles, codec/shader
# descriptions, and every non-model portion of catalog labels.
loc_path = ROOT / "app/src/main/java/com/video2x/android/Localization.kt"
loc = loc_path.read_text(encoding="utf-8")
loc = loc.replace(
    '        "H.265 / MediaCodec（硬件编码，挑设备）" to "H.265 / MediaCodec (hardware, device-dependent)"\n    )',
    '''        "H.265 / MediaCodec（硬件编码，挑设备）" to "H.265 / MediaCodec (hardware, device-dependent)",
        "「选择」会弹出应用列表，可选相册、第三方文件管理器（如 MT 管理器）等；「系统文件」直接调用系统文档选择器。视频与图片都可以选。" to "Choose opens an app picker (Gallery or file managers); System files opens Android's document picker. Videos and images are supported.",
        "留空 = 按「输入分辨率 × 倍率」自动计算（推荐）；填写则按填写尺寸输出。" to "Leave blank to calculate from input resolution × scale (recommended); otherwise the entered dimensions are used.",
        "0 = 质量优先：libx264 走 CRF（可变码率自动缩体积）；硬件编码无 CRF，按输出分辨率给质量目标码率 + VBR 缩减体积。" to "0 = quality priority: libx264 uses CRF; hardware encoding uses a resolution-based target bitrate with VBR.",
        "图片模式：输出为 PNG（无损），不需要选择编码器与码率。支持 png / jpg / webp / bmp / tiff；GIF 等多帧格式不支持。" to "Image mode outputs lossless PNG; no encoder or bitrate is needed. PNG/JPG/WebP/BMP/TIFF are supported; animated formats such as GIF are not.",
        "本机 GPU 驱动只支持 Vulkan 1.1，libplacebo 无法初始化。已自动改用内置 Vulkan 1.1 渲染器执行同一份 Anime4K 着色器，画质一致，速度可能略慢。" to "This GPU driver supports Vulkan 1.1 only, so the built-in Vulkan 1.1 renderer is used instead of libplacebo. Quality is unchanged; processing may be slower.",
        "RIFE 补帧模型（v4 系列 5 个）已随 APK 内置，开箱即用。此处可额外导入其他版本的 RIFE 模型（上游全部版本合计约 474MB）。超分模型（Real-ESRGAN / Real-CUGAN / Anime4K）同样已内置。" to "Five RIFE v4 models are bundled with the APK. Additional versions can be imported here. Upscaling models are also bundled.",
        "模型包为 zip，内部结构应为 rife/<模型名>/flownet.param 与 flownet.bin；也可以直接使用上游仓库 models/ 目录的原始结构（带不带 rife/ 前缀都支持）。" to "The ZIP must contain rife/<model-name>/flownet.param and flownet.bin. The upstream models/ directory structure is also supported, with or without the rife/ prefix.",
        "开启后，启动应用时会自动向 GitHub 查询最新版本；发现新版本会弹窗提示，点「更新」跳转 Release 页面下载。在更新弹窗中勾选「不再提示」再点「跳过」，同样会关闭此开关。" to "When enabled, the app checks GitHub on startup and prompts you if an update is available. Choosing Don't remind me and then Skip also disables this setting.",
        "「选择」会弹出应用列表，可选相册、第三方文件管理器（如 MT 管理器）等。" to "Choose opens an app picker with Gallery and third-party file managers.",
        "旋转 / 翻转由纯软件滤镜（libavfilter）完成，不经过 GPU，因此不会触发超分时遇到的横屏卡死问题。" to "Rotation and flipping use the software libavfilter pipeline, not the GPU, avoiding landscape freezes during upscaling.",
        "Anime4K v4 A（快速）" to "Anime4K v4 A (Fast)",
        "Anime4K v4 B（较好）" to "Anime4K v4 B (Better)",
        "Anime4K v4 C（最好/较慢）" to "Anime4K v4 C (Best / slower)",
        "realesr-animevideov3（动画视频，推荐）" to "realesr-animevideov3 (anime video, recommended)",
        "realesrgan-plus（通用，仅 x4）" to "realesrgan-plus (general, x4 only)",
        "realesrgan-plus-anime（动画，仅 x4）" to "realesrgan-plus-anime (anime, x4 only)",
        "realesr-generalv3（通用，仅 x4）" to "realesr-generalv3 (general, x4 only)",
        "models-se · x2 · 无降噪" to "models-se · x2 · no denoise",
        "models-se · x2 · 保守" to "models-se · x2 · conservative",
        "models-se · x2 · 降噪1x" to "models-se · x2 · denoise 1x",
        "models-se · x2 · 降噪2x" to "models-se · x2 · denoise 2x",
        "models-se · x2 · 降噪3x" to "models-se · x2 · denoise 3x",
        "models-se · x3 · 保守" to "models-se · x3 · conservative",
        "models-se · x3 · 无降噪" to "models-se · x3 · no denoise",
        "models-se · x3 · 降噪3x" to "models-se · x3 · denoise 3x",
        "models-se · x4 · 保守" to "models-se · x4 · conservative",
        "models-se · x4 · 无降噪" to "models-se · x4 · no denoise",
        "models-se · x4 · 降噪3x" to "models-se · x4 · denoise 3x",
        "models-pro · x2 · 保守" to "models-pro · x2 · conservative",
        "models-pro · x2 · 无降噪" to "models-pro · x2 · no denoise",
        "models-pro · x2 · 降噪3x" to "models-pro · x2 · denoise 3x",
        "models-pro · x3 · 保守" to "models-pro · x3 · conservative",
        "models-pro · x3 · 无降噪" to "models-pro · x3 · no denoise",
        "models-pro · x3 · 降噪3x" to "models-pro · x3 · denoise 3x",
        "models-nose · x2 · 无降噪" to "models-nose · x2 · no denoise"
    )'''
)
loc = loc.replace(
    '        "H.265 / MediaCodec（硬件编码，挑设备）" to "H.265 / MediaCodec (سخت‌افزاری)"\n    )',
    '''        "H.265 / MediaCodec（硬件编码，挑设备）" to "H.265 / MediaCodec (سخت‌افزاری)",
        "「选择」会弹出应用列表，可选相册、第三方文件管理器（如 MT 管理器）等；「系统文件」直接调用系统文档选择器。视频与图片都可以选。" to "با انتخاب، فهرست برنامه‌ها مانند گالری و فایل‌منیجرها باز می‌شود؛ فایل‌های سیستم، انتخاب‌گر فایل اندروید را باز می‌کند. ویدئو و تصویر پشتیبانی می‌شوند.",
        "留空 = 按「输入分辨率 × 倍率」自动计算（推荐）；填写则按填写尺寸输出。" to "خالی بگذارید تا اندازه بر اساس وضوح ورودی × ضریب محاسبه شود (پیشنهادی)؛ در غیر این صورت اندازه واردشده اعمال می‌شود.",
        "0 = 质量优先：libx264 走 CRF（可变码率自动缩体积）；硬件编码无 CRF，按输出分辨率给质量目标码率 + VBR 缩减体积。" to "صفر = اولویت کیفیت: libx264 از CRF استفاده می‌کند؛ کدگذاری سخت‌افزاری نرخ بیت هدف را بر اساس وضوح خروجی و VBR تنظیم می‌کند.",
        "图片模式：输出为 PNG（无损），不需要选择编码器与码率。支持 png / jpg / webp / bmp / tiff；GIF 等多帧格式不支持。" to "حالت تصویر: خروجی PNG بدون افت کیفیت است و به کدک یا نرخ بیت نیاز ندارد. فرمت‌های PNG/JPG/WebP/BMP/TIFF پشتیبانی می‌شوند؛ GIF پشتیبانی نمی‌شود.",
        "本机 GPU 驱动只支持 Vulkan 1.1，libplacebo 无法初始化。已自动改用内置 Vulkan 1.1 渲染器执行同一份 Anime4K 着色器，画质一致，速度可能略慢。" to "درایور GPU این دستگاه فقط از Vulkan 1.1 پشتیبانی می‌کند و libplacebo راه‌اندازی نشد. رندرکننده داخلی Vulkan 1.1 جایگزین شده است؛ کیفیت یکسان است اما ممکن است سرعت کمتر باشد.",
        "RIFE 补帧模型（v4 系列 5 个）已随 APK 内置，开箱即用。此处可额外导入其他版本的 RIFE 模型（上游全部版本合计约 474MB）。超分模型（Real-ESRGAN / Real-CUGAN / Anime4K）同样已内置。" to "پنج مدل RIFE نسخه ۴ همراه APK نصب شده‌اند. از این بخش می‌توانید نسخه‌های دیگر RIFE را وارد کنید. مدل‌های افزایش وضوح نیز داخلی هستند.",
        "模型包为 zip，内部结构应为 rife/<模型名>/flownet.param 与 flownet.bin；也可以直接使用上游仓库 models/ 目录的原始结构（带不带 rife/ 前缀都支持）。" to "بسته ZIP باید شامل مسیر rife/<model-name>/flownet.param و flownet.bin باشد. ساختار اصلی پوشه models/ نیز با پیشوند rife/ یا بدون آن پشتیبانی می‌شود.",
        "开启后，启动应用时会自动向 GitHub 查询最新版本；发现新版本会弹窗提示，点「更新」跳转 Release 页面下载。在更新弹窗中勾选「不再提示」再点「跳过」，同样会关闭此开关。" to "با فعال‌سازی، برنامه هنگام اجرا نسخه جدید را در GitHub بررسی می‌کند و در صورت وجود نسخه تازه پیام می‌دهد. انتخاب «دیگر یادآوری نکن» و سپس «رد کردن» نیز این گزینه را خاموش می‌کند.",
        "「选择」会弹出应用列表，可选相册、第三方文件管理器（如 MT 管理器）等。" to "با انتخاب، فهرست برنامه‌ها مانند گالری و فایل‌منیجرها باز می‌شود.",
        "旋转 / 翻转由纯软件滤镜（libavfilter）完成，不经过 GPU，因此不会触发超分时遇到的横屏卡死问题。" to "چرخش و وارونگی با فیلتر نرم‌افزاری libavfilter انجام می‌شود و از GPU استفاده نمی‌کند؛ بنابراین مشکل هنگ‌کردن هنگام پردازش افقی رخ نمی‌دهد.",
        "Anime4K v4 A（快速）" to "Anime4K v4 A (سریع)",
        "Anime4K v4 B（较好）" to "Anime4K v4 B (بهتر)",
        "Anime4K v4 C（最好/较慢）" to "Anime4K v4 C (بهترین / کندتر)",
        "realesr-animevideov3（动画视频，推荐）" to "realesr-animevideov3 (ویدئوی انیمه، پیشنهادی)",
        "realesrgan-plus（通用，仅 x4）" to "realesrgan-plus (عمومی، فقط x4)",
        "realesrgan-plus-anime（动画，仅 x4）" to "realesrgan-plus-anime (انیمه، فقط x4)",
        "realesr-generalv3（通用，仅 x4）" to "realesr-generalv3 (عمومی، فقط x4)",
        "models-se · x2 · 无降噪" to "models-se · x2 · بدون نویزگیری",
        "models-se · x2 · 保守" to "models-se · x2 · محافظه‌کارانه",
        "models-se · x2 · 降噪1x" to "models-se · x2 · نویزگیری 1x",
        "models-se · x2 · 降噪2x" to "models-se · x2 · نویزگیری 2x",
        "models-se · x2 · 降噪3x" to "models-se · x2 · نویزگیری 3x",
        "models-se · x3 · 保守" to "models-se · x3 · محافظه‌کارانه",
        "models-se · x3 · 无降噪" to "models-se · x3 · بدون نویزگیری",
        "models-se · x3 · 降噪3x" to "models-se · x3 · نویزگیری 3x",
        "models-se · x4 · 保守" to "models-se · x4 · محافظه‌کارانه",
        "models-se · x4 · 无降噪" to "models-se · x4 · بدون نویزگیری",
        "models-se · x4 · 降噪3x" to "models-se · x4 · نویزگیری 3x",
        "models-pro · x2 · 保守" to "models-pro · x2 · محافظه‌کارانه",
        "models-pro · x2 · 无降噪" to "models-pro · x2 · بدون نویزگیری",
        "models-pro · x2 · 降噪3x" to "models-pro · x2 · نویزگیری 3x",
        "models-pro · x3 · 保守" to "models-pro · x3 · محافظه‌کارانه",
        "models-pro · x3 · 无降噪" to "models-pro · x3 · بدون نویزگیری",
        "models-pro · x3 · 降噪3x" to "models-pro · x3 · نویزگیری 3x",
        "models-nose · x2 · 无降噪" to "models-nose · x2 · بدون نویزگیری"
    )'''
)
loc = loc.replace(
    '        return source\n    }\n}\n',
    '''        if (source.startsWith("需要「所有文件访问」权限才能输出到 ")) return label("", "All-files access permission is required to save to ", "برای ذخیره در مسیر نیاز به مجوز دسترسی به همه فایل‌ها دارید: ") + source.substringAfter("需要「所有文件访问」权限才能输出到 ")
        if (source.startsWith("模型准备失败：")) return label("", "Model preparation failed: ", "آماده‌سازی مدل ناموفق: ") + source.substringAfter("：")
        if (source.startsWith("日志文件创建失败：")) return label("", "Could not create log file: ", "ساخت فایل گزارش ناموفق: ") + source.substringAfter("：")
        if (source.startsWith("已导入 ")) return label("", "Imported: ", "وارد شد: ") + source.removePrefix("已导入 ")
        if (source.startsWith("正在导入，请勿退出")) return label("", "Importing. Please keep the app open…", "در حال وارد کردن؛ برنامه را نبندید…")
        if (source.startsWith("包里没找到可用模型")) return label("", "No usable models found in the archive.", "مدل معتبری در بسته پیدا نشد.")
        if (source.startsWith("没有可用的文件选择器")) return label("", "No file picker is available", "انتخاب‌گر فایل در دسترس نیست")
        if (source.startsWith("已导入 ")) return label("", "Imported ", "وارد شد: ") + source.removePrefix("已导入 ")
        if (source.startsWith("处理异常：仅完成 ")) return label("", "Processing error: only ", "خطای پردازش: فقط ") + source.removePrefix("处理异常：仅完成 ")
        return source
    }
}
'''
)

loc = loc.replace(
    '        "models-nose · x2 · 无降噪" to "models-nose · x2 · no denoise"\n    )\n    private val fa = mapOf(',
    '''        "models-nose · x2 · 无降噪" to "models-nose · x2 · no denoise",\n        "视频处理" to "Video processing",
        "Video2X 视频超分 / 插帧任务" to "Video2X video upscaling / frame interpolation",
        "选择图片或视频" to "Choose image or video",
        "选择模型包（zip）" to "Choose model package (ZIP)",
        "选择视频" to "Choose video",
        "Anime4K v4 A+A" to "Anime4K v4 A+A",
        "Anime4K v4 B+B" to "Anime4K v4 B+B",
        "Anime4K v4 C+A" to "Anime4K v4 C+A",
        "Anime4K v4.1 GAN" to "Anime4K v4.1 GAN"
    )
    private val fa = mapOf(''',
    1
)
loc = loc.replace(
    '        "models-nose · x2 · 无降噪" to "models-nose · x2 · بدون نویزگیری"\n    )\n\n    fun translate(',
    '''        "models-nose · x2 · 无降噪" to "models-nose · x2 · بدون نویزگیری",\n        "视频处理" to "پردازش ویدئو",
        "Video2X 视频超分 / 插帧任务" to "افزایش وضوح و میان‌یابی فریم Video2X",
        "选择图片或视频" to "انتخاب تصویر یا ویدئو",
        "选择模型包（zip）" to "انتخاب بسته مدل (ZIP)",
        "选择视频" to "انتخاب ویدئو",
        "Anime4K v4 A+A" to "Anime4K v4 A+A",
        "Anime4K v4 B+B" to "Anime4K v4 B+B",
        "Anime4K v4 C+A" to "Anime4K v4 C+A",
        "Anime4K v4.1 GAN" to "Anime4K v4.1 GAN"
    )

    fun translate(''',
    1
)
loc = loc.replace(
    '        return source\n    }\n}\n',
    '''        if (source.startsWith("未在 assets/models 中找到模型")) return label("", "No models found in assets/models. Place models in filesDir/models and restart.", "مدلی در assets/models پیدا نشد؛ مدل‌ها را در filesDir/models قرار دهید و برنامه را دوباره اجرا کنید.")
        if (source.startsWith("输出 ") && source.contains("超出硬件编码器上限")) return label("", "Output size exceeds the hardware encoder limit. Use libx264 or reduce the scale.", "اندازه خروجی از محدودیت کدک سخت‌افزاری بیشتر است؛ از libx264 استفاده کنید یا ضریب را کاهش دهید.")
        if (source == "空闲") return label("", "Idle", "آماده")
        return source
    }
}
''',
    1
)
loc_path.write_text(loc, encoding="utf-8")

loc_path.write_text(loc, encoding="utf-8")

# Localize Android chooser titles as well as Compose labels.
for ui_name in ("MainActivity.kt", "SettingsScreen.kt", "RotationScreen.kt"):
    ui_path = ROOT / "app/src/main/java/com/video2x/android" / ui_name
    ui_text = ui_path.read_text(encoding="utf-8")
    ui_text = ui_text.replace('Intent.createChooser(inner, "选择图片或视频")', 'Intent.createChooser(inner, AppLocalization.translate("选择图片或视频", AppSettings.language(context)))')
    ui_text = ui_text.replace('Intent.createChooser(inner, "选择模型包（zip）")', 'Intent.createChooser(inner, AppLocalization.translate("选择模型包（zip）", AppSettings.language(context)))')
    ui_text = ui_text.replace('Intent.createChooser(inner, "选择视频")', 'Intent.createChooser(inner, AppLocalization.translate("选择视频", AppSettings.language(context)))')
    ui_path.write_text(ui_text, encoding="utf-8")

print("[i18n] three-language switcher and UI localization patches applied")


print("[optimize] all source patches applied")

# Input probing and exact target-resolution selection.
main_ui = ROOT / "app/src/main/java/com/video2x/android/MainActivity.kt"
processing = ROOT / "app/src/main/java/com/video2x/android/ProcessingService.kt"
replace_once(
    main_ui,
    "import android.app.Application\n",
    "import android.app.Application\nimport android.graphics.BitmapFactory\nimport android.media.MediaMetadataRetriever\n",
    "import android.media.MediaMetadataRetriever",
)
replace_once(
    main_ui,
    """    var isImageInput by mutableStateOf(false)
        private set

    var permGranted by mutableStateOf(true)
""",
    """    var isImageInput by mutableStateOf(false)
        private set

    var inputWidth by mutableStateOf(0)
        private set
    var inputHeight by mutableStateOf(0)
        private set
    var targetResolution by mutableStateOf(720)

    private fun evenDimension(value: Double): Int =
        ((value.toInt() / 2) * 2).coerceAtLeast(2)

    val targetWidth: Int
        get() {
            val shortSide = minOf(inputWidth, inputHeight)
            return if (shortSide > 0) evenDimension(inputWidth.toDouble() * targetResolution / shortSide) else 0
        }

    val targetHeight: Int
        get() {
            val shortSide = minOf(inputWidth, inputHeight)
            return if (shortSide > 0) evenDimension(inputHeight.toDouble() * targetResolution / shortSide) else 0
        }

    fun selectTargetResolution(value: Int) {
        if (value in listOf(560, 720, 1080, 1440, 2160)) {
            targetResolution = value
            updateEsrganScale()
        }
    }

    fun updateEsrganScale() {
        val shortSide = minOf(inputWidth, inputHeight)
        if (shortSide <= 0) return
        val requiredScale = targetResolution.toDouble() / shortSide
        esrganScale = esrganModel.scales.firstOrNull { it.toDouble() >= requiredScale }
            ?: esrganModel.scales.last()
    }

    var permGranted by mutableStateOf(true)
""",
    "var targetResolution by mutableStateOf(720)",
)
replace_once(
    main_ui,
    "    var algo by mutableStateOf(Algo.ANIME4K)\n",
    "    var algo by mutableStateOf(Algo.REALESRGAN)\n",
    "var algo by mutableStateOf(Algo.REALESRGAN)",
)
replace_once(
    main_ui,
    """        if (isImageInput && algo == Algo.RIFE) {
            algo = Algo.REALESRGAN
        }
    }
""",
    """        if (isImageInput && algo == Algo.RIFE) {
            algo = Algo.REALESRGAN
        }

        val selectedUri = uri
        val imageInput = isImageInput
        viewModelScope.launch {
            val size = try {
                withContext(Dispatchers.IO) {
                if (selectedUri == null) {
                    0 to 0
                } else if (imageInput) {
                    val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    getApplication<Application>().contentResolver.openInputStream(selectedUri).use {
                        BitmapFactory.decodeStream(it, null, options)
                    }
                    options.outWidth to options.outHeight
                } else {
                    val retriever = MediaMetadataRetriever()
                    try {
                        retriever.setDataSource(getApplication<Application>(), selectedUri)
                        var width = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull() ?: 0
                        var height = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull() ?: 0
                        val rotation = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)?.toIntOrNull() ?: 0
                        if (rotation == 90 || rotation == 270) {
                            val swap = width
                            width = height
                            height = swap
                        }
                        width to height
                    } finally {
                        retriever.release()
                    }
                }
                }
            } catch (_: Exception) {
                0 to 0
            }
            inputWidth = size.first.coerceAtLeast(0)
            inputHeight = size.second.coerceAtLeast(0)
            val shortSide = minOf(inputWidth, inputHeight)
            if (shortSide > 0) {
                targetResolution = when {
                    shortSide < 560 -> 720
                    shortSide < 900 -> 1080
                    shortSide < 1400 -> 1440
                    else -> 2160
                }
                updateEsrganScale()
            }
        }
    }
""",
    "MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH",
)
replace_once(
    main_ui,
    """        width = outWidth.toIntOrNull() ?: 0,
        height = outHeight.toIntOrNull() ?: 0,
""",
    """        width = if (algo == Algo.RIFE) 0 else targetWidth,
        height = if (algo == Algo.RIFE) 0 else targetHeight,
""",
    "width = if (algo == Algo.RIFE) 0 else targetWidth",
)
replace_once(
    main_ui,
    """            width = outWidth.toIntOrNull() ?: 0,
            height = outHeight.toIntOrNull() ?: 0,
""",
    """            width = if (algo == Algo.RIFE) 0 else targetWidth,
            height = if (algo == Algo.RIFE) 0 else targetHeight,
""",
    "height = if (algo == Algo.RIFE) 0 else targetHeight",
)
replace_once(
    main_ui,
    """        vm.rifeModelId, vm.frameMultiplier, vm.shaderId, vm.outWidth, vm.outHeight,
        vm.isImageInput,
""",
    """        vm.rifeModelId, vm.frameMultiplier, vm.shaderId, vm.targetResolution,
        vm.inputWidth, vm.inputHeight, vm.isImageInput,
""",
    "vm.targetResolution,",
)
replace_once(
    main_ui,
    """        // ---- 权限 ----
""",
    """        if (vm.inputWidth > 0 && vm.inputHeight > 0 && vm.algo != Algo.RIFE) {
            Card(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(24.dp),
                colors = CardDefaults.cardColors(containerColor = Color(0xFF171329)),
                elevation = CardDefaults.cardElevation(defaultElevation = 7.dp),
            ) {
                Column(modifier = Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    LocalizedText("输入分辨率")
                    LocalizedText("${vm.inputWidth} × ${vm.inputHeight}")
                    LocalizedText("目标分辨率")
                    IntDropdown("", listOf(560, 720, 1080, 1440, 2160), vm.targetResolution) {
                        vm.selectTargetResolution(it)
                    }
                    LocalizedText("预计输出：${vm.targetWidth} × ${vm.targetHeight}")
                }
            }
        }

        // ---- 权限 ----
""",
    "LocalizedText(\"目标分辨率\")",
)
replace_once(
    main_ui,
    """                IntDropdown("输出倍率", listOf(1, 2, 3, 4), vm.anime4kScale) { vm.anime4kScale = it }

                // 目标尺寸默认按「输入分辨率 × 倍率」自动计算；
                // 仅当需要非整数倍的尺寸时才手填（宽高需同时填写才生效）。
                Row(verticalAlignment = Alignment.CenterVertically) {
                    OutlinedTextField(
                        value = vm.outWidth,
                        onValueChange = { vm.outWidth = it.filter(Char::isDigit) },
                        label = { LocalizedText("手动宽（可选）") },
                        modifier = Modifier.width(150.dp),
                        singleLine = true,
                    )
                    Spacer(Modifier.width(12.dp))
                    OutlinedTextField(
                        value = vm.outHeight,
                        onValueChange = { vm.outHeight = it.filter(Char::isDigit) },
                        label = { LocalizedText("手动高（可选）") },
                        modifier = Modifier.width(150.dp),
                        singleLine = true,
                    )
                }
                LocalizedText(
                    "留空 = 按「输入分辨率 × 倍率」自动计算（推荐）；填写则按填写尺寸输出。",
                    style = MaterialTheme.typography.bodySmall,
                )
""",
    "// Target dimensions are selected above and applied to every AI upscaler.\n",
    "remove obsolete manual resolution controls",
)
replace_once(
    main_ui,
    """                    onSelect = { m ->
                        vm.esrganModelId = m.id
                        // 新模型可能不支持当前倍率，回退到它的第一个可用倍率
                        if (vm.esrganScale !in m.scales) vm.esrganScale = m.scales.first()
                    },
""",
    """                    onSelect = { m ->
                        vm.esrganModelId = m.id
                        vm.updateEsrganScale()
                    },
""",
    "vm.updateEsrganScale()",
)
replace_once(
    main_ui,
    """                IntDropdown("超分倍率", vm.esrganModel.scales, vm.esrganScale) { vm.esrganScale = it }
""",
    """                LocalizedText("模型倍率会根据目标分辨率自动选择：x${vm.esrganScale}")
""",
    "模型倍率会根据目标分辨率自动选择",
)
spec = ROOT / "app/src/main/java/com/video2x/android/AlgorithmSpec.kt"
replace_once(
    main_ui,
    "            onSelect = { vm.algo = it },\n",
    "            onSelect = { vm.algo = it; vm.updateEsrganScale() },\n",
    "vm.algo = it; vm.updateEsrganScale()",
)
replace_once(
    spec,
    """    val esrganModels = listOf(
        EsrganModel("realesr-animevideov3", "realesr-animevideov3（动画视频，推荐）", listOf(2, 3, 4)),
        EsrganModel("realesrgan-plus", "realesrgan-plus（通用，仅 x4）", listOf(4)),
        EsrganModel("realesrgan-plus-anime", "realesrgan-plus-anime（动画，仅 x4）", listOf(4)),
        EsrganModel("realesr-generalv3", "realesr-generalv3（通用，仅 x4）", listOf(4)),
    )
""",
    """    val esrganModels = listOf(
        EsrganModel("realesr-generalv3", "realesr-generalv3（真人视频通用）", listOf(4)),
        EsrganModel("realesrgan-plus", "realesrgan-plus（细节增强，x4）", listOf(4)),
        EsrganModel("realesr-animevideov3", "realesr-animevideov3（动画视频）", listOf(2, 3, 4)),
    )
""",
    "realesr-generalv3 film-first model catalog",
)
replace_once(
    spec,
    """    val anime4kShaders = listOf(
        ModelOption("anime4k-v4-a", "Anime4K v4 A（快速）"),
        ModelOption("anime4k-v4-b", "Anime4K v4 B（较好）"),
        ModelOption("anime4k-v4-c", "Anime4K v4 C（最好/较慢）"),
        ModelOption("anime4k-v4-a+a", "Anime4K v4 A+A"),
        ModelOption("anime4k-v4-b+b", "Anime4K v4 B+B"),
        ModelOption("anime4k-v4-c+a", "Anime4K v4 C+A"),
        ModelOption("anime4k-v4.1-gan", "Anime4K v4.1 GAN"),
    )
""",
    """    val anime4kShaders = listOf(
        ModelOption("anime4k-v4-a", "Anime4K v4 A（快速）"),
        ModelOption("anime4k-v4-b", "Anime4K v4 B（高质量）"),
        ModelOption("anime4k-v4-c", "Anime4K v4 C（最高质量/较慢）"),
    )
""",
    "three reviewed Anime4K shader presets",
)
replace_once(
    spec,
    """    val cuganCombos = listOf(
        // models-se
        CuganCombo("models-se", 2, 0, "models-se · x2 · 无降噪"),
        CuganCombo("models-se", 2, -1, "models-se · x2 · 保守"),
        CuganCombo("models-se", 2, 1, "models-se · x2 · 降噪1x"),
        CuganCombo("models-se", 2, 2, "models-se · x2 · 降噪2x"),
        CuganCombo("models-se", 2, 3, "models-se · x2 · 降噪3x"),
        CuganCombo("models-se", 3, -1, "models-se · x3 · 保守"),
        CuganCombo("models-se", 3, 0, "models-se · x3 · 无降噪"),
        CuganCombo("models-se", 3, 3, "models-se · x3 · 降噪3x"),
        CuganCombo("models-se", 4, -1, "models-se · x4 · 保守"),
        CuganCombo("models-se", 4, 0, "models-se · x4 · 无降噪"),
        CuganCombo("models-se", 4, 3, "models-se · x4 · 降噪3x"),
        // models-pro
        CuganCombo("models-pro", 2, -1, "models-pro · x2 · 保守"),
        CuganCombo("models-pro", 2, 0, "models-pro · x2 · 无降噪"),
        CuganCombo("models-pro", 2, 3, "models-pro · x2 · 降噪3x"),
        CuganCombo("models-pro", 3, -1, "models-pro · x3 · 保守"),
        CuganCombo("models-pro", 3, 0, "models-pro · x3 · 无降噪"),
        CuganCombo("models-pro", 3, 3, "models-pro · x3 · 降噪3x"),
        // models-nose
        CuganCombo("models-nose", 2, 0, "models-nose · x2 · 无降噪"),
    )
""",
    """    val cuganCombos = listOf(
        CuganCombo("models-pro", 2, -1, "models-pro · x2 · 保守（高质量）"),
        CuganCombo("models-pro", 3, -1, "models-pro · x3 · 保守（高质量）"),
    )
""",
    "two useful Real-CUGAN presets",
)
replace_once(
    processing,
    "            val nativeW = if (req.algo.needsDimensions) outW else 0\n            val nativeH = if (req.algo.needsDimensions) outH else 0\n",
    "            val nativeW = if (req.algo == Algo.RIFE) 0 else outW\n            val nativeH = if (req.algo == Algo.RIFE) 0 else outH\n",
    "native target dimensions for ncnn upscalers",
)

# Add translations for the new resolution controls.
loc_path = ROOT / "app/src/main/java/com/video2x/android/Localization.kt"
loc_text = loc_path.read_text(encoding="utf-8")
loc_text = loc_text.replace(
    '        if (source == "空闲") return label("", "Idle", "آماده")\n',
    '        if (source == "输入分辨率") return label("", "Input resolution", "وضوح ورودی")\n'
    '        if (source == "目标分辨率") return label("", "Target resolution", "وضوح خروجی")\n'
    '        if (source.startsWith("预计输出：")) return label("", "Estimated output: ", "خروجی تقریبی: ") + source.substringAfter("：")\n'
    '        if (source.startsWith("realesr-generalv3")) return label("", "Real-ESRGAN General v3 (live-action)", "Real-ESRGAN General v3 (فیلم و ویدئو)")\n'
    '        if (source.startsWith("realesrgan-plus")) return label("", "Real-ESRGAN Plus (detail, x4)", "Real-ESRGAN Plus (جزئیات بیشتر، x4)")\n'
    '        if (source.startsWith("realesr-animevideov3")) return label("", "Real-ESRGAN AnimeVideo v3 (anime)", "Real-ESRGAN AnimeVideo v3 (انیمه)")\n'
    '        if (source == "空闲") return label("", "Idle", "آماده")\n',
)
loc_path.write_text(loc_text, encoding="utf-8")

print("[resolution] automatic input probing and exact target-size selection applied")

# Mobile UX, background-task lifecycle, and thermal-load safeguards.
processing = ROOT / "app/src/main/java/com/video2x/android/ProcessingService.kt"
replace_once(
    processing,
    """        if (intent?.action == ACTION_ABORT) {
            Video2XNative.abort()
            return START_NOT_STICKY
        }
""",
    """        if (intent?.action == ACTION_ABORT) {
            abortRequested = true
            Video2XNative.abort()
            scope.launch {
                delay(250)
                if (job?.isActive == true) Video2XNative.abort()
            }
            return START_NOT_STICKY
        }
""",
    "abortRequested = true",
)
replace_once(
    processing,
    """        job = scope.launch { runTask(req) }
        return START_NOT_STICKY
""",
    """        abortRequested = false
        job = scope.launch { runTask(req) }
        return START_NOT_STICKY
""",
    "abortRequested = false",
)
replace_once(processing, "import android.app.NotificationManager\n",
    "import android.app.NotificationManager\nimport android.app.PendingIntent\n", "import android.app.PendingIntent")
replace_once(processing, "import android.os.IBinder\n",
    "import android.os.IBinder\nimport android.os.PowerManager\n", "import android.os.PowerManager")
replace_once(processing, "import kotlinx.coroutines.coroutineScope\n",
    "import kotlinx.coroutines.coroutineScope\nimport kotlinx.coroutines.cancel\n", "import kotlinx.coroutines.cancel")
replace_once(processing, "    private var job: Job? = null\n",
    """    private var job: Job? = null
    @Volatile private var abortRequested = false
    private var processingWakeLock: PowerManager.WakeLock? = null
""", "private var abortRequested = false")
replace_once(processing, """    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
""", """    override fun onBind(intent: Intent?): IBinder? = null

    // Swiping this app away from Recents is an explicit close: abort the native
    // pipeline. Pressing Home or switching apps does not remove the task.
    override fun onTaskRemoved(rootIntent: Intent?) {
        if (job?.isActive == true) {
            ProcessBus.request?.let {
                appendLog(it.logPath, "[app] task removed from Recents; abort requested")
            }
            abortRequested = true
            Video2XNative.abort()
            scope.launch {
                delay(250)
                if (job?.isActive == true) Video2XNative.abort()
            }
        }
        super.onTaskRemoved(rootIntent)
    }

    override fun onDestroy() {
        if (job?.isActive == true) Video2XNative.abort()
        scope.cancel()
        super.onDestroy()
    }

    override fun onCreate() {
""", "override fun onTaskRemoved(rootIntent: Intent?)")
replace_once(processing, """        try {
            publish(
                ProcessStatus(
                    running = true,
                    message = if (req.isImage) "导入输入图片…" else "导入输入视频…",
                )
            )
""", """        try {
            // Keep the CPU awake while processing continues with the screen off.
            // Always release in finally; timeout is a final safety net.
            val powerManager = getSystemService(Context.POWER_SERVICE) as PowerManager
            processingWakeLock = powerManager.newWakeLock(
                PowerManager.PARTIAL_WAKE_LOCK,
                "$packageName:Video2XProcessing",
            ).apply {
                setReferenceCounted(false)
                acquire(6L * 60L * 60L * 1000L)
            }

            publish(
                ProcessStatus(
                    running = true,
                    message = if (req.isImage) "导入输入图片…" else "导入输入视频…",
                )
            )
""", "Video2XProcessing")
replace_once(
    processing,
    """            val inFile = FileBridge.importInput(ctx, Uri.parse(req.inUri))

            // --- 输入尺寸探测""",
    """            val inFile = FileBridge.importInput(ctx, Uri.parse(req.inUri))
            if (abortRequested) {
                publish(ProcessStatus(running = false, done = true, success = false, message = "已中止"))
                return@coroutineScope
            }

            // --- 输入尺寸探测""",
    "if (abortRequested) {",
)
replace_once(
    processing,
    """            val worker = async(Dispatchers.IO) {
                if (req.transform != 0) {
""",
    """            val worker = async(Dispatchers.IO) {
                withNormalPriority {
                if (abortRequested) {
                    -2
                } else if (req.transform != 0) {
""",
    "withNormalPriority {",
)
replace_once(
    processing,
    """                    }
                }
            }

            // 处理期间周期性落盘""",
    """                    }
                }
                } // withNormalPriority
            }

            // 处理期间周期性落盘""",
    "} // withNormalPriority",
)
replace_once(
    processing,
    """    /** 向日志文件追加一行应用侧诊断信息 */
    private fun appendLog(path: String, msg: String) {
""",
    """    /** Run native processing at normal thread priority and always restore it. */
    private inline fun <T> withNormalPriority(block: () -> T): T {
        val tid = android.os.Process.myTid()
        val previous = android.os.Process.getThreadPriority(tid)
        return try {
            android.os.Process.setThreadPriority(tid, android.os.Process.THREAD_PRIORITY_DEFAULT)
            block()
        } finally {
            android.os.Process.setThreadPriority(tid, previous)
        }
    }

    /** 向日志文件追加一行应用侧诊断信息 */
    private fun appendLog(path: String, msg: String) {
""",
    "withNormalPriority helper",
)
replace_once(processing, """        } finally {
            ProcessBus.request = null
            delay(1200)
""", """        } finally {
            processingWakeLock?.let { lock ->
                if (lock.isHeld) runCatching { lock.release() }
            }
            processingWakeLock = null
            ProcessBus.request = null
            delay(1200)
""", "processingWakeLock = null")
replace_once(processing, """            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build()
""", """            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .addAction(
                NotificationCompat.Action.Builder(
                    android.R.drawable.ic_media_pause,
                    AppLocalization.translate("中止", AppSettings.language(this)),
                    PendingIntent.getService(
                        this,
                        1002,
                        Intent(this, ProcessingService::class.java).setAction(ACTION_ABORT),
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                    ),
                ).build(),
            )
            .build()
""", "PendingIntent.getService(")

# Bound CPU worker counts; the GPU remains responsible for model inference.
native = ROOT / "app/src/main/cpp/video2x_jni.cpp"
replace_once(native, """    video2x::encoder::EncoderConfig enc_cfg;
    enc_cfg.codec = codec_name.empty() ? std::string("libx264") : codec_name;
""", """    video2x::encoder::EncoderConfig enc_cfg;
    enc_cfg.thread_count = 3;  // Balanced CPU encoding for mobile devices.
    enc_cfg.codec = codec_name.empty() ? std::string("libx264") : codec_name;
""", "enc_cfg.thread_count = 3;")
replace_once(native, "            c.num_threads = 0;          // 0 = 自动\n",
    "            c.num_threads = 3;          // Balanced CPU preprocessing for mobile devices.\n",
    "c.num_threads = 3;          // Balanced CPU preprocessing")
replace_once(native, "    enc_ctx->thread_count = 0;  // 自动\n",
    "    enc_ctx->thread_count = 3;  // Balanced CPU encoding for mobile devices.\n",
    "enc_ctx->thread_count = 3;  // Balanced CPU encoding")
anime = ROOT / "app/src/main/cpp/anime4k_jni.cpp"
replace_once(anime, "        enc->thread_count = 0;\n",
    "        enc->thread_count = 3;  // Balanced CPU encoding for mobile devices.\n",
    "enc->thread_count = 3;  // Balanced CPU encoding")

# Make abort requests race-safe while the native processor is still initializing.
# The old implementation could lose a stop tap if it arrived before g_proc was
# published; it also called processor->abort() while holding the global mutex.
native = ROOT / "app/src/main/cpp/video2x_jni.cpp"
replace_once(
    native,
    "std::shared_ptr<video2x::VideoProcessor> g_proc;\\n",
    "std::shared_ptr<video2x::VideoProcessor> g_proc;\\n"
    "std::atomic<bool> g_abort_requested{false};\\n",
    "g_abort_requested{false}",
)
replace_once(
    native,
    """        {
            std::lock_guard<std::mutex> lk(g_mutex);
            g_proc = proc;
        }

        const int ret = proc->process(in, out);
""",
    """        {
            std::lock_guard<std::mutex> lk(g_mutex);
            g_proc = proc;
        }

        // If Stop was tapped during processor initialization, carry the
        // latched request into the newly-created native processor.
        if (g_abort_requested.load(std::memory_order_acquire)) {
            proc->abort();
        }
        const int ret = proc->process(in, out);
""",
    "carry the latched request",
)
replace_once(
    native,
    """JNIEXPORT void JNICALL
Java_com_video2x_android_Video2XNative_abort(JNIEnv* /*env*/, jobject /*thiz*/) {
    std::lock_guard<std::mutex> lk(g_mutex);
    if (g_proc) {
        g_proc->abort();
        LOGI("abort requested (supersample)");
    }
    g_rotate_abort.store(true);
    a4k_request_abort();
    LOGI("abort requested (rotate/anime4k)");
}
""",
    """JNIEXPORT void JNICALL
Java_com_video2x_android_Video2XNative_resetAbort(JNIEnv* /*env*/, jobject /*thiz*/) {
    g_abort_requested.store(false, std::memory_order_release);
    g_rotate_abort.store(false, std::memory_order_release);
    a4k_reset_abort();
}

JNIEXPORT void JNICALL
Java_com_video2x_android_Video2XNative_abort(JNIEnv* /*env*/, jobject /*thiz*/) {
    g_abort_requested.store(true, std::memory_order_release);
    std::shared_ptr<video2x::VideoProcessor> proc;
    {
        std::lock_guard<std::mutex> lk(g_mutex);
        proc = g_proc;
    }
    if (proc) {
        proc->abort();
        LOGI("abort requested (supersample)");
    }
    g_rotate_abort.store(true, std::memory_order_release);
    a4k_request_abort();
    LOGI("abort requested (rotate/anime4k)");
}
""",
    "Java_com_video2x_android_Video2XNative_resetAbort",
)
replace_once(
    native,
    "    g_rotate_abort.store(false);\\n    g_rotate_frames.store(0);",
    "    g_rotate_frames.store(0);",
    "g_rotate_abort.store(false) removed from task entry",
)

anime = ROOT / "app/src/main/cpp/anime4k_jni.cpp"
replace_once(
    anime,
    "void a4k_request_abort() { g_abort.store(true); }",
    "void a4k_request_abort() { g_abort.store(true); }\\nvoid a4k_reset_abort() { g_abort.store(false); }",
    "void a4k_reset_abort()",
)
replace_once(
    anime,
    "    g_abort.store(false);\\n    g_frames.store(0);",
    "    g_frames.store(0);",
    "g_abort.store(false) removed from Anime4K task entry",
)

bridge = ROOT / "app/src/main/cpp/anime4k_bridge.h"
replace_once(
    bridge,
    "void a4k_request_abort();",
    "void a4k_request_abort();\\nvoid a4k_reset_abort();",
    "void a4k_reset_abort();",
)

native_api = ROOT / "app/src/main/java/com/video2x/android/Video2XNative.kt"
replace_once(
    native_api,
    "    external fun abort()",
    "    external fun resetAbort()\\n\\n    external fun abort()",
    "external fun resetAbort()",
)

processing = ROOT / "app/src/main/java/com/video2x/android/ProcessingService.kt"
replace_once(
    processing,
    "    private suspend fun runTask(req: ProcessRequest) = coroutineScope {\\n        val ctx: Context = applicationContext",
    "    private suspend fun runTask(req: ProcessRequest) = coroutineScope {\\n        Video2XNative.resetAbort()\\n        val ctx: Context = applicationContext",
    "Video2XNative.resetAbort()",
)

# Maximalist visual identity: dark canvas, neon accents, hero and elevated panels.
ui = ROOT / "app/src/main/java/com/video2x/android/MainActivity.kt"
replace_once(
    ui,
    """class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
""",
    """class MainActivity : ComponentActivity() {
    override fun onDestroy() {
        // Back/close exits the task and must stop processing; Home/backgrounding
        // does not finish the Activity and therefore leaves the foreground service alive.
        if (isFinishing && !isChangingConfigurations && ProcessBus.status.value.running) {
            startService(
                Intent(this, ProcessingService::class.java)
                    .setAction(ProcessingService.ACTION_ABORT),
            )
        }
        super.onDestroy()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
""",
    "override fun onDestroy()",
)
replace_once(ui, "import androidx.compose.foundation.layout.Arrangement\n",
    "import androidx.compose.foundation.background\nimport androidx.compose.foundation.layout.Arrangement\n",
    "import androidx.compose.foundation.background")
replace_once(ui, "import androidx.compose.material3.Button\n",
    "import androidx.compose.material3.Button\nimport androidx.compose.material3.Card\nimport androidx.compose.material3.CardDefaults\n",
    "import androidx.compose.material3.CardDefaults")
replace_once(ui, "import androidx.compose.material3.MaterialTheme\n",
    "import androidx.compose.material3.MaterialTheme\nimport androidx.compose.material3.darkColorScheme\n",
    "import androidx.compose.material3.darkColorScheme")
replace_once(ui, "import androidx.compose.ui.Alignment\n",
    "import androidx.compose.ui.Alignment\nimport androidx.compose.ui.graphics.Brush\nimport androidx.compose.ui.graphics.Color\nimport androidx.compose.foundation.shape.RoundedCornerShape\n",
    "import androidx.compose.ui.graphics.Brush")
replace_once(ui, """            MaterialTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
""", """            MaterialTheme(
                colorScheme = darkColorScheme(
                    primary = Color(0xFFFF4FD8),
                    onPrimary = Color(0xFF210B2C),
                    secondary = Color(0xFF39DFFF),
                    onSecondary = Color(0xFF001B24),
                    tertiary = Color(0xFFFFD166),
                    background = Color(0xFF090714),
                    surface = Color(0xFF171329),
                    onSurface = Color(0xFFF7F0FF),
                    error = Color(0xFFFF5370),
                ),
            ) {
                Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF090714)) {
""", "colorScheme = darkColorScheme(")
replace_once(
    ui,
    """                style = MaterialTheme.typography.headlineSmall,
                modifier = Modifier.weight(1f),
""",
    """                style = MaterialTheme.typography.headlineLarge,
                color = Color(0xFFFFFFFF),
                modifier = Modifier.weight(1f),
""",
    "typography.headlineLarge",
)
replace_once(
    ui,
    """        LocalizedText(
            "视频超分 / 插帧（基于 libvideo2x + FFmpeg + ncnn/Vulkan）",
            style = MaterialTheme.typography.bodySmall,
        )
""",
    """        LocalizedText(
            "视频超分 / 插帧（基于 libvideo2x + FFmpeg + ncnn/Vulkan）",
            style = MaterialTheme.typography.bodyMedium,
            color = Color(0xFFE5C8FF),
        )
""",
    "color = Color(0xFFE5C8FF)",
)
replace_once(ui, """        // ---- 输入 ----
        Column {
""", """        // ---- 输入 ----
        Card(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(24.dp),
            colors = CardDefaults.cardColors(containerColor = Color(0xFF171329)),
            elevation = CardDefaults.cardElevation(defaultElevation = 7.dp),
        ) {
        Column(modifier = Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
""", "        // ---- 输入 ----\n        Card(")
replace_once(ui, "        // ---- 权限 ----\n", "        }\n        // ---- 权限 ----\n", "        }\n        // ---- 权限 ----")
replace_once(ui, """        // ---- 算法 ----
        // 图片输入不支持插帧""", """        // ---- 算法 ----
        Card(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(24.dp),
            colors = CardDefaults.cardColors(containerColor = Color(0xFF171329)),
            elevation = CardDefaults.cardElevation(defaultElevation = 7.dp),
        ) {
        Column(modifier = Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        // 图片输入不支持插帧""", "        // ---- 算法 ----\n        Card(")
replace_once(ui, "        // 图片输出为 PNG（无损），没有编码器与码率的概念 —— 整块隐藏\n",
    "        }\n        }\n        // 图片输出为 PNG（无损），没有编码器与码率的概念 —— 整块隐藏\n",
    "        }\n        // 图片输出为 PNG")
replace_once(ui, """        // ---- 执行 ----
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
""", """        // ---- 执行 ----
        Card(
            modifier = Modifier.fillMaxWidth(),
            shape = RoundedCornerShape(24.dp),
            colors = CardDefaults.cardColors(containerColor = Color(0xFF24113B)),
            elevation = CardDefaults.cardElevation(defaultElevation = 10.dp),
        ) {
        Column(modifier = Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
""", "        // ---- 执行 ----\n        Card(")
replace_once(ui, """        if (!vm.ready) {
""", """        }
        }
        if (!vm.ready) {
""", """        }
        }
        if (!vm.ready) {""")

print("[mobile] background lifecycle, resource safeguards, and maximalist UI patches applied")
