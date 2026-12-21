#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diep.io Tank Editor 공식 규칙 기반 미리보기 렌더러 (tank_preview.py)
작성자(Author / Co-Author): mstjk

이 프로그램은 무엇을 하나요?
- 만든 탱크 코드(.diep-pack.json)가 실제 diep.io Tank Editor 화면에서
  어떻게 보이는지 SVG와 PNG 그림으로 미리 그려 줍니다.
- index.js의 실제 렌더링 공식(TD, PD, ND, SD, wD, kD, OA, yL)을 그대로 구현했기 때문에
  도형 모양, 별 안쪽 깊이(0.4배), 사각형 45도 기본 회전, 72% 어두운 테두리 색,
  7.5 굵기 테두리, 레이어 겹침 순서가 게임과 거의 똑같이 보입니다.
- --compare <원본이미지> 옵션을 주면 [원본 | 탱크 미리보기 | 반투명 겹침] 3칸 비교 이미지를
  만들어 주므로, AI나 사람이 눈으로 보며 위치와 비율을 정밀하게 고칠 수 있습니다.

알아두어야 할 점:
- 외부 파이썬 패키지 설치 없이 실행됩니다.
  (SVG는 순수 파이썬으로 생성, PNG는 PIL이 있으면 PIL을, Windows에서는 기본 내장된
  .NET System.Drawing을, 그 외 환경에서는 내장 파이썬 래스터라이저를 자동으로 사용합니다.)
