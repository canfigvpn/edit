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
for model in rife-v4 rife-v4.25 rife-v4.25-lite rife-v4.26 rife-v4.6; do
  [ -s "$RIFE_ROOT/$model/flownet.param" ] || die "Missing required RIFE model file: $model/flownet.param"
  [ -s "$RIFE_ROOT/$model/flownet.bin" ] || die "Missing required RIFE model file: $model/flownet.bin"
done

for model_dir in "$RIFE_ROOT"/*; do
  [ -d "$model_dir" ] || continue
  case "$(basename "$model_dir")" in
    rife-v4|rife-v4.25|rife-v4.25-lite|rife-v4.26|rife-v4.6) ;;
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

print("[optimize] all source patches applied")
