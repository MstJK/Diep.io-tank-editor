#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diep.io Tank Editor 공식 규칙 검증기 (tank_validator.py)
작성자(Author / Co-Author): mstjk

이 프로그램은 무엇을 하나요?
- 만든 탱크 코드(.diep-pack.json)를 실제 diep.io 게임에 붙여넣기 전에,
  게임 클라이언트(index.js)와 엔진(diep.wasm)이 검사하는 모든 규칙을 미리 확인해 줍니다.
- 규칙을 어긴 부분이 있으면 어디가 왜 문제인지 초등학생도 이해할 수 있게 한국어로 알려줍니다.

왜 꼭 돌려야 하나요?
- 포신 길이가 0이거나, 부품이 33개이거나, opacity 키가 잘못 들어갔거나,
  탱크 ID가 100001보다 작으면 게임에 붙여넣었을 때 "The engine refused this pack" 오류로 거절됩니다.
- 이 검증기를 통과(PASS)하면 게임에서 안전하게 불러올 수 있습니다.
"""

import argparse
import json
import math
import re
import sys

# ============================================================================
# diep.io 공식 제한값 (index.js + diep.wasm 추출 기준)
# ============================================================================

MAX_PACK_BYTES = 921600          # 900 KB (0xe1000)
CURRENT_FORMAT_VERSION = 3       # 현재 공식 포맷 v3
CUSTOM_ID_MIN = 100001           # 커스텀 탱크 ID 최소값 (100000 미만은 기본 탱크)
CUSTOM_ID_MAX = 999999           # 커스텀 ID 최대값
MAX_TANKS_PER_PACK = 512
MAX_BARRELS = 32
MAX_BODY_SHAPES = 32
MAX_TURRETS = 9
MAX_PROJECTILES = 16
MAX_TOTAL_PIECES = 96
MAX_COLLIDABLE_TANK = 8
MAX_AURAS_TANK = 4

# 발사 예산 한계값 (LD / DD 함수와 동일)
MAX_FIRE_RATE = 120.0            # 초당 최대 발사량
MAX_ALIVE_SHOTS = 250.0          # 화면에 동시에 떠 있을 수 있는 탄 수
MAX_ROOM_LOAD = 2000.0           # 탄 면적 총합 한계
MAX_DRONES = 96                  # 동시 드론 최대 수
MAX_VOLLEY = 64                  # 한 번에 나가는 탄 묶음 최대치
MAX_POP_RIGHT_CLICK = 500.0      # 우클릭 분열 시 최대 탄 수

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")


# ============================================================================
# 개별 값 검사 함수들
# ============================================================================

def is_finite_number(v):
    """숫자이면서 무한대(inf)나 계산불가(NaN)가 아닌지 확인합니다."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def is_int(v):
    """참/거짓(bool)이 아닌 진짜 정수인지 확인합니다."""
    return isinstance(v, int) and not isinstance(v, bool)


def check_color(val, path, errors):
    """
    색상 값이 팔레트 번호(0~27) 또는 '#rrggbb'/'#rrggbbaa' 형식인지 확인합니다.
    """
    if is_int(val):
        if 0 <= val <= 27:
            return
        errors.append(f"{path}: 색상 번호 {val}은(는) 0~27 사이여야 합니다.")
        return
    if isinstance(val, str) and HEX_COLOR_RE.match(val):
        return
    errors.append(
        f"{path}: 잘못된 색상 {val!r}입니다. 0~27 숫자나 '#rrggbb' / '#rrggbbaa'만 쓸 수 있습니다."
    )


