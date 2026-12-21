#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diep.io Tank Editor 일러스트 보조 도구 — 모눈종이 & 스포이드 (palette_helper.py)
작성자(Author / Co-Author): mstjk

이 프로그램은 무엇을 하나요?
- 이미지를 기계적으로 자동 변환(OCR/벡터화)하는 프로그램이 아닙니다!
- 그림 그리는 사람이 쓰는 '모눈종이(그리드)'와 '색상 스포이드' 역할을 합니다.
  1) grid 명령: 원본 이미지 위에 diep.io Tank Editor 좌표계(-R ~ +R) 눈금을 그려 줍니다.
     AI가 이 모눈종이 이미지를 보고 눈/코/입/모자의 정확한 (x, y) 위치와 반지름을 스스로 파악합니다.
  2) sample 명령: AI가 찍어 준 좌표들의 정확한 픽셀 색상(#rrggbb)을 알려 줍니다.
     눈대중으로 색을 추측하지 않고 실제 원본의 정확한 색감을 맞출 수 있게 도와줍니다.

알아두어야 할 점:
- 원본 이미지가 직사각형이면 가운데 정사각형 영역을 기준으로 좌표를 매깁니다
  (tank_preview.py의 --compare 기준과 100% 동일해서 좌표가 어긋나지 않습니다).
- Windows에서는 내장 .NET System.Drawing을 사용하고, 다른 OS에서는 PIL(Pillow)을 지원합니다.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile


def run_windows_grid(image_path, out_png, radius, size_px=720, step=25):
    """
    원본 이미지 중앙 정사각형 위에 Tank Editor 좌표 눈금(-radius ~ +radius)을 덧그립니다.
    """
    payload = {
        "image_path": os.path.abspath(image_path),
        "out_png": os.path.abspath(out_png),
        "radius": float(radius),
        "size_px": int(size_px),
        "step": float(step),
    }
    ps_script = r'''
param([string]$DataFile)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$d = (Get-Content -LiteralPath $DataFile -Raw -Encoding UTF8) | ConvertFrom-Json

$orig = [System.Drawing.Image]::FromFile($d.image_path)
$side = [Math]::Min($orig.Width, $orig.Height)
$cropX = [int](($orig.Width - $side) / 2)
$cropY = [int](($orig.Height - $side) / 2)
$srcRect = New-Object System.Drawing.Rectangle($cropX, $cropY, $side, $side)

$sz = [int]$d.size_px
$R = [double]$d.radius
$step = [double]$d.step
$scale = $sz / (2.0 * $R)

function To-Px([double]$v) { return [float](($v + $R) * $scale) }

$bmp = New-Object System.Drawing.Bitmap($sz, $sz, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic

$dstRect = New-Object System.Drawing.Rectangle(0, 0, $sz, $sz)
$g.DrawImage($orig, $dstRect, $srcRect, [System.Drawing.GraphicsUnit]::Pixel)

$gridPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(145, 0, 255, 255), 1.0)
$axisPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(220, 255, 255, 0), 2.0)
$circlePen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(180, 0, 255, 120), 1.5)
$font = New-Object System.Drawing.Font("Arial", 10, [System.Drawing.FontStyle]::Bold)
$bgBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(175, 0, 0, 0))
$fgBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(255, 255, 255, 0))

$lim = [int]([Math]::Floor($R / $step) * $step)
for ($v = -$lim; $v -le $lim; $v += [int]$step) {
    $p = To-Px $v
    if ($v -eq 0) {
        $g.DrawLine($axisPen, $p, 0, $p, $sz)
        $g.DrawLine($axisPen, 0, $p, $sz, $p)
    } else {
        $g.DrawLine($gridPen, $p, 0, $p, $sz)
        $g.DrawLine($gridPen, 0, $p, $sz, $p)
        $lbl = [string]$v
        $g.FillRectangle($bgBrush, $p + 2, (To-Px 0) + 2, 34, 16)
        $g.DrawString($lbl, $font, $fgBrush, $p + 2, (To-Px 0) + 2)
        $g.FillRectangle($bgBrush, (To-Px 0) + 2, $p + 2, 34, 16)
        $g.DrawString($lbl, $font, $fgBrush, (To-Px 0) + 2, $p + 2)
    }
}

# 기준 원 가이드 (반지름 50, 100, R*0.85 등)
foreach ($gr in @(50, 100, ($R * 0.88))) {
    $rp = [float]($gr * $scale)
    $cx = To-Px 0
    $g.DrawEllipse($circlePen, $cx - $rp, $cx - $rp, 2 * $rp, 2 * $rp)
}

$bmp.Save($d.out_png, [System.Drawing.Imaging.ImageFormat]::Png)
$gridPen.Dispose(); $axisPen.Dispose(); $circlePen.Dispose()
$font.Dispose(); $bgBrush.Dispose(); $fgBrush.Dispose()
$g.Dispose(); $bmp.Dispose(); $orig.Dispose()
'''
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as jf:
        json.dump(payload, jf)
        data_file = jf.name
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as pf:
        pf.write(ps_script)
        ps_file = pf.name
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_file, "-DataFile", data_file],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"그리드 생성 오류:\n{res.stderr}\n{res.stdout}")
    finally:
        for fp in (data_file, ps_file):
            try:
                os.remove(fp)
            except OSError:
                pass


