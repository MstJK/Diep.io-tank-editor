---
name: diep-tank-editor
description: >-
  Creates, edits, validates, and visually previews custom diep.io Tank Editor
  blueprints (official v3 JSON pack format) from an uploaded image or a known
  character/object prompt with configurable size (small/medium/big) and quality
  (datasaving/medium/advanced) presets. Use this skill whenever the user asks to
  recreate an image, face, logo, or known character as a diep.io custom tank,
  modify an existing custom tank code, or prepare a pack for diep.io Custom Sandbox.
author: mstjk
metadata:
  author: mstjk
  co_author: mstjk
  version: "1.1.0"
  diep_pack_format: 3
---

# diep.io Tank Editor 제작 스킬

작성자(Author / Co-Author): `mstjk`

이 스킬은 사용자가 올린 이미지나 특정 캐릭터 이름(예: "호머 심슨 얼굴 만들어줘")을 받아, `diep.io` 공식 Tank Editor(Custom Sandbox)에 바로 붙여넣어 쓸 수 있는 v3 JSON 탱크 코드를 설계하고 검증하는 절차를 안내한다.

중요한 원칙:
- 이미지를 기계적으로 OCR하거나 픽셀 단위로 쪼개서 고정 코드로 변환하지 않는다.
- AI가 먼저 그림의 구조, 색감, 비율, 핵심 특징을 이해한 뒤, 아래 스크립트 도구들을 활용해 설계도를 만들고 미리보기 이미지를 직접 눈으로 확인하면서 다듬는다.
- 사용자가 "눈을 좀 더 크게", "모자 색을 바꿔줘"처럼 수정을 요청하면 설계도 파일(`.spec.json`)에서 해당 요소만 바꿔 다시 빌드한다.

---

## 핵심 규칙 요약

상세한 스키마와 `diep.wasm` 검증 규칙은 [tank-schema-and-limits.md](./references/tank-schema-and-limits.md), 그림 표현 기법은 [art-design-guide.md](./references/art-design-guide.md)를 참고한다.

1. 공식 포맷은 **Blueprint Pack v3 JSON**(`"version": 3`)이다. 구버전(v1/v2)이나 외부 툴(Fantasy Tank Builder) 포맷을 쓰지 않는다.
2. 커스텀 탱크 ID는 반드시 `100001` 이상이어야 한다(`100000` 미만은 게임 기본 탱크 영역).
3. 팩 작성자 필드는 기본적으로 `"author": "mstjk"`를 유지한다(공동 제작자/원작자 표기).
4. 한 탱크의 최대 부품 수:
   - `bodyShapes` (원, 정다각형, 별): 최대 32개 (`sides`: 0은 원, 3~18은 다각형)
   - `barrels` (직사각형, 사다리꼴, 선): 최대 32개 (`bulletType: "none"`이면 장식용, 발사 예산 0)
   - `turrets` (추가 원형 베이스): 최대 9개 (주의: `mountPart` 불가, 정방향 고정 모드에서는 중앙 배치 외 비권장)
   - 탱크 + 발사체 전체 조각 합계: 최대 96개
5. 색상 규칙:
   - 팔레트 번호(`0`~`27`, `27`은 팀 색상) 또는 임의의 `"#rrggbb"` / `"#rrggbbaa"`(투명도 포함) 문자열을 쓸 수 있다.
   - `"opacity"` 키는 `diep.wasm`에서 거부된다. 투명도가 필요하면 반드시 `"#rrggbbaa"`로 적는다.
   - 모든 일반 도형과 포신에는 채우기 색의 72% 밝기(`rgb * 0.72`)로 굵기 약 `7.5`의 테두리가 자동 생성된다.
6. 좌표계:
   - 중심 `(0, 0)`, `+x` 오른쪽, `-x` 왼쪽, `-y` 위쪽, `+y` 아래쪽.
   - 각도는 JSON에서 **라디안**을 쓴다(설계도 `.spec.json`에서는 도(`angle_deg`)로 적고 `tank_builder.py`가 라디안으로 자동 변환한다).
7. 얼굴/캐릭터 정방향 유지(`upright: true`):
   - `bodyShapes[0]`에 `fixedRotation: true`를 걸고 나머지 미술 부품을 `mountPart: 0`으로 연결하면, 게임 안에서 마우스를 어느 방향으로 돌려도 얼굴이 거꾸로 뒤집히지 않는다.
   - 이 모드를 쓰면 사용 가능한 미술 부품은 앵커 1개 + 자식 `bodyShapes` 31개 + 자식 `barrels` 32개 = 총 64개다(여기에 본체 1개 별도).

---

## 크기(size) 및 퀄리티(quality) 프리셋

상세 정의와 탬플릿은 [templates/presets.json](./templates/presets.json), [templates/spec-template.json](./templates/spec-template.json), [templates/prompt-template.md](./templates/prompt-template.md)를 참고한다.

사용자가 따로 적지 않으면 `size: "medium"`, `quality: "medium"`을 기본값으로 적용한다.