def check_range_num(val, lo, hi, path, errors, warnings=None, custom_lo=None, custom_hi=None):
    """
    숫자가 허용 범위(lo ~ hi) 안에 있는지 검사합니다.
    custom_lo / custom_hi는 에디터가 강제로 자르는 커스텀 한계값입니다.
    """
    if not is_finite_number(val):
        errors.append(f"{path}: 유한한 숫자여야 합니다 (현재 값: {val!r}).")
        return
    if val < lo or val > hi:
        errors.append(f"{path}: 값 {val}이(가) 허용 범위 [{lo}, {hi}]를 벗어났습니다.")
        return
    if warnings is not None:
        if custom_lo is not None and val < custom_lo:
            warnings.append(
                f"{path}: 값 {val}이(가) 에디터 커스텀 최소치({custom_lo})보다 작아 잘릴 수 있습니다."
            )
        if custom_hi is not None and val > custom_hi:
            warnings.append(
                f"{path}: 값 {val}이(가) 에디터 커스텀 최대치({custom_hi})보다 커서 잘릴 수 있습니다."
            )


def check_mount_depth(body_shapes, start_idx, max_depth):
    """
    부품끼리 mountPart로 연결될 때 빙글빙글 도는 순환(무한루프)이 없는지,
    그리고 중첩 깊이가 제한(도형 3단계 / 포신 4단계)을 넘지 않는지 확인합니다.
    """
    depth = 0
    curr = start_idx
    visited = set()
    while curr >= 0:
        if curr in visited:
            return -1  # 순환 발견!
        visited.add(curr)
        if curr >= len(body_shapes):
            return -2  # 없는 부품 번호 참조!
        depth += 1
        if depth > max_depth:
            return depth
        p = body_shapes[curr]
        if p.get("mount", -1) >= 0 or p.get("mountTurret", -1) >= 0:
            return depth + 1
        curr = p.get("mountPart", -1)
    return depth


# ============================================================================
# 발사 예산 계산기 (index.js의 LD / DD 함수를 그대로 옮김)
# ============================================================================

def calc_fire_budget(tank):
    """
    탱크가 최대 연사 속도로 발사할 때 서버 허용 예산 안에 드는지 계산합니다.
    장식용 포신(bulletType: 'none')은 계산에서 완전히 제외되므로 예산이 0입니다.
    """
    barrels = tank.get("barrels") or []
    projectiles = tank.get("projectiles") or []
    stats_max = tank.get("statsMaxLevel") or [7] * 8
    reload_lvl = stats_max[1] if len(stats_max) > 1 and is_int(stats_max[1]) else 7
    reload_ticks = 15.0 * (0.914 ** reload_lvl)

    def get_num_max(v, default=1.0):
        if isinstance(v, list) and len(v) == 2 and is_finite_number(v[0]) and is_finite_number(v[1]):
            return max(float(v[0]), float(v[1]))
        return float(v) if is_finite_number(v) else default

    total_rate = 0.0
    total_alive = 0.0
    total_drones = 0.0
    total_load = 0.0
    volley = 0

    for b in barrels:
        btype = b.get("bulletType", "bullet")
        if btype == "none":
            continue
        p_idx = b.get("projectile", -1)
        if isinstance(p_idx, list):
            p_idx = p_idx[0] if p_idx else -1
        if is_int(p_idx) and 0 <= p_idx < len(projectiles):
            btype = projectiles[p_idx].get("base", btype)

        num_b = int(b.get("numBullets", 1)) if is_finite_number(b.get("numBullets", 1)) else 1
        num_b = max(0, num_b)
        volley += num_b

        reload_m = float(b.get("reloadMultiplier", 1.0)) if is_finite_number(b.get("reloadMultiplier", 1.0)) else 1.0
        rate = 25.0 * num_b / max(1.0, math.ceil(reload_ticks * reload_m))

        hm = float(b.get("heightMultiplier", 1.0)) if is_finite_number(b.get("heightMultiplier", 1.0)) else 1.0
        size_m = get_num_max(b.get("bulletSizeMultiplier", 1.0), 1.0)
        b_rad = (21.0 if btype == "bullet" else 42.0 * 0.70710678) * hm * size_m
        area = (b_rad / 21.0) ** 2

        if btype == "drone":
            nd = int(b.get("numDrones", 8)) if is_finite_number(b.get("numDrones", 8)) else 8
            nd = max(0, min(MAX_DRONES, nd))
            total_drones += nd
            total_load += nd * area
        else:
            life = get_num_max(b.get("lifetime", -1), -1.0)
            if life < 0:
                btl = float(b.get("bulletTimeLeftMultiplier", 1.0)) if is_finite_number(b.get("bulletTimeLeftMultiplier", 1.0)) else 1.0
                life = 3.0 * btl
            total_rate += rate
            total_alive += rate * life
            total_load += rate * life * area

    return {
        "rate": total_rate,
        "alive": total_alive,
        "drones": math.ceil(total_drones - 1e-9),
        "load": total_load,
        "volley": volley,
    }


