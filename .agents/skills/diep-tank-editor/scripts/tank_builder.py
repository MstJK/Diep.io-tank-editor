#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diep.io Tank Editor 탱크 빌더 (tank_builder.py)
작성자(Author / Co-Author): mstjk

이 프로그램은 무엇을 하나요?
- 사람이나 AI가 쉽게 읽고 고칠 수 있는 '설계도 파일(.spec.json)'을 받아서,
  diep.io 공식 Tank Editor(v3)에 바로 붙여넣을 수 있는 '공식 탱크 코드(.diep-pack.json)'로
  바꾸어 주는 도구입니다.
- 반대로 이미 만들어진 공식 탱크 코드를 설계도로 되돌리거나, 전체 크기를 키우고 줄이거나,
  부품 개수를 한눈에 확인하는 기능도 들어 있습니다.

알아두어야 할 점:
- diep.io 게임 안에서는 각도를 도(degree)가 아니라 라디안(radian)으로 저장합니다.
  이 스크립트가 도(예: 90도)를 라디안(예: 1.5708)으로 자동 변환해 주므로
  설계도에서는 편하게 도(angle_deg)만 쓰면 됩니다.
- 추가 라이브러리 없이 파이썬 기본 기능만으로 어디서나 바로 실행됩니다.
"""

import argparse
import copy
import json
import math
import os
import re
import sys

# ============================================================================
# 기본 상수 (diep.io 최신 클라이언트 index.js 및 diep.wasm 분석 기준)
# ============================================================================

# 기본 작성자 이름 (이 스킬을 만든 mstjk를 기본값으로 기록합니다)
DEFAULT_AUTHOR = "mstjk"

# 공식 팩 버전: 3을 써야 에디터에서 구버전 변환 경고 창이 뜨지 않습니다.
PACK_FORMAT_VERSION = 3

# 커스텀 탱크 번호 시작값: 0~99999는 게임 기본 탱크 자리이고, 100001부터 커스텀 탱크입니다.
FIRST_CUSTOM_TANK_ID = 100001

# 포신 폭 환산 상수: diep.io에서 heightMultiplier=1 일 때 포신 전체 폭은 42입니다(반폭 21).
BARREL_UNIT_WIDTH = 42.0

# 탱크 1대에 들어갈 수 있는 최대 부품 개수 (diep.wasm 공식 절대 한계)
MAX_BARRELS = 32
MAX_BODY_SHAPES = 32
MAX_TURRETS = 9
MAX_TOTAL_PIECES = 96

# 크기 프리셋 (small / medium / big, 기본값: medium)
# - small : 일반 탱크와 비슷한 아담한 크기 (0.65배, 반지름 약 95~100)
# - medium: 가장 균형이 잘 맞는 기본 크기 (1.0배, 반지름 약 140~155)
# - big   : 디테일이 또렷하게 보이는 대형 크기 (1.5배, 반지름 약 210~235)
# 주의: diep.io 포신 폭은 최대 105(42 * 2.5)까지라서, big으로 키울 때는 넓은 부위를
#       원/다각형이나 분할된 선으로 만들면 모양이 잘리지 않습니다.
DEFAULT_SIZE = "medium"
SIZE_PRESETS = {
    "small": {
        "scale": 0.65,
        "recommended_radius": 95,
        "label": "아담한 크기 (x0.65)",
    },
    "medium": {
        "scale": 1.0,
        "recommended_radius": 145,
        "label": "기본 크기 (x1.0)",
    },
    "big": {
        "scale": 1.5,
        "recommended_radius": 220,
        "label": "큰 크기 (x1.5)",
    },
}

# 퀄리티(부품 개수 예산) 프리셋 (datasaving / medium / advanced, 기본값: medium)
# - datasaving: 부품 수를 28개 이하로 줄여 JSON 용량과 렉을 최소화한 가벼운 버전
# - medium    : 부품 수 48개 이하로 용량과 표현력의 균형을 맞춘 기본 버전
# - advanced  : 정방향 기준 최대 64개(도형 32 + 포신 32)까지 아낌없이 쓰는 고퀄리티 버전
DEFAULT_QUALITY = "medium"
QUALITY_ALIASES = {
    "meduim": "medium",
    "data-saving": "datasaving",
    "data_saving": "datasaving",
}
QUALITY_PRESETS = {
    "datasaving": {
        "max_body_shapes": 14,
        "max_barrels": 14,
        "max_total": 28,
        "label": "데이터 절약 (권장 28조각 이하)",
    },
    "medium": {
        "max_body_shapes": 24,
        "max_barrels": 24,
        "max_total": 48,
        "label": "기본 균형 (권장 48조각 이하)",
    },
    "advanced": {
        "max_body_shapes": 32,
        "max_barrels": 32,
        "max_total": 64,
        "label": "고퀄리티 최대 디테일 (최대 64조각)",
    },
}

# 색상 HEX 형식 검사 정규식 (#RRGGBB 또는 투명도 포함 #RRGGBBAA)
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")


def resolve_size_preset(size_name):
    """
    크기 설정 이름(small, medium, big)을 확인해 표준 이름과 배율 정보를 돌려줍니다.
    설정이 비어 있으면 기본값인 'medium'(1.0배)을 사용합니다.
    """
    if size_name is None or str(size_name).strip() == "":
        key = DEFAULT_SIZE
    else:
        key = str(size_name).strip().lower()
    if key not in SIZE_PRESETS:
        valid = ", ".join(SIZE_PRESETS.keys())
        raise ValueError(f"알 수 없는 크기 설정(size)입니다: {size_name!r} (사용 가능: {valid})")
    return key, SIZE_PRESETS[key]


def resolve_quality_preset(quality_name):
    """
    퀄리티 설정 이름(datasaving, medium, advanced)을 확인해 목표 부품 예산을 돌려줍니다.
    설정이 비어 있으면 기본값 'medium'을 쓰고, 흔한 오타(meduim 등)도 자동으로 고쳐 줍니다.
    """
    if quality_name is None or str(quality_name).strip() == "":
        key = DEFAULT_QUALITY
    else:
        raw = str(quality_name).strip().lower()
        key = QUALITY_ALIASES.get(raw, raw)
    if key not in QUALITY_PRESETS:
        valid = ", ".join(QUALITY_PRESETS.keys())
        raise ValueError(
            f"알 수 없는 퀄리티 설정(quality)입니다: {quality_name!r} (사용 가능: {valid})"
        )
    return key, QUALITY_PRESETS[key]


def make_spec_template(name="my-tank", size=DEFAULT_SIZE, quality=DEFAULT_QUALITY, author=DEFAULT_AUTHOR):
    """
    새 탱크 작업을 바로 시작할 수 있는 표준 설계도(.spec.json) 탬플릿을 만들어 줍니다.
    size(small/medium/big)와 quality(datasaving/medium/advanced)가 미리 채워져 나옵니다.
    """
    size_key, _ = resolve_size_preset(size)
    quality_key, _ = resolve_quality_preset(quality)
    clean_name = str(name or "my-tank").strip()[:48]
    return {
        "pack_name": clean_name,
        "author": str(author or DEFAULT_AUTHOR).strip()[:48],
        "tank_id": FIRST_CUSTOM_TANK_ID,
        "tank_name": clean_name,
        "size": size_key,
        "quality": quality_key,
        "upright": True,
        "playable_gun": "hidden",
        "body": {
            "sides": 0,
            "size": 24,
            "color": "#555555",
        },
        "layers": [
            {
                "kind": "circle",
                "name": "Base Shape",
                "group": "base",
                "x": 0,
                "y": 0,
                "r": 120,
                "color": "#e0e0e0",
            }
        ],
    }


# ============================================================================
# 수학 및 형식 보조 함수들
# ============================================================================

def deg_to_rad(deg):
    """
    사람이 이해하기 쉬운 '도(예: 90도)'를 게임이 쓰는 '라디안'으로 바꿉니다.

    주의할 점:
    - 각도가 너무 커지면(예: 36000도) 검증에서 거부될 수 있어서,
      먼저 -180도 ~ +180도 사이로 깔끔하게 정리한 뒤 라디안으로 바꿉니다.
    """
    norm = ((float(deg) + 180.0) % 360.0) - 180.0
    return round(math.radians(norm), 6)


def rad_to_deg(rad):
    """
    게임 코드의 '라디안' 각도를 사람이 보기 쉬운 '도(°)'로 바꿉니다.
    """
    deg = math.degrees(float(rad))
    norm = ((deg + 180.0) % 360.0) - 180.0
    return round(norm, 2)


def clamp(val, lo, hi):
    """
    숫자 val이 최소값 lo보다 작아지거나 최대값 hi보다 커지지 않게 막아 줍니다.
    게임에서 허용 범위를 넘기면 탱크 불러오기가 실패하기 때문에 안전장치로 사용합니다.
    """
    return max(lo, min(hi, val))


def round_num(val, digits=2):
    """
    소수점 아래를 깔끔하게 정리합니다.
    예: 12.0000000001 -> 12, 12.345 -> 12.35
    NaN이나 무한대(Infinity)가 JSON에 들어가면 게임이 에러를 내므로 여기서 차단합니다.
    """
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"유한한 숫자가 아닙니다: {val!r}")
    r = round(f, digits)
    if r == 0.0:
        return 0
    if abs(r - round(r)) < 1e-9:
        return int(round(r))
    return r


def normalize_color(color, default=1):
    """
    색상 값이 diep.io 규칙에 맞는지 확인하고 정리합니다.

    알아두어야 할 점:
    - 숫자 0~27은 게임 기본 색연필 번호입니다 (27은 팀 색상).
    - 문자열은 '#ff0000' (6자리) 또는 '#ff000080' (뒤에 2자리가 투명도) 형식만 됩니다.
    - 'red' 같은 영단어나 'rgb(...)'는 게임이 읽지 못하므로 반드시 HEX로 적어야 합니다.
    """
    if color is None:
        return default
    if isinstance(color, int) and not isinstance(color, bool):
        if 0 <= color <= 27:
            return color
        raise ValueError(f"팔레트 색상 번호는 0~27 사이여야 합니다: {color}")
    if isinstance(color, str):
        c = color.strip()
        if HEX_COLOR_RE.match(c):
            return c.lower()
        raise ValueError(
            f"잘못된 색상 코드입니다: {color!r} ('#rrggbb' 또는 '#rrggbbaa' 형식을 쓰세요)"
        )
    raise ValueError(f"지원하지 않는 색상 타입입니다: {color!r}")


def make_editor_meta(name="", group=""):
    """
    Tank Editor 왼쪽 레이어 목록에 표시할 이름(name)과 묶음(group) 정보를 만듭니다.
    이름과 그룹은 각각 48글자를 넘으면 안 되어 자동으로 잘라 줍니다.
    """
    n = str(name or "").strip()[:48]
    g = str(group or "").strip()[:48]
    meta = {}
    if g:
        meta["group"] = g
    if n:
        meta["name"] = n
    return meta if meta else None


# ============================================================================
# 직관적인 도형 설계 -> 공식 diep.io JSON 부품 변환 함수들
# ============================================================================

def build_body_shape(
    sides,
    x,
    y,
    size,
    color,
    angle_deg=0.0,
    star=False,
    above_body=True,
    order=0,
    fixed_rotation=False,
    spin_speed=0.0,
    mount_part=-1,
    mount_barrel=-1,
    mount_turret=-1,
    name="",
    group="",
):
    """
    원, 정다각형, 별 모양 부품(bodyShapes 항목 1개)을 공식 JSON 형태로 만듭니다.

    초등학생도 이해하는 핵심 설명:
    - sides가 0이면 동그라미, 3이면 세모, 4면 네모, 5면 오각형... 최대 18각형까지 됩니다.
    - star가 True면 뾰족한 별 모양이 됩니다(세모 이상일 때만 적용).
    - (x, y)는 도화지 중심(0, 0)에서 얼마나 떨어져 있는지입니다.
      x가 +면 오른쪽, -면 왼쪽 / y가 -면 위쪽, +면 아래쪽입니다.
    - size는 반지름 크기(1~400)입니다.
    - fixed_rotation이 True면 탱크가 마우스를 따라 돌아도 이 부품은 똑바로 서 있습니다.
    - mount_part가 0이면 0번 부품에 딱 붙어서 함께 움직입니다.
    """
    s_int = int(round(sides))
    if s_int < 3:
        s_int = 0
    s_int = int(clamp(s_int, 0, 18))

    part = {
        "sides": s_int,
        "star": bool(star) if s_int >= 3 else False,
        "size": round_num(clamp(float(size), 1.0, 400.0), 2),
        "xOffset": round_num(clamp(float(x), -800.0, 800.0), 2),
        "yOffset": round_num(clamp(float(y), -800.0, 800.0), 2),
        "angle": deg_to_rad(angle_deg),
        "spinSpeed": round_num(clamp(float(spin_speed), -0.5, 0.5), 4),
        "fixedRotation": bool(fixed_rotation),
        "collidable": False,
        "aboveBody": bool(above_body),
        "staysVisible": False,
        "order": int(clamp(int(order), -4096, 4096)),
        "color": normalize_color(color, default=0),
        "mount": int(mount_barrel),
        "mountTurret": int(mount_turret),
        "mountPart": int(mount_part),
    }
    meta = make_editor_meta(name, group)
    if meta:
        part["editor"] = meta
    return part


def build_decorative_barrel_from_center(
    cx,
    cy,
    length,
    base_w,
    tip_w,
    angle_deg,
    color,
    above_body=True,
    order=0,
    mount_part=-1,
    name="",
    group="",
):
    """
    중심 좌표 (cx, cy), 길이(length), 밑변 폭(base_w), 끝변 폭(tip_w), 각도(angle_deg)를 받아
    장식용 포신(bulletType: 'none') JSON을 만들어 줍니다.

    왜 이 함수가 필요할까요?
    - diep.io의 포신은 중심 (cx, cy)로 저장되지 않고,
      포신 방향 거리(startDistance)와 수직 이동 거리(offset)로 저장됩니다.
    - 이 함수가 삼각함수(cos, sin)로 자동 계산해 주므로,
      우리는 그냥 원하는 위치 (cx, cy)에 네모나 사다리꼴을 놓기만 하면 됩니다.

    주의할 점:
    - 포신 길이(length)는 최소 1, 최대 500이어야 합니다(0이면 게임이 투명 처리해 버립니다).
    - 포신 폭(base_w, tip_w)은 최소 2.1, 최대 105 (42 * 2.5) 안으로 자동 보정됩니다.
    """
    length_clamped = clamp(float(length), 1.0, 500.0)
    base_w_clamped = clamp(float(base_w), 0.5, BARREL_UNIT_WIDTH * 2.5)
    tip_w_clamped = clamp(float(tip_w), 0.5, BARREL_UNIT_WIDTH * 2.5)

    rad = deg_to_rad(angle_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)

    # 밑변 중심 (bx, by) = 전체 중심 (cx, cy)에서 포신 반대 방향으로 길이의 절반만큼 뒤로 이동
    bx = float(cx) - 0.5 * length_clamped * cos_a
    by = float(cy) - 0.5 * length_clamped * sin_a

    # (bx, by)를 포신 방향 단위벡터 (cos, sin)과 수직 단위벡터 (-sin, cos)에 투영
    start_dist = bx * cos_a + by * sin_a
    offset = -bx * sin_a + by * cos_a

    height_mult = clamp(base_w_clamped / BARREL_UNIT_WIDTH, 0.01, 2.5)
    muzzle_scale = clamp(tip_w_clamped / base_w_clamped, 0.01, 100.0)
    # 끝변 실제 폭이 2.5배를 넘지 않도록 한 번 더 안전장치 적용
    if height_mult * muzzle_scale > 2.5:
        muzzle_scale = 2.5 / height_mult

    barrel = {
        "angle": rad,
        "addFinalAngle": 0,
        "offset": round_num(clamp(offset, -1000.0, 1000.0), 2),
        "distance": round_num(length_clamped, 2),
        "startDistance": round_num(clamp(start_dist, -1000.0, 1000.0), 2),
        "heightMultiplier": round_num(height_mult, 4),
        "muzzleScale": round_num(muzzle_scale, 4),
        "mount": -1,
        "mountTurret": -1,
        "mountPart": int(mount_part),
        "bulletType": "none",
        "projectile": -1,
        "order": int(clamp(int(order), -4096, 4096)),
        "color": normalize_color(color, default=1),
        "flags": {
            "aboveBody": bool(above_body),
            "forceFire": False,
            "firesOnSecondary": False,
            "firesOnDeath": False,
            "holdsRaised": False,
        },
    }
    meta = make_editor_meta(name, group)
    if meta:
        barrel["editor"] = meta
    return barrel


def build_decorative_barrel_from_segment(
    x1,
    y1,
    x2,
    y2,
    w1,
    w2,
    color,
    above_body=True,
    order=0,
    mount_part=-1,
    name="",
    group="",
):
    """
    시작점 (x1, y1)에서 끝점 (x2, y2)까지 선/띠 모양 포신을 바로 연결해 만듭니다.

    언제 쓰면 좋나요?
    - 눈썹, 턱선, 옷깃, 이빨, 대각선 무늬처럼 "여기서 저기까지 선을 긋고 싶을 때"
      각도와 길이를 일일이 계산하지 않고 두 좌표만 찍으면 됩니다.
    - w1은 시작점 굵기, w2는 끝점 굵기입니다. w1과 w2를 다르게 주면 끝이 뾰족한 선도 됩니다.
    """
    dx = float(x2) - float(x1)
    dy = float(y2) - float(y1)
    length = math.hypot(dx, dy)
    if length < 1.0:
        # 길이가 1보다 짧으면 게임 규칙(distance >= 1)에 걸리므로 최소 길이 1로 맞춥니다.
        length = 1.0
        angle_deg = 0.0
    else:
        angle_deg = math.degrees(math.atan2(dy, dx))
    cx = 0.5 * (float(x1) + float(x2))
    cy = 0.5 * (float(y1) + float(y2))
    return build_decorative_barrel_from_center(
        cx=cx,
        cy=cy,
        length=length,
        base_w=w1,
        tip_w=w2,
        angle_deg=angle_deg,
        color=color,
        above_body=above_body,
        order=order,
        mount_part=mount_part,
        name=name,
        group=group,
    )


def build_turret_circle(x, y, r, color, above_body=True, order=0, name="", group=""):
    """
    자동 포탑(turrets)의 동그란 받침대를 장식용 원으로 만듭니다.

    주의할 점:
    - 자동 포탑은 다른 부품(mountPart)에 묶을 수 없어서, 탱크가 회전할 때 같이 돌아갑니다.
    - 그래서 upright(정방향 고정) 얼굴 그림에서는 (0, 0) 정중앙이 아니면 쓰지 않는 것이 좋습니다.
    """
    turret = {
        "xOffset": round_num(clamp(float(x), -800.0, 800.0), 2),
        "yOffset": round_num(clamp(float(y), -800.0, 800.0), 2),
        "baseSize": round_num(clamp(float(r), 1.0, 300.0), 2),
        "range": 0,
        "angle": 0,
        "arc": 0,
        "controllable": False,
        "aboveBody": bool(above_body),
        "order": int(clamp(int(order), -4096, 4096)),
        "color": normalize_color(color, default=1),
    }
    meta = make_editor_meta(name, group)
    if meta:
        turret["editor"] = meta
    return turret


def build_playable_gun_barrel(mode="hidden", order=-100):
    """
    그림 탱크로도 실제 게임에서 총알을 쏘며 놀고 싶을 때 넣어 주는 기본 전투 포신입니다.
    - mode == 'hidden': 화면에는 안 보이지만(invisible: true) 마우스 방향으로 총알이 나갑니다.
    - mode == 'visible': 본체 뒤쪽(aboveBody: false)으로 기본 회색 포신 1개가 보입니다.
    """
    return {
        "angle": 0,
        "addFinalAngle": 0,
        "offset": 0,
        "distance": 95,
        "startDistance": 0,
        "heightMultiplier": 1,
        "muzzleScale": 1,
        "mount": -1,
        "mountTurret": -1,
        "mountPart": -1,
        "bulletType": "bullet",
        "projectile": 0,
        "order": int(order),
        "damageMultiplier": 1,
        "penetrationMultiplier": 1,
        "speedMultiplier": 1,
        "bulletSizeMultiplier": 1,
        "numBullets": 1,
        "reloadMultiplier": 1,
        "spreadMultiplier": 1,
        "lifetime": -1,
        "recoilMultiplier": 1,
        "knockbackMultiplier": 1,
        "initialVelocityMultiplier": 1,
        "delay": 0,
        "color": 1,
        "invisible": (mode == "hidden"),
        "flags": {
            "aboveBody": False,
            "forceFire": False,
            "firesOnSecondary": False,
            "firesOnDeath": False,
            "holdsRaised": False,
        },
        "editor": {"name": "Playable Gun", "group": "gameplay"},
    }


def make_default_bullet_projectile():
    """
    기본 총알 발사체 정의를 만듭니다. playable_gun이 켜졌을 때 projectiles[0]으로 들어갑니다.
    """
    return {
        "name": "Bullet",
        "base": "bullet",
        "sides": -1,
        "star": False,
        "spin": 0,
        "spinFlipsOnSecondary": False,
        "color": 27,
        "burst": {"onSecondary": False, "onDestroyed": False, "onExpire": False},
        "drone": {
            "idle": "hover",
            "controllable": True,
            "repel": True,
            "keepDistanceMin": 0,
            "keepDistanceMax": 0,
        },
        "parts": [],
        "barrels": [],
        "turrets": [],
    }


# ============================================================================
# 좌우 대칭(mirror_x) 확장 및 전체 스케일 조정 함수
# ============================================================================

def mirror_layer_x(layer):
    """
    mirror_x: true가 켜진 레이어의 좌우 대칭 복사본을 만듭니다.
    예: 왼쪽 눈만 그려 두고 mirror_x: true를 켜면 오른쪽 눈이 자동으로 생깁니다.
    """
    m = copy.deepcopy(layer)
    m["mirror_x"] = False
    if m.get("name"):
        m["name"] = f"{m['name']} (R)"
    kind = m["kind"]

    if kind in ("circle", "polygon", "star", "turret_circle"):
        m["x"] = -float(m.get("x", 0))
        if "angle_deg" in m:
            # 좌우 반전 시 각도는 (180 - angle)이 됩니다 (diep.io의 zL 함수와 동일한 공식).
            m["angle_deg"] = ((180.0 - float(m["angle_deg"]) + 180.0) % 360.0) - 180.0
    elif kind in ("rect", "trapezoid"):
        m["x"] = -float(m.get("x", 0))
        ang = float(m.get("angle_deg", 0))
        m["angle_deg"] = ((180.0 - ang + 180.0) % 360.0) - 180.0
    elif kind == "segment":
        m["x1"] = -float(m["x1"])
        m["x2"] = -float(m["x2"])
    return m


def scale_layer(layer, factor, shift_x=0.0, shift_y=0.0):
    """
    레이어 1개의 위치와 크기에 배율(factor)과 평행 이동(shift_x, shift_y)을 적용합니다.
    """
    out = copy.deepcopy(layer)
    kind = out["kind"]
    if kind in ("circle", "polygon", "star", "turret_circle"):
        out["x"] = float(out.get("x", 0)) * factor + shift_x
        out["y"] = float(out.get("y", 0)) * factor + shift_y
        out["r"] = float(out.get("r", 20)) * factor
    elif kind == "rect":
        out["x"] = float(out.get("x", 0)) * factor + shift_x
        out["y"] = float(out.get("y", 0)) * factor + shift_y
        out["w"] = float(out.get("w", 20)) * factor
        out["h"] = float(out.get("h", 20)) * factor
    elif kind == "trapezoid":
        out["x"] = float(out.get("x", 0)) * factor + shift_x
        out["y"] = float(out.get("y", 0)) * factor + shift_y
        out["length"] = float(out.get("length", 20)) * factor
        out["base_w"] = float(out.get("base_w", 20)) * factor
        out["tip_w"] = float(out.get("tip_w", 20)) * factor
    elif kind == "segment":
        out["x1"] = float(out["x1"]) * factor + shift_x
        out["y1"] = float(out["y1"]) * factor + shift_y
        out["x2"] = float(out["x2"]) * factor + shift_x
        out["y2"] = float(out["y2"]) * factor + shift_y
        out["w1"] = float(out.get("w1", 10)) * factor
        out["w2"] = float(out.get("w2", out.get("w1", 10))) * factor
    return out


# ============================================================================
# 메인 컴파일러: 설계도(.spec.json) -> 공식 diep.io v3 팩 JSON
# ============================================================================

def compile_spec_to_pack(
    spec,
    cli_scale=1.0,
    cli_size=None,
    cli_quality=None,
    strict_quality=False,
    report_notes=None,
):
    """
    설계도 딕셔너리(spec)를 diep.io 공식 v3 Blueprint Pack JSON으로 변환합니다.

    알아두어야 할 점:
    - size 프리셋('small'=0.65배, 'medium'=1.0배, 'big'=1.5배)을 지정하면
      모든 좌표와 도형 크기가 비율에 맞춰 자동 조절됩니다(기본값 'medium').
    - quality 프리셋('datasaving'<=28, 'medium'<=48, 'advanced'<=64)에 맞춰
      부품 수가 목표 예산을 넘으면 안내 메시지를 띄워 줍니다(기본값 'medium').
    - upright: true (기본값)일 때는 bodyShapes[0]을 fixedRotation: true 앵커로 만듭니다.
      anchor 설정이 있으면 그 도형(예: 원형 배경)을 0번 앵커로 쓰고,
      없으면 보이지 않는 크기 1짜리 투명 원('#00000000')을 0번 앵커로 자동 생성합니다.
    - 이후 layers 목록의 도형들은 위에서 아래로 적은 순서대로 order=1, 2, 3... 번호를 받아
      차곡차곡 쌓입니다. 나중에 적은 레이어가 더 앞(위)에 그려집니다!
    """
    pack_name = str(spec.get("pack_name") or spec.get("tank_name") or "Custom Art Pack")[:64]
    author = str(spec.get("author") or DEFAULT_AUTHOR)[:48]
    tank_id = int(spec.get("tank_id", FIRST_CUSTOM_TANK_ID))
    if tank_id < FIRST_CUSTOM_TANK_ID:
        raise ValueError(
            f"커스텀 탱크 ID는 {FIRST_CUSTOM_TANK_ID} 이상이어야 합니다 (현재: {tank_id})"
        )
    tank_name = str(spec.get("tank_name") or pack_name)[:48]
    upright = bool(spec.get("upright", True))

    # 크기(size) 및 퀄리티(quality) 프리셋 해석 (CLI 옵션이 있으면 설계도 값보다 우선)
    size_key, size_cfg = resolve_size_preset(cli_size if cli_size is not None else spec.get("size"))
    quality_key, quality_cfg = resolve_quality_preset(
        cli_quality if cli_quality is not None else spec.get("quality")
    )
    total_scale = float(size_cfg["scale"]) * float(spec.get("scale", 1.0)) * float(cli_scale)
    shift_x = float(spec.get("shift_x", 0.0)) * float(size_cfg["scale"])
    shift_y = float(spec.get("shift_y", 0.0)) * float(size_cfg["scale"])

    # 본체(body) 설정: 크기 프리셋에 맞춰 본체 반지름도 함께 조절(1~67 안전 범위 유지)
    body_cfg = spec.get("body") or {}
    body_sides = int(body_cfg.get("sides", 0))
    if body_sides < 3:
        body_sides = 0
    body_sides = int(clamp(body_sides, 0, 18))
    raw_body_size = float(body_cfg.get("size", 50))
    scaled_body_size = raw_body_size if body_cfg.get("keep_size") else raw_body_size * total_scale
    body_obj = {
        "sides": body_sides,
        "star": bool(body_cfg.get("star", False)) if body_sides >= 3 else False,
        "angle": deg_to_rad(body_cfg.get("angle_deg", 0)),
        "size": round_num(clamp(scaled_body_size, 1.0, 67.0), 2),
        "spinSpeed": round_num(clamp(float(body_cfg.get("spin_speed", 0)), -0.5, 0.5), 4),
        "color": normalize_color(body_cfg.get("color", 27), default=27),
    }

    body_shapes = []
    barrels = []
    turrets = []
    projectiles = []

    # 정방향 고정(upright) 모드라면 0번 앵커 부품을 가장 먼저 배치합니다.
    anchor_index = -1
    if upright:
        anchor_cfg = spec.get("anchor")
        if anchor_cfg:
            a_r = float(anchor_cfg.get("r", anchor_cfg.get("size", 1))) * total_scale
            a_x = float(anchor_cfg.get("x", 0)) * total_scale + shift_x
            a_y = float(anchor_cfg.get("y", 0)) * total_scale + shift_y
            anchor_part = build_body_shape(
                sides=anchor_cfg.get("sides", 0),
                x=a_x,
                y=a_y,
                size=a_r,
                color=anchor_cfg.get("color", "#00000000"),
                angle_deg=anchor_cfg.get("angle_deg", 0),
                star=anchor_cfg.get("star", False),
                above_body=bool(anchor_cfg.get("above_body", True)),
                order=0,
                fixed_rotation=True,
                spin_speed=0,
                mount_part=-1,
                name=anchor_cfg.get("name", "Upright Anchor"),
                group=anchor_cfg.get("group", "base"),
            )
        else:
            # 별도 배경 원이 없으면 보이지 않는 1크기 투명 원으로 앵커를 만듭니다.
            anchor_part = build_body_shape(
                sides=0,
                x=0,
                y=0,
                size=1,
                color="#00000000",
                angle_deg=0,
                star=False,
                above_body=True,
                order=0,
                fixed_rotation=True,
                spin_speed=0,
                mount_part=-1,
                name="Upright Anchor",
                group="base",
            )
        body_shapes.append(anchor_part)
        anchor_index = 0

    # 선택적 전투 포신(playable_gun) 처리: 'hidden', 'visible', 'none'
    playable_gun = str(spec.get("playable_gun", "none")).lower()
    if playable_gun in ("hidden", "visible"):
        projectiles.append(make_default_bullet_projectile())
        barrels.append(build_playable_gun_barrel(mode=playable_gun, order=-100))

    # mirror_x가 켜진 레이어들을 먼저 펼쳐서 전체 순서 리스트를 만듭니다.
    expanded_layers = []
    for raw_layer in spec.get("layers", []):
        if raw_layer.get("disabled"):
            continue
        expanded_layers.append(raw_layer)
        if raw_layer.get("mirror_x"):
            expanded_layers.append(mirror_layer_x(raw_layer))

    # 레이어를 차례대로 공식 부품으로 변환합니다.
    # order 번호를 1부터 1씩 증가시켜 겹침 순서를 명확히 보장합니다.
    clamped_wide_barrels = []
    max_barrel_w = BARREL_UNIT_WIDTH * 2.5
    order_counter = 1
    for layer in expanded_layers:
        ly = scale_layer(layer, total_scale, shift_x, shift_y)
        kind = ly.get("kind")
        name = ly.get("name", "")
        group = ly.get("group", "")
        color = ly.get("color", 0)

        # big 크기 등에서 포신 폭이 최대치(105)를 넘어 잘리는지 미리 기록해 둡니다.
        if kind == "rect" and float(ly.get("h", 0)) > max_barrel_w + 0.01:
            clamped_wide_barrels.append((name or "rect", round(float(ly["h"]), 1)))
        elif kind == "trapezoid" and max(float(ly.get("base_w", 0)), float(ly.get("tip_w", 0))) > max_barrel_w + 0.01:
            clamped_wide_barrels.append((name or "trapezoid", round(max(float(ly["base_w"]), float(ly["tip_w"])), 1)))
        elif kind == "segment" and max(float(ly.get("w1", 0)), float(ly.get("w2", ly.get("w1", 0)))) > max_barrel_w + 0.01:
            clamped_wide_barrels.append((name or "segment", round(max(float(ly["w1"]), float(ly.get("w2", ly["w1"]))), 1)))

        # upright 모드에서는 기본적으로 앵커(0번)에 연결합니다.
        # behind_anchor가 True면 앵커 바로 뒤에, 아니면 앵커 위에 그립니다.
        mount_to_anchor = bool(ly.get("mount_to_anchor", upright))
        m_part = anchor_index if (upright and mount_to_anchor and anchor_index >= 0) else -1
        if m_part >= 0:
            above_body = not bool(ly.get("behind_anchor", False))
        else:
            above_body = bool(ly.get("above_body", True))

        # 사용자가 명시한 order가 있으면 쓰고, 없으면 자동 순번을 사용합니다.
        order_val = int(ly["order"]) if "order" in ly else order_counter
        order_counter += 1

        if kind == "circle":
            body_shapes.append(
                build_body_shape(
                    sides=0,
                    x=ly.get("x", 0),
                    y=ly.get("y", 0),
                    size=ly["r"],
                    color=color,
                    angle_deg=0,
                    star=False,
                    above_body=above_body,
                    order=order_val,
                    fixed_rotation=bool(ly.get("fixed_rotation", False)),
                    mount_part=m_part,
                    name=name,
                    group=group,
                )
            )
        elif kind == "polygon":
            body_shapes.append(
                build_body_shape(
                    sides=ly.get("sides", 4),
                    x=ly.get("x", 0),
                    y=ly.get("y", 0),
                    size=ly["r"],
                    color=color,
                    angle_deg=ly.get("angle_deg", 0),
                    star=False,
                    above_body=above_body,
                    order=order_val,
                    fixed_rotation=bool(ly.get("fixed_rotation", False)),
                    mount_part=m_part,
                    name=name,
                    group=group,
                )
            )
        elif kind == "star":
            body_shapes.append(
                build_body_shape(
                    sides=ly.get("sides", 5),
                    x=ly.get("x", 0),
                    y=ly.get("y", 0),
                    size=ly["r"],
                    color=color,
                    angle_deg=ly.get("angle_deg", 0),
                    star=True,
                    above_body=above_body,
                    order=order_val,
                    fixed_rotation=bool(ly.get("fixed_rotation", False)),
                    mount_part=m_part,
                    name=name,
                    group=group,
                )
            )
        elif kind == "rect":
            # w는 angle_deg 방향 길이, h는 수직 방향 두께입니다.
            barrels.append(
                build_decorative_barrel_from_center(
                    cx=ly.get("x", 0),
                    cy=ly.get("y", 0),
                    length=ly["w"],
                    base_w=ly["h"],
                    tip_w=ly["h"],
                    angle_deg=ly.get("angle_deg", 0),
                    color=color,
                    above_body=above_body,
                    order=order_val,
                    mount_part=m_part,
                    name=name,
                    group=group,
                )
            )
        elif kind == "trapezoid":
            barrels.append(
                build_decorative_barrel_from_center(
                    cx=ly.get("x", 0),
                    cy=ly.get("y", 0),
                    length=ly["length"],
                    base_w=ly["base_w"],
                    tip_w=ly["tip_w"],
                    angle_deg=ly.get("angle_deg", 0),
                    color=color,
                    above_body=above_body,
                    order=order_val,
                    mount_part=m_part,
                    name=name,
                    group=group,
                )
            )
        elif kind == "segment":
            barrels.append(
                build_decorative_barrel_from_segment(
                    x1=ly["x1"],
                    y1=ly["y1"],
                    x2=ly["x2"],
                    y2=ly["y2"],
                    w1=ly.get("w1", 10),
                    w2=ly.get("w2", ly.get("w1", 10)),
                    color=color,
                    above_body=above_body,
                    order=order_val,
                    mount_part=m_part,
                    name=name,
                    group=group,
                )
            )
        elif kind == "turret_circle":
            turrets.append(
                build_turret_circle(
                    x=ly.get("x", 0),
                    y=ly.get("y", 0),
                    r=ly["r"],
                    color=color,
                    above_body=bool(ly.get("above_body", True)),
                    order=order_val,
                    name=name,
                    group=group,
                )
            )
        else:
            raise ValueError(f"알 수 없는 레이어 종류(kind)입니다: {kind!r}")

    # 부품 개수 한계 사전 안내 (엔진 절대 한계)
    if len(body_shapes) > MAX_BODY_SHAPES:
        raise ValueError(
            f"bodyShapes 개수가 최대치({MAX_BODY_SHAPES})를 넘었습니다: 현재 {len(body_shapes)}개. "
            "일부 도형을 줄이거나 rect/trapezoid/segment(포신)로 옮겨 주세요."
        )
    if len(barrels) > MAX_BARRELS:
        raise ValueError(
            f"barrels 개수가 최대치({MAX_BARRELS})를 넘었습니다: 현재 {len(barrels)}개. "
            "일부 선/사각형을 줄이거나 circle/polygon(도형)으로 대체해 주세요."
        )
    if len(turrets) > MAX_TURRETS:
        raise ValueError(
            f"turrets 개수가 최대치({MAX_TURRETS})를 넘었습니다: 현재 {len(turrets)}개."
        )

    # 선택한 퀄리티(datasaving / medium / advanced) 예산과 크기 보정 안내 기록
    total_count = len(body_shapes) + len(barrels) + len(turrets)
    notes = []
    notes.append(
        f"프리셋 적용: size={size_key} ({size_cfg['label']}, 총 배율 x{round_num(total_scale, 3)}), "
        f"quality={quality_key} ({quality_cfg['label']}, 현재 {total_count}조각)"
    )
    if total_count > quality_cfg["max_total"]:
        msg = (
            f"선택한 퀄리티 '{quality_key}' 목표치({quality_cfg['max_total']}조각 이하)보다 "
            f"현재 조각 수({total_count}개)가 많습니다. 불필요한 부품을 줄이거나 quality를 올려 주세요."
        )
        if strict_quality:
            raise ValueError(msg)
        notes.append(f"[주의] {msg}")
    if clamped_wide_barrels:
        names_preview = ", ".join(f"{n}({w}->105)" for n, w in clamped_wide_barrels[:4])
        notes.append(
            f"[참고] 포신 최대 폭(105)을 넘어 자동 보정된 레이어가 있습니다: {names_preview}"
        )
    if isinstance(report_notes, list):
        report_notes.extend(notes)

    # 탱크 완성 객체
    tank_obj = {
        "id": tank_id,
        "name": tank_name,
        "minLevel": int(clamp(int(spec.get("min_level", 1)), 1, 120)),
        "body": body_obj,
        "baseHealth": int(spec.get("base_health", 50)),
        "baseBodyDamage": int(spec.get("base_body_damage", 5)),
        "speedMultiplier": round_num(spec.get("speed_multiplier", 1), 3),
        "zoomMultiplier": round_num(spec.get("zoom_multiplier", 1), 3),
        "scopeDistance": int(spec.get("scope_distance", 0)),
        "helpText": str(spec.get("help_text", ""))[:80],
        "knockbackMultiplier": round_num(spec.get("knockback_multiplier", 1), 3),
        "projectiles": projectiles,
        "invisibility": {
            "enabled": False,
            "gain": 0.03076923076923077,
            "revealDistance": 0,
            "lossOnHit": 0.05,
        },
        "statsMaxLevel": spec.get("stats_max_level", [7, 7, 7, 7, 7, 7, 7, 7]),
        "upgradesFrom": spec.get("upgrades_from", [0]),
        "advancesInto": spec.get("advances_into", []),
        "barrels": barrels,
        "bodyShapes": body_shapes,
        "turrets": turrets,
    }

    pack = {
        "version": PACK_FORMAT_VERSION,
        "name": pack_name,
        "author": author,
        "tanks": [tank_obj],
    }

    # 선택적으로 스타터 탱크 지정 가능 (기본값은 Basic 탱크에서 업그레이드 + Play 버튼 즉시 스폰)
    if spec.get("is_starter", False):
        pack["starters"] = [tank_id]

    return pack


# ============================================================================
# 역변환 및 조회 기능 (기존 팩 수정 시 활용)
# ============================================================================

def decompile_pack_to_spec(pack, tank_index=0):
    """
    이미 만들어진 공식 diep.io 팩 JSON을 다시 편집하기 쉬운 설계도(.spec.json)로 바꿉니다.
    사용자가 기존 탱크 코드를 주고 "여기서 모자만 빨간색으로 바꿔줘"라고 할 때 유용합니다.
    """
    tanks = pack.get("tanks") if isinstance(pack.get("tanks"), list) else [pack]
    if not tanks or tank_index >= len(tanks):
        raise ValueError("변환할 탱크를 찾을 수 없습니다.")
    t = tanks[tank_index]
    body = t.get("body") or {}
    body_shapes = t.get("bodyShapes") or []
    barrels = t.get("barrels") or []
    turrets = t.get("turrets") or []

    # 0번 bodyShape가 fixedRotation이면 upright 모드로 인식합니다.
    upright = bool(body_shapes and body_shapes[0].get("fixedRotation", False))
    anchor = None
    start_bs = 0
    if upright:
        a = body_shapes[0]
        anchor = {
            "sides": a.get("sides", 0),
            "star": bool(a.get("star", False)),
            "x": a.get("xOffset", 0),
            "y": a.get("yOffset", 0),
            "r": a.get("size", 1),
            "angle_deg": rad_to_deg(a.get("angle", 0)),
            "color": a.get("color", "#00000000"),
            "name": (a.get("editor") or {}).get("name", "Upright Anchor"),
            "group": (a.get("editor") or {}).get("group", "base"),
        }
        start_bs = 1

    items = []
    for idx in range(start_bs, len(body_shapes)):
        p = body_shapes[idx]
        ed = p.get("editor") or {}
        sides = int(p.get("sides", 0))
        star = bool(p.get("star", False))
        kind = "circle" if sides < 3 else ("star" if star else "polygon")
        entry = {
            "kind": kind,
            "name": ed.get("name", f"Part {idx}"),
            "group": ed.get("group", ""),
            "x": p.get("xOffset", 0),
            "y": p.get("yOffset", 0),
            "r": p.get("size", 25),
            "color": p.get("color", 0),
            "order": p.get("order", 0),
        }
        if sides >= 3:
            entry["sides"] = sides
            entry["angle_deg"] = rad_to_deg(p.get("angle", 0))
        if upright and p.get("mountPart", -1) == 0:
            if not p.get("aboveBody", False):
                entry["behind_anchor"] = True
        else:
            entry["mount_to_anchor"] = False
            entry["above_body"] = bool(p.get("aboveBody", False))
        items.append((entry["order"], 0, idx, entry))

    playable_gun = "none"
    for idx, b in enumerate(barrels):
        if b.get("bulletType", "bullet") != "none":
            if b.get("invisible"):
                playable_gun = "hidden"
            else:
                playable_gun = "visible"
            continue
        ed = b.get("editor") or {}
        rad = float(b.get("angle", 0))
        dist = float(b.get("distance", 95))
        sdist = float(b.get("startDistance", 0))
        off = float(b.get("offset", 0))
        hm = float(b.get("heightMultiplier", 1))
        ms = float(b.get("muzzleScale", 1))
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        mid = sdist + 0.5 * dist
        cx = round_num(cos_a * mid - sin_a * off, 2)
        cy = round_num(sin_a * mid + cos_a * off, 2)
        base_w = round_num(hm * BARREL_UNIT_WIDTH, 2)
        tip_w = round_num(hm * ms * BARREL_UNIT_WIDTH, 2)
        if abs(base_w - tip_w) < 0.1:
            entry = {
                "kind": "rect",
                "name": ed.get("name", f"Barrel {idx}"),
                "group": ed.get("group", ""),
                "x": cx,
                "y": cy,
                "w": round_num(dist, 2),
                "h": base_w,
                "angle_deg": rad_to_deg(rad),
                "color": b.get("color", 1),
                "order": b.get("order", 0),
            }
        else:
            entry = {
                "kind": "trapezoid",
                "name": ed.get("name", f"Barrel {idx}"),
                "group": ed.get("group", ""),
                "x": cx,
                "y": cy,
                "length": round_num(dist, 2),
                "base_w": base_w,
                "tip_w": tip_w,
                "angle_deg": rad_to_deg(rad),
                "color": b.get("color", 1),
                "order": b.get("order", 0),
            }
        flags = b.get("flags") or {}
        if upright and b.get("mountPart", -1) == 0:
            if not flags.get("aboveBody", False):
                entry["behind_anchor"] = True
        else:
            entry["mount_to_anchor"] = False
            entry["above_body"] = bool(flags.get("aboveBody", False))
        items.append((entry["order"], 1, idx, entry))

    for idx, tr in enumerate(turrets):
        ed = tr.get("editor") or {}
        entry = {
            "kind": "turret_circle",
            "name": ed.get("name", f"Turret {idx}"),
            "group": ed.get("group", ""),
            "x": tr.get("xOffset", 0),
            "y": tr.get("yOffset", 0),
            "r": tr.get("baseSize", 25),
            "color": tr.get("color", 1),
            "above_body": bool(tr.get("aboveBody", True)),
            "order": tr.get("order", 0),
        }
        items.append((entry["order"], 2, idx, entry))

    items.sort(key=lambda x: (x[0], x[1], x[2]))
    layers = [it[3] for it in items]

    spec = {
        "pack_name": pack.get("name", t.get("name", "Imported Pack")),
        "author": pack.get("author", DEFAULT_AUTHOR),
        "tank_id": t.get("id", FIRST_CUSTOM_TANK_ID),
        "tank_name": t.get("name", "Imported Tank"),
        "size": DEFAULT_SIZE,
        "quality": DEFAULT_QUALITY,
        "upright": upright,
        "playable_gun": playable_gun,
        "body": {
            "sides": body.get("sides", 0),
            "star": bool(body.get("star", False)),
            "angle_deg": rad_to_deg(body.get("angle", 0)),
            "size": body.get("size", 50),
            "color": body.get("color", 27),
        },
        "layers": layers,
    }
    if anchor:
        spec["anchor"] = anchor
    return spec


def print_info(data):
    """
    설계도 또는 공식 팩 파일의 부품 개수와 용량을 알기 쉽게 출력합니다.
    """
    if "layers" in data:
        notes = []
        pack = compile_spec_to_pack(data, report_notes=notes)
        kind_label = "설계도(.spec.json) -> 컴파일 시 결과"
        for line in notes:
            print(f"[설정] {line}")
    else:
        pack = data
        kind_label = "공식 팩(.diep-pack.json)"

    raw_bytes = len(json.dumps(pack, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    print(f"[정보] 유형: {kind_label}")
    print(f"  팩 이름: {pack.get('name', '(없음)')} | 작성자: {pack.get('author', '(없음)')} | 버전: v{pack.get('version', '?')}")
    print(f"  JSON 크기: {raw_bytes:,} bytes ({raw_bytes / 1024:.2f} KB / 최대 900 KB)")

    tanks = pack.get("tanks") if isinstance(pack.get("tanks"), list) else [pack]
    for i, t in enumerate(tanks):
        bs = len(t.get("bodyShapes") or [])
        br = len(t.get("barrels") or [])
        tr = len(t.get("turrets") or [])
        proj_pieces = sum(
            len(p.get("parts") or []) + len(p.get("barrels") or []) + len(p.get("turrets") or [])
            for p in (t.get("projectiles") or [])
        )
        total = bs + br + tr + proj_pieces
        print(
            f"  탱크[{i}] id={t.get('id')} name={t.get('name')!r}: "
            f"bodyShapes={bs}/{MAX_BODY_SHAPES}, barrels={br}/{MAX_BARRELS}, "
            f"turrets={tr}/{MAX_TURRETS}, 총 조각={total}/{MAX_TOTAL_PIECES}"
        )


# ============================================================================
# CLI 진입점 (명령줄 실행)
# ============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="diep.io Tank Editor v3 탱크 빌더 (author: mstjk)"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # build 명령: 설계도를 공식 탱크 코드로 변환
    p_build = sub.add_parser("build", help="설계도(.spec.json)를 공식 diep.io v3 JSON으로 변환")
    p_build.add_argument("spec", help="입력 설계도 JSON 파일 경로")
    p_build.add_argument("--out", "-o", help="저장할 공식 팩 JSON 파일 경로 (생략 시 화면 출력)")
    p_build.add_argument(
        "--size",
        choices=list(SIZE_PRESETS.keys()),
        default=None,
        help="크기 프리셋 덮어쓰기 (small / medium / big, 기본은 설계도 설정 또는 medium)",
    )
    p_build.add_argument(
        "--quality",
        default=None,
        help="퀄리티 프리셋 덮어쓰기 (datasaving / medium / advanced, 기본은 설계도 설정 또는 medium)",
    )
    p_build.add_argument(
        "--strict-quality",
        action="store_true",
        help="선택한 quality 목표 부품 수를 넘으면 오류로 중단",
    )
    p_build.add_argument("--scale", type=float, default=1.0, help="추가 전체 크기 배율 (기본 1.0)")
    p_build.add_argument("--pretty", action="store_true", help="사람이 읽기 좋게 들여쓰기하여 출력")

    # template 명령: 크기/퀄리티 프리셋이 들어간 빈 설계도 탬플릿 생성
    p_tpl = sub.add_parser("template", help="size/quality 프리셋이 들어간 표준 설계도 탬플릿 생성")
    p_tpl.add_argument("--name", default="my-tank", help="탱크 및 팩 이름 (기본 my-tank)")
    p_tpl.add_argument(
        "--size",
        choices=list(SIZE_PRESETS.keys()),
        default=DEFAULT_SIZE,
        help="크기 프리셋 (small / medium / big, 기본 medium)",
    )
    p_tpl.add_argument(
        "--quality",
        default=DEFAULT_QUALITY,
        help="퀄리티 프리셋 (datasaving / medium / advanced, 기본 medium)",
    )
    p_tpl.add_argument("--author", default=DEFAULT_AUTHOR, help="작성자 이름 (기본 mstjk)")
    p_tpl.add_argument("--out", "-o", help="저장할 설계도 파일 경로 (생략 시 화면 출력)")

    # rescale 명령: 설계도 전체 크기/위치 조정
    p_scale = sub.add_parser("rescale", help="설계도의 전체 크기나 위치를 일괄 조정")
    p_scale.add_argument("spec", help="원본 설계도 JSON 경로")
    p_scale.add_argument("--factor", type=float, default=1.0, help="크기 배율 (예: 0.8 또는 1.2)")
    p_scale.add_argument("--shift-x", type=float, default=0.0, help="가로 이동량")
    p_scale.add_argument("--shift-y", type=float, default=0.0, help="세로 이동량")
    p_scale.add_argument("--out", "-o", required=True, help="저장할 새 설계도 파일 경로")

    # decompile 명령: 공식 팩 -> 설계도 역변환
    p_dec = sub.add_parser("decompile", help="공식 팩 JSON을 편집 가능한 설계도(.spec.json)로 역변환")
    p_dec.add_argument("pack", help="입력 공식 팩 JSON 파일 경로")
    p_dec.add_argument("--tank-index", type=int, default=0, help="탱크 순번 (기본 0)")
    p_dec.add_argument("--out", "-o", required=True, help="저장할 설계도 파일 경로")

    # info 명령: 부품 개수 및 크기 요약
    p_info = sub.add_parser("info", help="설계도 또는 공식 팩의 부품 개수와 용량을 요약")
    p_info.add_argument("file", help="확인할 JSON 파일 경로")

    args = parser.parse_args()

    if args.cmd == "build":
        with open(args.spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
        notes = []
        pack = compile_spec_to_pack(
            spec,
            cli_scale=args.scale,
            cli_size=args.size,
            cli_quality=args.quality,
            strict_quality=args.strict_quality,
            report_notes=notes,
        )
        if args.pretty:
            text = json.dumps(pack, indent=2, ensure_ascii=False)
        else:
            text = json.dumps(pack, separators=(",", ":"), ensure_ascii=False)
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text)
            for line in notes:
                print(f"[설정] {line}")
            print_info(pack)
            print(f"[완료] 저장됨: {args.out}")
        else:
            print(text)

    elif args.cmd == "template":
        tpl = make_spec_template(
            name=args.name,
            size=args.size,
            quality=args.quality,
            author=args.author,
        )
        text = json.dumps(tpl, indent=2, ensure_ascii=False)
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
            print(f"[완료] 탬플릿 저장됨: {args.out} (size={tpl['size']}, quality={tpl['quality']})")
        else:
            print(text)

    elif args.cmd == "rescale":
        with open(args.spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
        new_spec = copy.deepcopy(spec)
        if "anchor" in new_spec and isinstance(new_spec["anchor"], dict):
            a = new_spec["anchor"]
            a["x"] = round_num(float(a.get("x", 0)) * args.factor + args.shift_x, 2)
            a["y"] = round_num(float(a.get("y", 0)) * args.factor + args.shift_y, 2)
            a["r"] = round_num(float(a.get("r", a.get("size", 1))) * args.factor, 2)
        new_spec["layers"] = [
            scale_layer(ly, args.factor, args.shift_x, args.shift_y)
            for ly in new_spec.get("layers", [])
        ]
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(new_spec, f, indent=2, ensure_ascii=False)
        print(f"[완료] 크기/위치 조정 완료 -> {args.out}")

    elif args.cmd == "decompile":
        with open(args.pack, "r", encoding="utf-8") as f:
            pack = json.load(f)
        spec = decompile_pack_to_spec(pack, tank_index=args.tank_index)
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(spec, f, indent=2, ensure_ascii=False)
        print(f"[완료] 설계도로 역변환 완료 -> {args.out}")

    elif args.cmd == "info":
        with open(args.file, "r", encoding="utf-8") as f:
            data = json.load(f)
        print_info(data)


if __name__ == "__main__":
    main()