1. **크기 설정 (`size`, 기본값: `medium`)**:
   - `small` (`x0.65`, 반지름 약 95~100): 일반 탱크와 비슷한 아담한 크기. 작은 부품이 테두리(`7.5`)에 덮이지 않게 큼직한 형태 위주로 단순화한다.
   - `medium` (`x1.0`, 반지름 약 140~155): 기본 크기. 테두리와 디테일 비율이 가장 안정적이다.
   - `big` (`x1.5`, 반지름 약 210~235): 대형 크기. 고정 테두리(`7.5`)가 상대적으로 얇아져 세밀한 눈, 치아, 장식이 훨씬 선명하게 보인다. 단, `diep.io` 포신 폭은 최종 크기 기준 최대 `105`로 제한되므로, `big` 설계 시에는 넓은 부위를 `circle`/`polygon`으로 처리하거나 폭 `70`(확대 후 `105`) 이하의 분할 `segment`를 사용한다.
2. **퀄리티 / 부품 수 설정 (`quality`, 기본값: `medium`)**:
   - `datasaving` (권장 28조각 이하 — 도형 14 이하 + 포신 14 이하): JSON 용량과 렉을 최소화하는 가벼운 버전. 핵심 실루엣과 상징 표정만 남긴다.
   - `medium` (권장 48조각 이하 — 도형 24 이하 + 포신 24 이하): 기본 균형 버전. 주요 명암, 옷깃, 머리카락, 표정을 깔끔하게 담는다.
   - `advanced` (최대 64조각 — 도형 32 + 포신 32): 한계치까지 부품을 활용해 눈 하이라이트, 주름, 치아, 손, 배경 장식 등 세부 디테일을 최대한 구현한다.

---

## 작업 절차

### 1단계: 대상 분석과 구도 잡기

0. 먼저 사용자 요청에서 `size`(`small` / `medium` / `big`, 기본 `medium`)와 `quality`(`datasaving` / `medium` / `advanced`, 기본 `medium`)를 파악한다. (예: `"mistik big size with advanced quality로 만들어줘"` -> `size: "big"`, `quality: "advanced"`).
   필요하면 탬플릿 명령으로 빈 설계도를 먼저 생성할 수 있다.
   ```bash
   python scripts/tank_builder.py template --name mistik --size big --quality advanced --out work/mistik.spec.json
   ```

**이미지가 주어진 경우:**
1. 이미지를 직접 보고 큰 덩어리(배경/실루엣 -> 얼굴/몸통 -> 모자/머리카락/옷 -> 눈/코/입/마스크 -> 하이라이트/디테일)로 나눈다.
2. 정확한 HEX 색상이나 좌표 비율을 확인하고 싶으면 [palette_helper.py](./scripts/palette_helper.py)로 모눈종이(그리드) 오버레이 이미지나 특정 좌표 색상을 뽑아 참고한다.
   ```bash
   python scripts/palette_helper.py grid <원본이미지> --out work/grid.png --radius 140
   python scripts/palette_helper.py sample <원본이미지> --radius 140 --points "0,-90; -35,-25; 0,40"
   ```
   생성된 `work/grid.png`를 읽어 부위별 `(x, y)` 좌표와 크기를 가늠한다.

**알려진 캐릭터/대상이 텍스트로 주어진 경우 (예: 호머 심슨 얼굴):**
1. 해당 캐릭터를 한눈에 알아보게 만드는 상징 요소 5~8개를 먼저 고른다(호머 심슨이라면 노란 긴 얼굴, 큰 흰 눈 두 개와 작은 검은 동공, 베이지색 볼록한 수염 입 주변, 머리 위 M자/고리형 머리카락 2가닥, 옆머리 지그재그, 둥근 귀, 둥근 코).
2. 부품 예산(보통 20~64개) 안에서 가장 인식률이 높은 도형 조합을 배정한다.

### 2단계: 설계도(`.spec.json`) 작성

raw JSON을 손으로 계산하지 말고, 읽기 쉽고 수정하기 쉬운 설계도(`.spec.json`)를 만든다.
표준 탬플릿은 [templates/spec-template.json](./templates/spec-template.json), 완성 예시는 [mistik.spec.json](./examples/mistik.spec.json)과 [meli.spec.json](./examples/meli.spec.json)을 참고한다.

설계도 최상위에 `"size": "small" | "medium" | "big"`(기본 `"medium"`)과 `"quality": "datasaving" | "medium" | "advanced"`(기본 `"medium"`)를 적어 두면 `tank_builder.py`가 배율과 목표 부품 예산을 자동 적용한다. 좌표는 항상 기준 반지름(`140~155`)으로 작성하면, `size` 값에 따라 빌더가 자동으로 `0.65배` / `1.0배` / `1.5배`로 크기 변환해 준다.