# ============================================================================
# 탱크 1대 및 팩 전체 검증 함수
# ============================================================================

def validate_tank(tank, idx, errors, warnings):
    """
    탱크 객체 1대가 diep.wasm과 index.js의 모든 규칙을 지키는지 꼼꼼히 검사합니다.
    """
    prefix = f"tanks[{idx}]"
    if not isinstance(tank, dict):
        errors.append(f"{prefix}: 탱크는 JSON 객체({{...}})여야 합니다.")
        return

    # 1. ID 검사
    tid = tank.get("id")
    if not is_int(tid) or tid < CUSTOM_ID_MIN or tid > CUSTOM_ID_MAX:
        errors.append(
            f"{prefix}.id: 커스텀 탱크 ID({tid!r})는 {CUSTOM_ID_MIN}~{CUSTOM_ID_MAX} 사이 정수여야 합니다."
        )

    # 2. 본체(body) 검사
    body = tank.get("body")
    if body is not None:
        if not isinstance(body, dict):
            errors.append(f"{prefix}.body: JSON 객체여야 합니다.")
        else:
            if "opacity" in body:
                errors.append(
                    f"{prefix}.body.opacity: opacity 필드는 금지됩니다. color에 '#rrggbbaa' 투명도를 넣으세요."
                )
            if "sides" in body:
                s = body["sides"]
                if not is_int(s) or s < 0 or s > 20:
                    errors.append(f"{prefix}.body.sides: 0~18 정수여야 합니다 (현재 {s!r}).")
                elif s > 18:
                    warnings.append(f"{prefix}.body.sides: 18을 넘으면 에디터에서 18로 잘립니다.")
            if "size" in body:
                check_range_num(body["size"], 1, 67, f"{prefix}.body.size", errors)
            if "angle" in body:
                check_range_num(body["angle"], -10000, 10000, f"{prefix}.body.angle", errors)
            if "spinSpeed" in body:
                check_range_num(body["spinSpeed"], -0.5, 0.5, f"{prefix}.body.spinSpeed", errors)
            if "color" in body:
                check_color(body["color"], f"{prefix}.body.color", errors)

    # 3. 배열 개수 검사
    body_shapes = tank.get("bodyShapes") or []
    barrels = tank.get("barrels") or []
    turrets = tank.get("turrets") or []
    projectiles = tank.get("projectiles") or []

    if not isinstance(body_shapes, list):
        errors.append(f"{prefix}.bodyShapes: 배열([])이어야 합니다.")
        body_shapes = []
    if not isinstance(barrels, list):
        errors.append(f"{prefix}.barrels: 배열([])이어야 합니다.")
        barrels = []
    if not isinstance(turrets, list):
        errors.append(f"{prefix}.turrets: 배열([])이어야 합니다.")
        turrets = []
    if not isinstance(projectiles, list):
        errors.append(f"{prefix}.projectiles: 배열([])이어야 합니다.")
        projectiles = []

    if len(body_shapes) > MAX_BODY_SHAPES:
        errors.append(f"{prefix}.bodyShapes: 최대 {MAX_BODY_SHAPES}개인데 현재 {len(body_shapes)}개입니다.")
    if len(barrels) > MAX_BARRELS:
        errors.append(f"{prefix}.barrels: 최대 {MAX_BARRELS}개인데 현재 {len(barrels)}개입니다.")
    if len(turrets) > MAX_TURRETS:
        errors.append(f"{prefix}.turrets: 최대 {MAX_TURRETS}개인데 현재 {len(turrets)}개입니다.")
    if len(projectiles) > MAX_PROJECTILES:
        errors.append(f"{prefix}.projectiles: 최대 {MAX_PROJECTILES}개인데 현재 {len(projectiles)}개입니다.")

    # 총 조각(pieces) 검사
    proj_pieces = 0
    for pi, pr in enumerate(projectiles):
        if not isinstance(pr, dict):
            errors.append(f"{prefix}.projectiles[{pi}]: JSON 객체여야 합니다.")
            continue
        if pr.get("base") not in ("bullet", "drone", "trap"):
            errors.append(
                f"{prefix}.projectiles[{pi}].base: 'bullet', 'drone', 'trap' 중 하나여야 합니다."
            )
        proj_pieces += (
            len(pr.get("parts") or [])
            + len(pr.get("barrels") or [])
            + len(pr.get("turrets") or [])
        )
    total_pieces = len(body_shapes) + len(barrels) + len(turrets) + proj_pieces
    if total_pieces > MAX_TOTAL_PIECES:
        errors.append(
            f"{prefix}: 전체 조각 수({total_pieces})가 최대 한계({MAX_TOTAL_PIECES})를 초과했습니다."
        )

    # 4. bodyShapes 개별 검사
    collidable_cnt = 0
    aura_cnt = 0
    for i, p in enumerate(body_shapes):
        pp = f"{prefix}.bodyShapes[{i}]"
        if not isinstance(p, dict):
            errors.append(f"{pp}: JSON 객체여야 합니다.")
            continue
        if "opacity" in p:
            errors.append(f"{pp}.opacity: opacity 필드는 금지됩니다. color에 '#rrggbbaa'를 쓰세요.")
        if "sides" in p:
            s = p["sides"]
            if not is_int(s) or s < 0 or s > 20:
                errors.append(f"{pp}.sides: 0~18 정수여야 합니다 (현재 {s!r}).")
            elif s > 18:
                warnings.append(f"{pp}.sides: 18 초과는 에디터에서 18로 잘립니다.")
        check_range_num(p.get("size", 25), 1, 600, f"{pp}.size", errors, warnings, 1, 400)
        check_range_num(p.get("xOffset", 0), -1000, 1000, f"{pp}.xOffset", errors, warnings, -800, 800)
        check_range_num(p.get("yOffset", 0), -1000, 1000, f"{pp}.yOffset", errors, warnings, -800, 800)
        check_range_num(p.get("angle", 0), -100, 100, f"{pp}.angle", errors)
        check_range_num(p.get("spinSpeed", 0), -0.5, 0.5, f"{pp}.spinSpeed", errors)
        check_range_num(p.get("order", 0), -4096, 4096, f"{pp}.order", errors)
        if "color" in p:
            check_color(p["color"], f"{pp}.color", errors)
        if p.get("collidable"):
            collidable_cnt += 1
            if p.get("mountPart", -1) >= 0:
                warnings.append(f"{pp}: mountPart에 붙은 도형은 collidable이 자동으로 꺼집니다.")
        if isinstance(p.get("aura"), dict):
            aura_cnt += 1
            ak = p["aura"].get("kind")
            if ak not in ("damage", "heal", "push", "pull"):
                errors.append(f"{pp}.aura.kind: 'damage', 'heal', 'push', 'pull' 중 하나여야 합니다.")
        mp = p.get("mountPart", -1)
        if is_int(mp) and mp >= 0:
            if mp == i:
                errors.append(f"{pp}.mountPart: 자기 자신({i})에 붙일 수 없습니다.")
            else:
                d = check_mount_depth(body_shapes, mp, 3)
                if d == -1:
                    errors.append(f"{pp}.mountPart: 순환 참조가 발견되었습니다.")
                elif d == -2:
                    errors.append(f"{pp}.mountPart: 존재하지 않는 bodyShapes[{mp}]를 가리킵니다.")
                elif d > 3:
                    errors.append(f"{pp}.mountPart: 도형 중첩 깊이({d})가 최대 3단계를 넘었습니다.")

    if collidable_cnt > MAX_COLLIDABLE_TANK:
        errors.append(f"{prefix}: 충돌 도형(collidable)은 최대 {MAX_COLLIDABLE_TANK}개입니다 (현재 {collidable_cnt}개).")
    if aura_cnt > MAX_AURAS_TANK:
        errors.append(f"{prefix}: 오라(aura) 도형은 최대 {MAX_AURAS_TANK}개입니다 (현재 {aura_cnt}개).")

    # 5. barrels 개별 검사
    for i, b in enumerate(barrels):
        bp = f"{prefix}.barrels[{i}]"
        if not isinstance(b, dict):
            errors.append(f"{bp}: JSON 객체여야 합니다.")
            continue
        if "opacity" in b:
            errors.append(f"{bp}.opacity: opacity 필드는 금지됩니다. color에 '#rrggbbaa'를 쓰세요.")
        dist = b.get("distance", 95)
        check_range_num(dist, -10000, 10000, f"{bp}.distance", errors, warnings, -500, 500)
        if is_finite_number(dist) and abs(dist) < 1.0 and not b.get("invisible", False):
            errors.append(
                f"{bp}.distance: 길이({dist})의 절댓값이 1보다 작으면 게임이 강제로 투명화합니다."
            )
        check_range_num(b.get("startDistance", 0), -10000, 10000, f"{bp}.startDistance", errors, warnings, -1000, 1000)
        check_range_num(b.get("offset", 0), -10000, 10000, f"{bp}.offset", errors, warnings, -1000, 1000)
        check_range_num(b.get("angle", 0), -10000, 10000, f"{bp}.angle", errors)
        hm = b.get("heightMultiplier", 1)
        ms = b.get("muzzleScale", 1)
        check_range_num(hm, 0.01, 1000, f"{bp}.heightMultiplier", errors, warnings, 0.01, 2.5)
        check_range_num(ms, 0.01, 100, f"{bp}.muzzleScale", errors)
        if is_finite_number(hm) and is_finite_number(ms) and hm * ms > 2.501:
            warnings.append(
                f"{bp}: 끝폭 비율(heightMultiplier * muzzleScale = {hm * ms:.3f})이 2.5를 넘어 에디터에서 잘릴 수 있습니다."
            )
        check_range_num(b.get("order", 0), -4096, 4096, f"{bp}.order", errors)
        if "color" in b:
            check_color(b["color"], f"{bp}.color", errors)
        btype = b.get("bulletType", "bullet")
        if btype not in ("none", "bullet", "drone", "trap"):
            errors.append(f"{bp}.bulletType: 알 수 없는 값 {btype!r}입니다.")
        p_idx = b.get("projectile", -1)
        if isinstance(p_idx, list):
            for pi in p_idx:
                if not is_int(pi) or pi < 0 or pi >= len(projectiles):
                    errors.append(f"{bp}.projectile: 잘못된 발사체 인덱스 {pi!r}입니다.")
        elif is_int(p_idx) and p_idx >= 0 and p_idx >= len(projectiles):
            errors.append(f"{bp}.projectile: 존재하지 않는 projectiles[{p_idx}]를 가리킵니다.")

        mp = b.get("mountPart", -1)
        if is_int(mp) and mp >= 0:
            d = check_mount_depth(body_shapes, mp, 4)
            if d == -1:
                errors.append(f"{bp}.mountPart: 순환 참조가 발견되었습니다.")
            elif d == -2:
                errors.append(f"{bp}.mountPart: 존재하지 않는 bodyShapes[{mp}]를 가리킵니다.")
            elif d > 4:
                errors.append(f"{bp}.mountPart: 포신 중첩 깊이({d})가 최대 4단계를 넘었습니다.")

        if "aboveBody" in b and not isinstance(b.get("flags"), dict):
            warnings.append(
                f"{bp}: 포신의 aboveBody는 최상위가 아니라 flags.aboveBody 안에 넣어야 적용됩니다."
            )

    # 6. turrets 개별 검사
    for i, tr in enumerate(turrets):
        tp = f"{prefix}.turrets[{i}]"
        if not isinstance(tr, dict):
            errors.append(f"{tp}: JSON 객체여야 합니다.")
            continue
        check_range_num(tr.get("xOffset", 0), -1000, 1000, f"{tp}.xOffset", errors, warnings, -800, 800)
        check_range_num(tr.get("yOffset", 0), -1000, 1000, f"{tp}.yOffset", errors, warnings, -800, 800)
        check_range_num(tr.get("baseSize", 25), 1, 300, f"{tp}.baseSize", errors)
        check_range_num(tr.get("range", 1700), 0, 4000, f"{tp}.range", errors)
        check_range_num(tr.get("arc", 0), 0, 3.15, f"{tp}.arc", errors)
        check_range_num(tr.get("order", 0), -4096, 4096, f"{tp}.order", errors)
        if "color" in tr:
            check_color(tr["color"], f"{tp}.color", errors)

    # 7. 발사 예산 검사
    budget = calc_fire_budget(tank)
    if budget["rate"] > MAX_FIRE_RATE:
        errors.append(f"{prefix}: 초당 발사량({budget['rate']:.1f})이 한계({MAX_FIRE_RATE})를 넘었습니다.")
    if budget["alive"] > MAX_ALIVE_SHOTS:
        errors.append(f"{prefix}: 공중 탄 수({budget['alive']:.1f})가 한계({MAX_ALIVE_SHOTS})를 넘었습니다.")
    if budget["load"] > MAX_ROOM_LOAD:
        errors.append(f"{prefix}: 탄 면적 부하({budget['load']:.1f})가 한계({MAX_ROOM_LOAD})를 넘었습니다.")
    if budget["drones"] > MAX_DRONES:
        errors.append(f"{prefix}: 드론 수({budget['drones']})가 한계({MAX_DRONES})를 넘었습니다.")
    if budget["volley"] > MAX_VOLLEY:
        errors.append(f"{prefix}: 1회 동시 발사 수({budget['volley']})가 한계({MAX_VOLLEY})를 넘었습니다.")