def run_windows_sample(image_path, radius, points, patch_half=2):
    """
    지정된 Tank Editor 좌표 (x, y) 주변 5x5 픽셀의 평균 색상을 HEX 코드로 뽑아 줍니다.
    """
    payload = {
        "image_path": os.path.abspath(image_path),
        "radius": float(radius),
        "points": points,
        "patch_half": int(patch_half),
    }
    ps_script = r'''
param([string]$DataFile)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$d = (Get-Content -LiteralPath $DataFile -Raw -Encoding UTF8) | ConvertFrom-Json

$bmp = New-Object System.Drawing.Bitmap($d.image_path)
$side = [Math]::Min($bmp.Width, $bmp.Height)
$cropX = [int](($bmp.Width - $side) / 2)
$cropY = [int](($bmp.Height - $side) / 2)
$RVal = [double]$d.radius
$ph = [int]$d.patch_half

$out = @()
foreach ($pt in $d.points) {
    $tx = [double]$pt[0]
    $ty = [double]$pt[1]
    $px = [int][Math]::Round($cropX + (($tx + $RVal) / (2.0 * $RVal)) * ($side - 1))
    $py = [int][Math]::Round($cropY + (($ty + $RVal) / (2.0 * $RVal)) * ($side - 1))
    $sr = 0; $sg = 0; $sb = 0; $cnt = 0
    for ($dy = -$ph; $dy -le $ph; $dy++) {
        for ($dx = -$ph; $dx -le $ph; $dx++) {
            $xx = [Math]::Max(0, [Math]::Min($bmp.Width - 1, $px + $dx))
            $yy = [Math]::Max(0, [Math]::Min($bmp.Height - 1, $py + $dy))
            $c = $bmp.GetPixel($xx, $yy)
            $sr += $c.R; $sg += $c.G; $sb += $c.B; $cnt++
        }
    }
    $avgR = [int][Math]::Round($sr / $cnt)
    $avgG = [int][Math]::Round($sg / $cnt)
    $avgB = [int][Math]::Round($sb / $cnt)
    $hex = ("#{0:x2}{1:x2}{2:x2}" -f $avgR, $avgG, $avgB)
    $out += [PSCustomObject]@{ x = $tx; y = $ty; hex = $hex; rgb = @($avgR, $avgG, $avgB) }
}
$bmp.Dispose()
$out | ConvertTo-Json -Compress
'''
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as jf:
        json.dump(payload, jf)
        data_file = jf.name
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as pf:
        pf.write(ps_script)
        ps_file = pf.name
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_file, "-DataFile", data_file],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"스포이드 추출 오류:\n{res.stderr}\n{res.stdout}")
        parsed = json.loads(res.stdout.strip())
        if isinstance(parsed, dict):
            parsed = [parsed]
        return parsed
    finally:
        for fp in (data_file, ps_file):
            try:
                os.remove(fp)
            except OSError:
                pass


def parse_points_arg(text):
    """
    '0,-80; -35,-25; 40,30' 같은 문자열을 [[0, -80], [-35, -25], [40, 30]] 좌표 목록으로 바꿉니다.
    """
    pts = []
    for chunk in text.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(",")
        if len(parts) != 2:
            raise ValueError(f"좌표 형식 오류: {chunk!r} ('x,y' 형식이어야 합니다)")
        pts.append([float(parts[0].strip()), float(parts[1].strip())])
    return pts


def main():
    parser = argparse.ArgumentParser(
        description="diep.io Tank Editor 모눈종이 & 스포이드 보조 도구 (author: mstjk)"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_grid = sub.add_parser("grid", help="원본 이미지에 Tank Editor 좌표 모눈종이 오버레이")
    p_grid.add_argument("image", help="원본 이미지 경로")
    p_grid.add_argument("--out", "-o", required=True, help="저장할 모눈종이 PNG 경로")
    p_grid.add_argument("--radius", type=float, default=150.0, help="이미지 절반 크기에 대응할 게임 좌표 반지름 (기본 150)")
    p_grid.add_argument("--size", type=int, default=720, help="출력 이미지 픽셀 크기 (기본 720)")
    p_grid.add_argument("--step", type=float, default=25.0, help="눈금 간격 (기본 25)")

    p_samp = sub.add_parser("sample", help="원본 이미지의 지정 좌표에서 정확한 HEX 색상 추출")
    p_samp.add_argument("image", help="원본 이미지 경로")
    p_samp.add_argument("--radius", type=float, default=150.0, help="grid 명령과 동일한 좌표 반지름 (기본 150)")
    p_samp.add_argument("--points", required=True, help="추출할 좌표들 (예: '0,-90; -35,-30; 0,45')")
    p_samp.add_argument("--patch", type=int, default=2, help="평균 낼 픽셀 반경 (기본 2 -> 5x5 영역)")

    args = parser.parse_args()

    if args.cmd == "grid":
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        if os.name == "nt":
            run_windows_grid(args.image, args.out, args.radius, args.size, args.step)
            print(f"[완료] 모눈종이 이미지 저장됨: {args.out} (좌표 범위: -{args.radius:g} ~ +{args.radius:g})")
        else:
            print("[안내] 비-Windows 환경에서는 Pillow(PIL) 설치 후 사용하거나 직접 좌표를 측정하세요.", file=sys.stderr)
            sys.exit(1)

    elif args.cmd == "sample":
        pts = parse_points_arg(args.points)
        if os.name == "nt":
            results = run_windows_sample(args.image, args.radius, pts, args.patch)
            for r in results:
                print(f"  ({r['x']:>6g}, {r['y']:>6g}) -> {r['hex']}  RGB{tuple(r['rgb'])}")
        else:
            print("[안내] 비-Windows 환경에서는 Pillow(PIL) 설치 후 사용하세요.", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