"""

import argparse
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import zlib

# ============================================================================
# diep.io 공식 팔레트 색상표 (index.js의 KM 테이블 그대로)
# ============================================================================

PALETTE = {
    0: "#555555",   # Border (회색 테두리)
    1: "#999999",   # Cannon (포신 회색)
    2: "#00b2e1",   # Blue (기본 파랑)
    4: "#f14e54",   # Red
    5: "#bf7ff5",   # Purple
    6: "#00e16e",   # Green
    7: "#8aff69",   # Shiny
    8: "#ffe869",   # Yellow
    9: "#fc7677",   # Salmon
    10: "#768dfc",  # Periwinkle
    11: "#f177dd",  # Pink
    13: "#43ff91",  # Mint
    14: "#bbbbbb",  # Box / Wall
    16: "#fcc376",  # Orange
    17: "#c0c0c0",  # Fallen
    18: "#35c5db",  # Cyan
    19: "#ffffff",  # White
    20: "#3d3d3d",  # Charcoal
    21: "#12a5a5",  # Teal
    22: "#4a57c8",  # Indigo
    23: "#a9724a",  # Brown
    24: "#b5323a",  # Crimson
    25: "#2e9e5b",  # Forest
    26: "#7b4fa8",  # Plum
}

TEAM_COLOR_ID = 27
HEX_RE = re.compile(r"^#([0-9a-fA-F]{6})([0-9a-fA-F]{2})?$")


# ============================================================================
# 색상 변환 함수 (index.js의 nz, kD 함수 그대로)
# ============================================================================

def resolve_color(color, body_color=27):
    """
    팔레트 번호(0~27) 또는 '#rrggbb'/'#rrggbbaa'를 실제 HEX 문자열로 바꿉니다.
    27번(팀 색상)이면 본체 색상을 따라가고, 본체도 27번이면 기본 파란색(#00b2e1)을 씁니다.
    """
    if isinstance(color, str):
        return color.strip().lower()
    if color == TEAM_COLOR_ID:
        if body_color == TEAM_COLOR_ID:
            return "#00b2e1"
        return resolve_color(body_color, TEAM_COLOR_ID)
    return PALETTE.get(color, "#999999")


def parse_rgba(hex_str):
    """
    '#rrggbb' 또는 '#rrggbbaa' 문자열을 (r, g, b, a) 0~255 정수 4개로 나눕니다.
    """
    m = HEX_RE.match(hex_str.strip())
    if not m:
        return (153, 153, 153, 255)
    rgb = int(m.group(1), 16)
    r = (rgb >> 16) & 255
    g = (rgb >> 8) & 255
    b = rgb & 255
    a = int(m.group(2), 16) if m.group(2) else 255
    return (r, g, b, a)


def darken_border_rgba(rgba):
    """
    diep.io 테두리 색 계산 공식(index.js의 kD 함수):
    안쪽 채우기 색(R, G, B)에 0.72를 곱해서 살짝 어둡게 만들고, 투명도(A)는 유지합니다.
    """
    r, g, b, a = rgba
    return (round(0.72 * r), round(0.72 * g), round(0.72 * b), a)


def rgba_to_svg_color_and_opacity(rgba):
    """(r, g, b, a)를 SVG가 이해하는 'rgb(r,g,b)'와 투명도(0.0~1.0)로 바꿉니다."""
    r, g, b, a = rgba
    return f"rgb({r},{g},{b})", round(a / 255.0, 4)


# ============================================================================
# 도형 기하학 계산 함수 (index.js의 SD, wD, ND, OA, TD 그대로)
# ============================================================================

def polygon_points(sides, size):
    """
    정다각형의 꼭짓점 좌표 목록을 계산합니다 (index.js의 SD 함수).
    주의: 사각형(sides == 4)은 기본적으로 45도(pi/4) 돌아가서 똑바른 정사각형이 됩니다!
    """
    n = int(round(sides))
    offset = (math.pi / 4.0) if n == 4 else 0.0
    pts = []
    for i in range(n):
        th = offset + 2.0 * i * math.pi / n
        pts.append((size * math.cos(th), size * math.sin(th)))
    return pts


def star_points(sides, size):
    """
    별 모양의 꼭짓점 좌표 목록을 계산합니다 (index.js의 wD 함수).
    짝수 번째 점은 안쪽(size * 0.4), 홀수 번째 점은 바깥쪽(size * 1.0)에 놓입니다.
    """
    n2 = 2 * int(round(sides))
    offset = (math.pi / 4.0) if n2 == 4 else 0.0
    pts = []
    for i in range(n2):
        th = offset + 2.0 * i * math.pi / n2
        r = (0.4 * size) if (i % 2 == 0) else size
        pts.append((r * math.cos(th), r * math.sin(th)))
    return pts


def barrel_quad_points(barrel):
    """
    포신 1개의 사각형/사다리꼴 네 꼭짓점을 계산합니다 (index.js의 ND 함수).
    """
    rad = float(barrel.get("angle", 0.0))
    ax = math.cos(rad)
    ay = math.sin(rad)
    px = -ay
    py = ax
    sdist = float(barrel.get("startDistance", 0.0))
    dist = float(barrel.get("distance", 95.0))
    off = float(barrel.get("offset", 0.0))
    bx = ax * sdist + px * off
    by = ay * sdist + py * off
    ex = bx + ax * dist
    ey = by + ay * dist
    hm = float(barrel.get("heightMultiplier", 1.0))
    ms = float(barrel.get("muzzleScale", 1.0))
    hb = 21.0 * hm
    ht = 21.0 * hm * ms
    return [
        (bx + px * hb, by + py * hb),
        (ex + px * ht, ey + py * ht),
        (ex - px * ht, ey - py * ht),
        (bx - px * hb, by - py * hb),
    ]


def transform_point(x, y, tx, ty, rot):
    """점 (x, y)를 rot(라디안)만큼 회전한 뒤 (tx, ty)만큼 평행 이동합니다."""
    c = math.cos(rot)
    s = math.sin(rot)
    return (tx + x * c - y * s, ty + x * s + y * c)


def get_mount_key(item):
    """부품이 어디에 붙어 있는지(mount, mountTurret, mountPart)를 튜플로 반환합니다."""
    mb = int(item.get("mount", -1))
    if mb >= 0:
        return ("barrel", mb)
    mt = int(item.get("mountTurret", -1))
    if mt >= 0:
        return ("turret", mt)
    mp = int(item.get("mountPart", -1))
    if mp >= 0:
        return ("part", mp)
    return None


def get_mount_transform(tank, mount_key, depth=0):
    """
    부모 부품의 중심 위치와 회전 각도를 재귀적으로 계산합니다 (index.js의 OA 함수).
    """
    if not mount_key or depth > 6:
        return (0.0, 0.0, 0.0)
    kind, idx = mount_key
    if kind == "part":
        parts = tank.get("bodyShapes") or []
        if idx < 0 or idx >= len(parts):
            return (0.0, 0.0, 0.0)
        p = parts[idx]
        pmk = get_mount_key(p)
        px, py, prot = get_mount_transform(tank, pmk, depth + 1)
        nx, ny = transform_point(
            float(p.get("xOffset", 0.0)),
            float(p.get("yOffset", 0.0)),
            px,
            py,
            prot,
        )
        return (nx, ny, prot + float(p.get("angle", 0.0)))
    if kind == "barrel":
        barrels = tank.get("barrels") or []
        if idx < 0 or idx >= len(barrels):
            return (0.0, 0.0, 0.0)
        b = barrels[idx]
        rad = float(b.get("angle", 0.0))
        mid = float(b.get("startDistance", 0.0)) + 0.5 * float(b.get("distance", 95.0))
        off = float(b.get("offset", 0.0))
        cx = math.cos(rad) * mid - math.sin(rad) * off
        cy = math.sin(rad) * mid + math.cos(rad) * off
        return (cx, cy, rad)
    if kind == "turret":
        turrets = tank.get("turrets") or []
        if idx < 0 or idx >= len(turrets):
            return (0.0, 0.0, 0.0)
        t = turrets[idx]
        return (
            float(t.get("xOffset", 0.0)),
            float(t.get("yOffset", 0.0)),
            float(t.get("angle", 0.0)),
        )
    return (0.0, 0.0, 0.0)


def collect_draw_commands(tank, global_rot=0.0):
    """
    탱크의 모든 부품(본체, bodyShapes, barrels, turrets, mounted 자식들)을
    diep.io의 정확한 그리기 순서(yL + TD)대로 평탄화해서 그리기 명령 목록으로 반환합니다.

    각 명령 형태:
    - {'type': 'circle', 'cx': float, 'cy': float, 'r': float, 'fill': rgba, 'stroke': rgba, 'is_aura': bool}
    - {'type': 'polygon', 'points': [(x, y), ...], 'fill': rgba, 'stroke': rgba, 'is_aura': bool}
    """
    body = tank.get("body") or {}
    body_color_raw = body.get("color", 27)
    body_shapes = tank.get("bodyShapes") or []
    barrels = tank.get("barrels") or []
    turrets = tank.get("turrets") or []

    cmds = []

    def apply_global_pts(pts):
        if abs(global_rot) < 1e-9:
            return pts
        return [transform_point(x, y, 0.0, 0.0, global_rot) for (x, y) in pts]

    def apply_global_pt(x, y):
        if abs(global_rot) < 1e-9:
            return (x, y)
        return transform_point(x, y, 0.0, 0.0, global_rot)

    def make_part_cmd(p, parent_tf):
        px, py, prot = parent_tf
        cx, cy = transform_point(
            float(p.get("xOffset", 0.0)),
            float(p.get("yOffset", 0.0)),
            px,
            py,
            prot,
        )
        ang = prot + float(p.get("angle", 0.0))
        sides = int(p.get("sides", 0))
        size = float(p.get("size", 25.0))
        is_aura = (not p.get("collidable", False)) and isinstance(p.get("aura"), dict)
        hex_c = resolve_color(p.get("color", 0), body_color_raw)
        rgba = parse_rgba(hex_c)
        if is_aura:
            fill = (rgba[0], rgba[1], rgba[2], min(rgba[3], int(round(255 * 0.3))))
            stroke = (0, 0, 0, 0)
        else:
            fill = rgba
            stroke = darken_border_rgba(rgba)

        if sides >= 3:
            local_pts = star_points(sides, size) if p.get("star") else polygon_points(sides, size)
            world_pts = [transform_point(x, y, cx, cy, ang) for (x, y) in local_pts]
            return {
                "type": "polygon",
                "points": apply_global_pts(world_pts),
                "fill": fill,
                "stroke": stroke,
                "is_aura": is_aura,
            }
        else:
            gx, gy = apply_global_pt(cx, cy)
            return {
                "type": "circle",
                "cx": gx,
                "cy": gy,
                "r": size,
                "fill": fill,
                "stroke": stroke,
                "is_aura": is_aura,
            }

    def make_barrel_cmd(b, parent_tf):
        if b.get("invisible", False):
            return None
        px, py, prot = parent_tf
        local_pts = barrel_quad_points(b)
        world_pts = [transform_point(x, y, px, py, prot) for (x, y) in local_pts]
        hex_c = resolve_color(b.get("color", 1), body_color_raw)
        rgba = parse_rgba(hex_c)
        return {
            "type": "polygon",
            "points": apply_global_pts(world_pts),
            "fill": rgba,
            "stroke": darken_border_rgba(rgba),
            "is_aura": False,
        }

    def make_turret_cmd(t):
        gx, gy = apply_global_pt(float(t.get("xOffset", 0.0)), float(t.get("yOffset", 0.0)))
        hex_c = resolve_color(t.get("color", 1), body_color_raw)
        rgba = parse_rgba(hex_c)
        return {
            "type": "circle",
            "cx": gx,
            "cy": gy,
            "r": float(t.get("baseSize", 25.0)),
            "fill": rgba,
            "stroke": darken_border_rgba(rgba),
            "is_aura": False,
        }

    def emit_mounted_children(parent_key, depth=0):
        """부모 부품(parent_key)에 매달린 자식들을 below/above로 나누어 반환합니다."""
        if depth > 6:
            return ([], [])
        parent_tf = get_mount_transform(tank, parent_key)
        children = []
        for j, p in enumerate(body_shapes):
            if get_mount_key(p) == parent_key:
                children.append(
                    (
                        int(p.get("order", 0)),
                        j,
                        bool(p.get("aboveBody", False)),
                        "part",
                        j,
                        p,
                    )
                )
        for j, b in enumerate(barrels):
            if get_mount_key(b) == parent_key and not b.get("invisible", False):
                flags = b.get("flags") or {}
                children.append(
                    (
                        int(b.get("order", 0)),
                        len(body_shapes) + j,
                        bool(flags.get("aboveBody", False)),
                        "barrel",
                        j,
                        b,
                    )
                )
        children.sort(key=lambda x: (x[0], x[1]))

        def expand(subset):
            out = []
            for _, _, _, ckind, cidx, cobj in subset:
                if ckind == "part":
                    sub_b, sub_a = emit_mounted_children(("part", cidx), depth + 1)
                    out.extend(sub_b)
                    out.append(make_part_cmd(cobj, parent_tf))
                    out.extend(sub_a)
                else:
                    cmd = make_barrel_cmd(cobj, parent_tf)
                    if cmd:
                        out.append(cmd)
            return out

        below = expand([c for c in children if not c[2]])
        above = expand([c for c in children if c[2]])
        return (below, above)

    # 1. 부모가 없는(unmounted) 최상위 부품 수집 (index.js의 fL + yL 순서)
    top_items = []
    seq = 0
    for i, p in enumerate(body_shapes):
        if get_mount_key(p) is None:
            top_items.append((int(p.get("order", 0)), seq, bool(p.get("aboveBody", False)), "part", i))
        seq += 1
    for i, b in enumerate(barrels):
        if get_mount_key(b) is None:
            flags = b.get("flags") or {}
            top_items.append((int(b.get("order", 0)), seq, bool(flags.get("aboveBody", False)), "barrel", i))
        seq += 1
    for i, t in enumerate(turrets):
        top_items.append((int(t.get("order", 0)), seq, bool(t.get("aboveBody", True)), "turret", i))
        seq += 1

    top_items.sort(key=lambda x: (x[0], x[1]))

    def emit_top_list(subset):
        for _, _, _, kind, idx in subset:
            if kind == "part":
                p = body_shapes[idx]
                sub_b, sub_a = emit_mounted_children(("part", idx))
                cmds.extend(sub_b)
                cmds.append(make_part_cmd(p, (0.0, 0.0, 0.0)))
                cmds.extend(sub_a)
            elif kind == "barrel":
                b = barrels[idx]
                if b.get("invisible", False):
                    continue
                sub_b, sub_a = emit_mounted_children(("barrel", idx))
                cmds.extend(sub_b)
                cmd = make_barrel_cmd(b, (0.0, 0.0, 0.0))
                if cmd:
                    cmds.append(cmd)
                cmds.extend(sub_a)
            elif kind == "turret":
                t = turrets[idx]
                sub_b, sub_a = emit_mounted_children(("turret", idx))
                cmds.extend(sub_b)
                cmds.append(make_turret_cmd(t))
                cmds.extend(sub_a)

    # 본체 아래 레이어
    emit_top_list([x for x in top_items if not x[2]])

    # 탱크 본체 (index.js의 CD 함수: 다각형이면 bodySize * 1.3)
    b_sides = int(body.get("sides", 0))
    b_size = float(body.get("size", 50.0))
    b_ang = float(body.get("angle", 0.0))
    b_hex = resolve_color(TEAM_COLOR_ID, body_color_raw)
    b_rgba = parse_rgba(b_hex)
    b_stroke = darken_border_rgba(b_rgba)
    if b_sides >= 3:
        eff_r = b_size * 1.3
        local_pts = star_points(b_sides, eff_r) if body.get("star") else polygon_points(b_sides, eff_r)
        world_pts = [transform_point(x, y, 0.0, 0.0, b_ang) for (x, y) in local_pts]
        cmds.append(
            {
                "type": "polygon",
                "points": apply_global_pts(world_pts),
                "fill": b_rgba,
                "stroke": b_stroke,
                "is_aura": False,
            }
        )
    else:
        cmds.append(
            {
                "type": "circle",
                "cx": 0.0,
                "cy": 0.0,
                "r": b_size,
                "fill": b_rgba,
                "stroke": b_stroke,
                "is_aura": False,
            }
        )

    # 본체 위 레이어
    emit_top_list([x for x in top_items if x[2]])
    return cmds


def compute_viewbox(cmds, fixed_radius=None):
    """
    모든 도형이 잘리지 않고 보기 좋게 들어오는 정사각형 보기 영역 (cx, cy, half_size)를 계산합니다.
    fixed_radius가 주어지면 (0, 0) 중심으로 [-fixed_radius, +fixed_radius]로 고정합니다.
    """
    if fixed_radius is not None and fixed_radius > 0:
        return (0.0, 0.0, float(fixed_radius))

    min_x, min_y = float("inf"), float("inf")
    max_x, max_y = float("-inf"), float("-inf")
    for c in cmds:
        # 완전 투명(#00000000) 도형은 크기를 잡지 않습니다.
        if c["fill"][3] == 0 and c["stroke"][3] == 0:
            continue
        if c["type"] == "circle":
            r = c["r"]
            min_x = min(min_x, c["cx"] - r)
            max_x = max(max_x, c["cx"] + r)
            min_y = min(min_y, c["cy"] - r)
            max_y = max(max_y, c["cy"] + r)
        else:
            for x, y in c["points"]:
                min_x = min(min_x, x)
                max_x = max(max_x, x)
                min_y = min(min_y, y)
                max_y = max(max_y, y)

    if not math.isfinite(min_x):
        return (0.0, 0.0, 120.0)
    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)
    half = max(105.0, 0.5 * max(max_x - min_x, max_y - min_y) * 1.12)
    return (cx, cy, half)


# ============================================================================
# SVG 생성기 (외부 라이브러리 없이 100% 순수 파이썬)
# ============================================================================

def render_svg(cmds, cx, cy, half, stroke_w, show_grid=False, bg_color="#cdcdcd", size_px=640):
    """
    그리기 명령 목록(cmds)을 깨끗한 SVG 벡터 이미지 문자열로 만듭니다.
    """
    vx = cx - half
    vy = cy - half
    vw = 2.0 * half
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size_px}" height="{size_px}" '
        f'viewBox="{vx:.2f} {vy:.2f} {vw:.2f} {vw:.2f}" stroke-linejoin="round" stroke-linecap="round">'
    ]
    # diep.io 아레나 배경색
    lines.append(f'  <rect x="{vx:.2f}" y="{vy:.2f}" width="{vw:.2f}" height="{vw:.2f}" fill="{bg_color}"/>')

    # 아레나 기본 연한 격자
    grid_step = 25.0
    gx0 = math.floor(vx / grid_step) * grid_step
    gy0 = math.floor(vy / grid_step) * grid_step
    lines.append('  <g stroke="#000000" stroke-opacity="0.08" stroke-width="1">')
    x = gx0
    while x <= vx + vw:
        lines.append(f'    <line x1="{x:.1f}" y1="{vy:.1f}" x2="{x:.1f}" y2="{vy + vw:.1f}"/>')
        x += grid_step
    y = gy0
    while y <= vy + vw:
        lines.append(f'    <line x1="{vx:.1f}" y1="{y:.1f}" x2="{vx + vw:.1f}" y2="{y:.1f}"/>')
        y += grid_step
    lines.append("  </g>")

    # 도형 그리기
    for c in cmds:
        if c["fill"][3] == 0 and c["stroke"][3] == 0:
            continue
        f_col, f_op = rgba_to_svg_color_and_opacity(c["fill"])
        s_col, s_op = rgba_to_svg_color_and_opacity(c["stroke"])
        if c["is_aura"] or s_op == 0:
            s_attr = 'stroke="none"'
        else:
            s_attr = f'stroke="{s_col}" stroke-opacity="{s_op}" stroke-width="{stroke_w:.2f}"'
        if c["type"] == "circle":
            lines.append(
                f'  <circle cx="{c["cx"]:.2f}" cy="{c["cy"]:.2f}" r="{c["r"]:.2f}" '
                f'fill="{f_col}" fill-opacity="{f_op}" {s_attr}/>'
            )
        else:
            pts_str = " ".join(f"{x:.2f},{y:.2f}" for x, y in c["points"])
            lines.append(
                f'  <polygon points="{pts_str}" fill="{f_col}" fill-opacity="{f_op}" {s_attr}/>'
            )

    # 요청 시 좌표 확인용 십자 눈금 오버레이
    if show_grid:
        lines.append('  <g stroke="#0055ff" stroke-opacity="0.45" stroke-width="1.2">')
        lines.append(f'    <line x1="{vx:.1f}" y1="0" x2="{vx + vw:.1f}" y2="0"/>')
        lines.append(f'    <line x1="0" y1="{vy:.1f}" x2="0" y2="{vy + vw:.1f}"/>')
        lines.append("  </g>")
        font_sz = max(7.0, half / 22.0)
        lines.append(f'  <g fill="#0033aa" font-family="sans-serif" font-size="{font_sz:.1f}">')
        tick = -int(half // 25) * 25
        while tick <= int(half):
            if tick != 0:
                lines.append(f'    <text x="{tick + 2}" y="{font_sz + 1}">{tick}</text>')
                lines.append(f'    <text x="3" y="{tick - 2}">{tick}</text>')
            tick += 25
        lines.append("  </g>")

    lines.append("</svg>")
    return "\n".join(lines)


# ============================================================================
# PNG 렌더링 (Windows .NET System.Drawing 고화질 안티앨리어싱 + 범용 폴백)
# ============================================================================

def render_png_windows_gdi(
    cmds,
    cx,
    cy,
    half,
    stroke_w,
    out_png,
    size_px=640,
    show_grid=False,
    compare_image=None,
    bg_color="#cdcdcd",
):
    """
    Windows에 기본 설치된 .NET System.Drawing(GDI+)을 호출해
    안티앨리어싱과 둥근 모서리 테두리(LineJoin.Round)가 적용된 고화질 PNG를 그립니다.
    compare_image가 주어지면 [원본 | 탱크 미리보기 | 반투명 겹침] 3칸 비교 이미지를 만듭니다.
    """
    payload = {
        "cmds": cmds,
        "cx": cx,
        "cy": cy,
        "half": half,
        "stroke_w": stroke_w,
        "size_px": int(size_px),
        "show_grid": bool(show_grid),
        "compare_image": os.path.abspath(compare_image) if compare_image else "",
        "bg_rgba": list(parse_rgba(bg_color)),
        "out_png": os.path.abspath(out_png),
    }

    ps_script = r'''
param([string]$DataFile)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing
$raw = Get-Content -LiteralPath $DataFile -Raw -Encoding UTF8
$d = $raw | ConvertFrom-Json

$sz = [int]$d.size_px
$cx = [double]$d.cx
$cy = [double]$d.cy
$half = [double]$d.half
$scale = $sz / (2.0 * $half)
$strokePx = [float]([double]$d.stroke_w * $scale)

function To-PxX([double]$x) { return [float](($x - ($cx - $half)) * $scale) }
function To-PxY([double]$y) { return [float](($y - ($cy - $half)) * $scale) }

function Render-TankBitmap([bool]$transparentBg, [double]$alphaMul) {
    $bmp = New-Object System.Drawing.Bitmap($sz, $sz, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
    $g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality

    if (-not $transparentBg) {
        $bg = [System.Drawing.Color]::FromArgb(255, [int]$d.bg_rgba[0], [int]$d.bg_rgba[1], [int]$d.bg_rgba[2])
        $g.Clear($bg)
        # diep.io arena light grid
        $gridPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(22, 0, 0, 0), 1.0)
        $step = 25.0
        $x0 = [Math]::Floor(($cx - $half) / $step) * $step
        for ($gx = $x0; $gx -le ($cx + $half); $gx += $step) {
            $px = To-PxX $gx
            $g.DrawLine($gridPen, $px, 0, $px, $sz)
        }
        $y0 = [Math]::Floor(($cy - $half) / $step) * $step
        for ($gy = $y0; $gy -le ($cy + $half); $gy += $step) {
            $py = To-PxY $gy
            $g.DrawLine($gridPen, 0, $py, $sz, $py)
        }
        $gridPen.Dispose()
    } else {
        $g.Clear([System.Drawing.Color]::Transparent)
    }

    foreach ($c in $d.cmds) {
        $fa = [int][Math]::Round([double]$c.fill[3] * $alphaMul)
        $sa = [int][Math]::Round([double]$c.stroke[3] * $alphaMul)
        if ($fa -le 0 -and $sa -le 0) { continue }

        $fillCol = [System.Drawing.Color]::FromArgb($fa, [int]$c.fill[0], [int]$c.fill[1], [int]$c.fill[2])
        $brush = New-Object System.Drawing.SolidBrush($fillCol)
        $pen = $null
        if (-not $c.is_aura -and $sa -gt 0) {
            $strokeCol = [System.Drawing.Color]::FromArgb($sa, [int]$c.stroke[0], [int]$c.stroke[1], [int]$c.stroke[2])
            $pen = New-Object System.Drawing.Pen($strokeCol, $strokePx)
            $pen.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
            $pen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
            $pen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
        }

        if ($c.type -eq "circle") {
            $rPx = [float]([double]$c.r * $scale)
            $xPx = (To-PxX ([double]$c.cx)) - $rPx
            $yPx = (To-PxY ([double]$c.cy)) - $rPx
            $diam = 2.0 * $rPx
            $g.FillEllipse($brush, $xPx, $yPx, $diam, $diam)
            if ($null -ne $pen) { $g.DrawEllipse($pen, $xPx, $yPx, $diam, $diam) }
        } else {
            $pts = New-Object 'System.Drawing.PointF[]' $c.points.Count
            for ($i = 0; $i -lt $c.points.Count; $i++) {
                $pts[$i] = New-Object System.Drawing.PointF((To-PxX ([double]$c.points[$i][0])), (To-PxY ([double]$c.points[$i][1])))
            }
            $g.FillPolygon($brush, $pts)
            if ($null -ne $pen) { $g.DrawPolygon($pen, $pts) }
        }
        $brush.Dispose()
        if ($null -ne $pen) { $pen.Dispose() }
    }

    if ($d.show_grid) {
        $axisPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(140, 0, 80, 255), 1.5)
        $subPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(65, 0, 80, 255), 1.0)
        $font = New-Object System.Drawing.Font("Arial", 9, [System.Drawing.FontStyle]::Bold)
        $tBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(200, 0, 40, 180))
        $ox = To-PxX 0
        $oy = To-PxY 0
        $g.DrawLine($axisPen, 0, $oy, $sz, $oy)
        $g.DrawLine($axisPen, $ox, 0, $ox, $sz)
        for ($t = -200; $t -le 200; $t += 25) {
            if ($t -eq 0) { continue }
            $tx = To-PxX $t
            $ty = To-PxY $t
            if ($tx -gt 0 -and $tx -lt $sz) {
                $g.DrawLine($subPen, $tx, 0, $tx, $sz)
                $g.DrawString([string]$t, $font, $tBrush, $tx + 2, $oy + 2)
            }
            if ($ty -gt 0 -and $ty -lt $sz) {
                $g.DrawLine($subPen, 0, $ty, $sz, $ty)
                $g.DrawString([string]$t, $font, $tBrush, $ox + 2, $ty + 2)
            }
        }
        $axisPen.Dispose(); $subPen.Dispose(); $font.Dispose(); $tBrush.Dispose()
    }

    $g.Dispose()
    return $bmp
}

$tankBmp = Render-TankBitmap $false 1.0

if ($d.compare_image -and (Test-Path -LiteralPath $d.compare_image)) {
    $origImg = [System.Drawing.Image]::FromFile($d.compare_image)
    $side = [Math]::Min($origImg.Width, $origImg.Height)
    $cropX = [int](($origImg.Width - $side) / 2)
    $cropY = [int](($origImg.Height - $side) / 2)
    $srcRect = New-Object System.Drawing.Rectangle($cropX, $cropY, $side, $side)

    # 3-panel comparison: Original | Tank Preview | 55% Tank Overlay on Original
    $pad = 12
    $hdr = 28
    $totalW = $sz * 3 + $pad * 4
    $totalH = $sz + $hdr + $pad * 2
    $outBmp = New-Object System.Drawing.Bitmap($totalW, $totalH, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $og = [System.Drawing.Graphics]::FromImage($outBmp)
    $og.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $og.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $og.Clear([System.Drawing.Color]::FromArgb(255, 32, 34, 38))

    $yTop = $hdr + $pad
    $x1 = $pad
    $x2 = $sz + $pad * 2
    $x3 = $sz * 2 + $pad * 3
    $r1 = New-Object System.Drawing.Rectangle($x1, $yTop, $sz, $sz)
    $r2 = New-Object System.Drawing.Rectangle($x2, $yTop, $sz, $sz)
    $r3 = New-Object System.Drawing.Rectangle($x3, $yTop, $sz, $sz)

    $og.DrawImage($origImg, $r1, $srcRect, [System.Drawing.GraphicsUnit]::Pixel)
    $og.DrawImage($tankBmp, $r2)
    $og.DrawImage($origImg, $r3, $srcRect, [System.Drawing.GraphicsUnit]::Pixel)
    $ghostBmp = Render-TankBitmap $true 0.55
    $og.DrawImage($ghostBmp, $r3)
    $ghostBmp.Dispose()

    $lFont = New-Object System.Drawing.Font("Arial", 13, [System.Drawing.FontStyle]::Bold)
    $lBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::White)
    $og.DrawString("Original", $lFont, $lBrush, $pad, 6)
    $og.DrawString("diep.io Tank Preview", $lFont, $lBrush, $sz + $pad * 2, 6)
    $og.DrawString("Overlay Check (55%)", $lFont, $lBrush, $sz * 2 + $pad * 3, 6)
    $lFont.Dispose(); $lBrush.Dispose()

    $outBmp.Save($d.out_png, [System.Drawing.Imaging.ImageFormat]::Png)
    $og.Dispose(); $outBmp.Dispose(); $origImg.Dispose()
} else {
    $tankBmp.Save($d.out_png, [System.Drawing.Imaging.ImageFormat]::Png)
}
$tankBmp.Dispose()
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
            raise RuntimeError(f"GDI+ 렌더링 오류:\n{res.stderr}\n{res.stdout}")
    finally:
        for fp in (data_file, ps_file):
            try:
                os.remove(fp)
            except OSError:
                pass


def write_png_raw(out_png, width, height, rgba_bytes):
    """
    외부 라이브러리 없이 순수 파이썬(zlib + struct)으로 PNG 파일을 저장합니다.
    Windows가 아닌 환경(macOS/Linux)에서 PIL도 없을 때 쓰는 안전장치입니다.
    """
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(rgba_bytes[y * stride : (y + 1) * stride])

    png = bytearray(b"\x89PNG\r\n\x1a\n")
    png.extend(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)))
    png.extend(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
    png.extend(chunk(b"IEND", b""))
    with open(out_png, "wb") as f:
        f.write(png)


def render_png_pure_python(cmds, cx, cy, half, stroke_w, out_png, size_px=384, bg_color="#cdcdcd"):
    """
    PIL과 Windows GDI+가 모두 없는 환경에서도 작동하는 순수 파이썬 PNG 폴백 렌더러입니다.
    """
    bg = parse_rgba(bg_color)
    buf = bytearray([bg[0], bg[1], bg[2], 255] * (size_px * size_px))
    scale = size_px / (2.0 * half)

    def blend(idx, col):
        sa = col[3] / 255.0
        if sa <= 0:
            return
        ia = 1.0 - sa
        buf[idx] = int(col[0] * sa + buf[idx] * ia)
        buf[idx + 1] = int(col[1] * sa + buf[idx + 1] * ia)
        buf[idx + 2] = int(col[2] * sa + buf[idx + 2] * ia)

    def pt_in_poly(px, py, pts):
        inside = False
        n = len(pts)
        j = n - 1
        for i in range(n):
            xi, yi = pts[i]
            xj, yj = pts[j]
            if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi):
                inside = not inside
            j = i
        return inside

    for c in cmds:
        if c["fill"][3] == 0:
            continue
        if c["type"] == "circle":
            cxp = (c["cx"] - (cx - half)) * scale
            cyp = (c["cy"] - (cy - half)) * scale
            rp = c["r"] * scale
            r_out = rp + 0.5 * stroke_w * scale
            r_in = max(0.0, rp - 0.5 * stroke_w * scale)
            x0 = max(0, int(cxp - r_out - 1))
            x1 = min(size_px - 1, int(cxp + r_out + 1))
            y0 = max(0, int(cyp - r_out - 1))
            y1 = min(size_px - 1, int(cyp + r_out + 1))
            for y in range(y0, y1 + 1):
                dy2 = (y - cyp) ** 2
                for x in range(x0, x1 + 1):
                    d2 = (x - cxp) ** 2 + dy2
                    if d2 <= r_in * r_in:
                        blend((y * size_px + x) * 4, c["fill"])
                    elif d2 <= r_out * r_out and not c["is_aura"]:
                        blend((y * size_px + x) * 4, c["stroke"])
        else:
            ppts = [((x - (cx - half)) * scale, (y - (cy - half)) * scale) for (x, y) in c["points"]]
            xs = [p[0] for p in ppts]
            ys = [p[1] for p in ppts]
            x0 = max(0, int(min(xs) - 1))
            x1 = min(size_px - 1, int(max(xs) + 1))
            y0 = max(0, int(min(ys) - 1))
            y1 = min(size_px - 1, int(max(ys) + 1))
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    if pt_in_poly(x + 0.5, y + 0.5, ppts):
                        blend((y * size_px + x) * 4, c["fill"])

    write_png_raw(out_png, size_px, size_px, buf)


# ============================================================================
# CLI 진입점
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="diep.io Tank Editor 공식 규칙 기반 SVG/PNG 미리보기 렌더러 (author: mstjk)"
    )
    parser.add_argument("pack_file", help="미리보기할 .diep-pack / .json 파일 경로")
    parser.add_argument("--tank-index", type=int, default=0, help="팩 안의 몇 번째 탱크를 그릴지 (기본 0)")
    parser.add_argument("--svg", help="저장할 SVG 파일 경로")
    parser.add_argument("--png", help="저장할 PNG 파일 경로")
    parser.add_argument("--size", type=int, default=640, help="이미지 가로/세로 픽셀 크기 (기본 640)")
    parser.add_argument(
        "--view",
        choices=["editor", "card"],
        default="editor",
        help="editor = 실제 게임/에디터 정방향(0도), card = 팩 카드 썸네일(-45도)",
    )
    parser.add_argument(
        "--radius",
        type=float,
        default=None,
        help="고정 시야 반지름(예: 155). 비교 이미지(--compare)와 비율을 딱 맞출 때 사용",
    )
    parser.add_argument("--grid", action="store_true", help="좌표 확인용 파란색 모눈 눈금 표시")
    parser.add_argument("--compare", help="원본 이미지 경로 (지정 시 3칸 비교 PNG 생성)")
    parser.add_argument("--bg", default="#cdcdcd", help="배경색 HEX (기본 diep.io 회색 #cdcdcd)")
    args = parser.parse_args()

    with open(args.pack_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    tanks = data.get("tanks") if isinstance(data.get("tanks"), list) else [data]
    if not tanks or args.tank_index >= len(tanks):
        print("[오류] 지정한 번호의 탱크를 찾을 수 없습니다.", file=sys.stderr)
        sys.exit(1)
    tank = tanks[args.tank_index]

    global_rot = (-math.pi / 4.0) if args.view == "card" else 0.0
    cmds = collect_draw_commands(tank, global_rot=global_rot)
    cx, cy, half = compute_viewbox(cmds, fixed_radius=args.radius)
    # live editor는 7.5 고정, card 썸네일은 max(7.5, half / 34)
    stroke_w = max(7.5, half / 34.0) if args.view == "card" else 7.5

    if args.svg:
        os.makedirs(os.path.dirname(os.path.abspath(args.svg)), exist_ok=True)
        svg_text = render_svg(cmds, cx, cy, half, stroke_w, show_grid=args.grid, bg_color=args.bg, size_px=args.size)
        with open(args.svg, "w", encoding="utf-8") as f:
            f.write(svg_text)
        print(f"[미리보기] SVG 저장됨: {args.svg}")

    if args.png:
        os.makedirs(os.path.dirname(os.path.abspath(args.png)), exist_ok=True)
        if os.name == "nt":
            render_png_windows_gdi(
                cmds,
                cx,
                cy,
                half,
                stroke_w,
                args.png,
                size_px=args.size,
                show_grid=args.grid,
                compare_image=args.compare,
                bg_color=args.bg,
            )
        else:
            render_png_pure_python(cmds, cx, cy, half, stroke_w, args.png, size_px=args.size, bg_color=args.bg)
        print(f"[미리보기] PNG 저장됨: {args.png} (viewBox 중심=({cx:.1f},{cy:.1f}), 반지름={half:.1f}, 테두리={stroke_w:.2f})")

    if not args.svg and not args.png:
        print("[안내] --svg 또는 --png 저장 경로를 하나 이상 지정해 주세요.")


if __name__ == "__main__":
    main()