def validate_pack_text(raw_text):
    """
    JSON 문자열 전체를 파싱하고 모든 팩 규칙을 검사합니다.
    반환값: (errors 리스트, warnings 리스트, summary 딕셔너리)
    """
    errors = []
    warnings = []
    summary = {}

    byte_size = len(raw_text.encode("utf-8"))
    summary["bytes"] = byte_size
    if byte_size > MAX_PACK_BYTES:
        errors.append(
            f"팩 용량({byte_size:,} bytes)이 최대 한계({MAX_PACK_BYTES:,} bytes / 900 KB)를 초과했습니다."
        )

    try:
        # NaN/Infinity가 들어있으면 즉시 에러를 잡기 위해 parse_constant를 막습니다.
        def reject_nonfinite(tok):
            raise ValueError(f"JSON에 허용되지 않는 특수 숫자({tok})가 들어 있습니다.")

        data = json.loads(raw_text, parse_constant=reject_nonfinite)
    except Exception as e:
        errors.append(f"JSON 문법 오류: {e}")
        return errors, warnings, summary

    if not isinstance(data, dict):
        errors.append("팩 최상위는 반드시 JSON 객체({ ... })여야 합니다.")
        return errors, warnings, summary

    # 버전 확인
    ver = data.get("version")
    if ver is None:
        warnings.append("version 필드가 없습니다. 최신 에디터 팝업을 피하려면 '\"version\": 3'을 넣으세요.")
    elif not is_int(ver):
        errors.append(f"version({ver!r})은 정수여야 합니다.")
    elif ver < CURRENT_FORMAT_VERSION:
        warnings.append(f"version이 {ver}입니다. v{CURRENT_FORMAT_VERSION}으로 올리면 업데이트 팝업이 안 뜹니다.")
    elif ver > CURRENT_FORMAT_VERSION:
        errors.append(f"version({ver})이 현재 게임 지원 버전(v{CURRENT_FORMAT_VERSION})보다 높습니다.")

    # 탱크 목록 확인
    tanks = data.get("tanks")
    if not isinstance(tanks, list) or len(tanks) == 0:
        errors.append("tanks 배열에 최소 1개 이상의 탱크가 있어야 합니다.")
        return errors, warnings, summary
    if len(tanks) > MAX_TANKS_PER_PACK:
        errors.append(f"한 팩의 탱크 수({len(tanks)})가 최대치({MAX_TANKS_PER_PACK})를 넘었습니다.")

    seen_ids = set()
    for i, t in enumerate(tanks):
        validate_tank(t, i, errors, warnings)
        if isinstance(t, dict) and is_int(t.get("id")):
            if t["id"] in seen_ids:
                errors.append(f"중복된 탱크 ID가 있습니다: {t['id']}")
            seen_ids.add(t["id"])

    # hidden 배열에 기본 탱크(0)가 들어가면 안 됨
    hidden = data.get("hidden") or []
    if 0 in hidden:
        errors.append("hidden 배열에 기본 탱크(0)를 넣을 수 없습니다.")

    summary["tank_count"] = len(tanks)
    if tanks and isinstance(tanks[0], dict):
        t0 = tanks[0]
        summary["t0_bodyShapes"] = len(t0.get("bodyShapes") or [])
        summary["t0_barrels"] = len(t0.get("barrels") or [])
        summary["t0_turrets"] = len(t0.get("turrets") or [])
        summary["t0_total_pieces"] = (
            summary["t0_bodyShapes"] + summary["t0_barrels"] + summary["t0_turrets"]
        )

    return errors, warnings, summary