설계도에서 쓸 수 있는 도형 종류(`layers` 배열에 아래에서 위로 순서대로 나열):
- `circle`: 원 (`x`, `y`, `r`, `color`)
- `polygon`: 정다각형 (`x`, `y`, `r`, `sides` 3~18, `angle_deg`, `color`)
- `star`: 별 (`x`, `y`, `r`, `sides` 3~18, `angle_deg`, `color`)
- `rect`: 회전 사각형 (`x`, `y`, `w`, `h`, `angle_deg`, `color`) -> 내부적으로 장식용 `barrel`로 변환
- `trapezoid`: 사다리꼴 (`x`, `y`, `length`, `base_w`, `tip_w`, `angle_deg`, `color`) -> 내부적으로 장식용 `barrel`로 변환
- `segment`: 두 점을 잇는 선/띠 (`x1`, `y1`, `x2`, `y2`, `w1`, `w2`, `color`) -> 두 좌표만으로 각도와 거리를 자동 계산해 `barrel`로 변환
- `turret_circle`: 추가 원 (`x`, `y`, `r`, `color`, 주의: `upright: false`일 때만 비중앙 배치 권장)

공통 선택 옵션:
- `name`: 파츠 이름(에디터 레이어 목록에 표시됨, 한글/영문 가능, 48자 이내)
- `group`: 레이어 묶음 이름(예: `"eyes"`, `"mask"`, `"hat"`)
- `above_body`: 기본 `true` (본체 아래에 깔려면 `false`)
- `mirror_x`: `true`로 두면 `x` 좌표를 반전한 대칭 복사본을 자동 추가(양쪽 눈/눈썹/귀/팔에 유용)
- `mount_to_anchor`: 기본값은 `upright: true`일 때 자동 `true`. 앵커에 묶지 않고 조준 방향을 따라 돌게 하려면 `false`.

전투용 발사 포신이 필요할 때:
- 최상위 `playable_gun` 옵션을 켜면 본체 아래(`aboveBody: false`) 또는 투명(`invisible: true`)으로 실제 발사 가능한 기본 포신 1개를 자동 추가할 수 있다. 순수 아트 감상용이면 꺼두거나 투명 포신 1개만 넣어 게임 안에서 이동과 사격이 모두 가능하게 만든다.

### 3단계: 공식 탱크 코드 빌드 및 검증

[tank_builder.py](./scripts/tank_builder.py)로 설계도를 공식 v3 탱크 팩 JSON으로 변환하고, [tank_validator.py](./scripts/tank_validator.py)로 `diep.wasm` 규칙 위반이 없는지 검사한다.

```bash
python scripts/tank_builder.py build work/my_tank.spec.json --out work/my_tank.diep-pack.json
# 필요 시 명령줄에서 프리셋만 바꿔 재빌드 가능:
python scripts/tank_builder.py build work/my_tank.spec.json --size big --quality advanced --out work/my_tank.diep-pack.json
python scripts/tank_validator.py work/my_tank.diep-pack.json
```

검증에서 경고나 오류가 나오면 반드시 먼저 해결한다.

### 4단계: 시각 미리보기 생성 및 반복 수정 (핵심 단계)

[tank_preview.py](./scripts/tank_preview.py)로 공식 렌더러와 동일한 SVG 및 PNG 미리보기를 생성한다. 원본 이미지가 있다면 `--compare` 옵션을 함께 써서 나란히 비교 이미지를 만든다. `size`에 따라 `--radius`를 맞춰 주면(`small`: `100`, `medium`: `150`, `big`: `225`) 원본과 1:1 비율로 정확히 겹쳐 확인할 수 있다.

```bash
python scripts/tank_preview.py work/my_tank.diep-pack.json --svg work/preview.svg --png work/preview.png --compare <원본이미지> --radius 150
```

그다음 생성된 `work/preview.png`를 직접 열어 눈으로 확인한다:
- 비율이 어긋난 부분(눈 간격, 모자 높이, 턱선 위치 등)이 있는가?
- `7.5` 굵기 테두리가 작은 디테일을 덮어버리지 않았는가?
- 색감이 원본과 지나치게 다르거나 배경에 묻히지 않는가?
- 불필요하게 겹친 부품을 줄여 더 중요한 디테일에 쓸 수 있는가?

최소 1~2회 이상 `설계도 수정 -> 재빌드 -> 미리보기 확인` 과정을 거쳐 완성도를 끌어올린다.

### 5단계: 사용자에게 결과 전달

1. `tank_validator.py`를 최종 통과한 1줄(compact) 또는 읽기 쉬운 JSON 코드를 채팅 코드 블록으로 제공한다.
2. 게임 적용 방법을 짧게 안내한다:
   - Custom Sandbox 로비 생성/입장(방장 권한 필요) -> `Tank Editor` 열기 -> `Import` 클릭 -> JSON 붙여넣기 -> `Import as new pack` (또는 `Add to this pack`) -> `Load into lobby` 또는 `Play` 클릭.
   - 콘솔에서 바로 변신하려면 `set_class c1` 입력(첫 번째 커스텀 탱크 ID `100001` = `c1`).
3. 수정이 필요하면 어느 부위든 말해달라고 안내한다(설계도가 남아 있으므로 즉시 부분 수정 가능).