def main():
    parser = argparse.ArgumentParser(
        description="diep.io Tank Editor v3 공식 규칙 검증기 (author: mstjk)"
    )
    parser.add_argument("pack_file", help="검사할 .diep-pack / .json 파일 경로")
    args = parser.parse_args()

    with open(args.pack_file, "r", encoding="utf-8") as f:
        raw_text = f.read()

    errors, warnings, summary = validate_pack_text(raw_text)

    print(f"[검증 대상] {args.pack_file}")
    if summary:
        print(
            f"  크기: {summary.get('bytes', 0):,} bytes | "
            f"탱크 수: {summary.get('tank_count', 0)} | "
            f"1번 탱크 부품: bodyShapes={summary.get('t0_bodyShapes', 0)}/32, "
            f"barrels={summary.get('t0_barrels', 0)}/32, "
            f"turrets={summary.get('t0_turrets', 0)}/9, "
            f"총={summary.get('t0_total_pieces', 0)}/96"
        )

    for w in warnings:
        print(f"  [주의] {w}")
    for e in errors:
        print(f"  [오류] {e}")

    if errors:
        print(f"[결과] FAIL - 오류 {len(errors)}개, 주의 {len(warnings)}개")
        sys.exit(1)
    else:
        print(f"[결과] PASS - diep.io 공식 v3 규칙 통과 (주의 {len(warnings)}개)")
        sys.exit(0)


if __name__ == "__main__":
    main()
