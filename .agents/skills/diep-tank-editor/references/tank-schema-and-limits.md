# diep.io Tank Editor 공식 스키마 및 제한 사항 (v3)

작성자(Author / Co-Author): `mstjk`

이 문서는 `diep.io` 최신 클라이언트(`index.js` 및 `diep.wasm`) 코드를 직접 분석해 정리한 공식 Tank Editor 및 Custom Sandbox 사양서이다. 모든 항목은 초등학생도 이해할 수 있게 쉽게 풀어 적었으며, 실제 게임에서 코드가 거부되지 않도록 주의점을 함께 정리했다.

---

## 1. 탱크 코드(팩 JSON) 전체 구조

`diep.io` Tank Editor는 탱크를 **JSON 글자 데이터**로 주고받는다.
파일로 저장할 때는 `.diep-pack` 확장자를 쓰지만, 속 내용은 그냥 평범한 JSON 텍스트다.
에디터의 `Import` 창에 이 JSON을 통째로 복사해서 붙여넣으면 바로 불러와진다.

```json
{
  "version": 3,
  "name": "My Art Pack",
  "author": "mstjk",
  "tanks": [
    {
      "id": 100001,
      "name": "My Custom Tank",
      "minLevel": 1,
      "body": { ... },
      "barrels": [ ... ],
      "bodyShapes": [ ... ],
      "turrets": [ ... ],
      "projectiles": [ ... ],
      "upgradesFrom": [0],
      "advancesInto": []
    }
  ]
}
```

알아둘 점:
- `"version": 3`으로 적어야 한다. `2` 이하로 적으면 에디터가 구버전 업데이트 팝업을 띄운다.
- `"author"`에는 만든 사람 이름(기본 `"mstjk"`)이 들어간다.
- 팩 전체 JSON 크기는 **900 KB (921,600 바이트)** 이하이어야 한다.
- 탱크는 최소 1개 이상 있어야 `Import as new pack`이 성공한다.

---

## 2. 절대 어기면 안 되는 개수 및 용량 제한

`diep.wasm`과 `index.js`에서 실제로 검사하는 한계값이다. 하나라도 넘기면 로비에 올릴 때 거부된다.

| 항목 | 최대치 | 쉬운 설명 및 주의점 |
| :--- | :--- | :--- |
| 탱크당 `bodyShapes` | 32개 | 원, 다각형, 별 스티커는 한 탱크에 32장까지만 붙일 수 있다. |
| 탱크당 `barrels` | 32개 | 포신(네모, 사다리꼴, 선)도 32개까지만 붙일 수 있다. |
| 탱크당 `turrets` | 9개 | 자동 포탑(원형 받침대)은 9개까지만 붙일 수 있다. |
| 탱크당 총 조각(`pieces`) | 96개 | 본체 위의 포신+도형+포탑 개수 + 발사체 안에 들어간 부품 수의 합이 96개를 넘으면 안 된다. |
| 충돌(`collidable`) 도형 | 8개 | 부딪히는 판정이 있는 `bodyShapes`는 8개까지. 그림용은 전부 `false`로 두면 제한이 없다. |
| 오라(`aura`) 도형 | 4개 | 반투명 오라는 4개까지. |
| `mountPart` 중첩 깊이 | 도형 3단계 / 포신 4단계 | 스티커 위에 스티커를 계속 올리는 건 최대 3~4겹까지만 허용되며, 자기 자신을 참조하면 안 된다. |
| 발사체(`projectiles`) | 16개 | 탱크당 커스텀 총알/드론/트랩 종류는 16개까지. |
| 커스텀 탱크 ID | `100001` ~ `999999` | `0`~`99999`는 게임 기본 탱크 자리다. 커스텀은 무조건 `100001`부터 시작한다. |
| 팩당 탱크 수 | 512개 | 한 팩에 탱크는 512개까지. |
| 팩 전체 용량 | 900 KB | JSON 글자 수(UTF-8 바이트)가 921,600바이트를 넘으면 안 된다. |

---

## 3. 각 요소의 상세 필드와 주의점

### 3.1 본체 (`tank.body`)

탱크의 가장 가운데에 있는 몸통이다. 삭제할 수 없다.

| 필드 | 범위 / 타입 | 기본값 | 설명 및 주의점 |
| :--- | :--- | :--- | :--- |
| `sides` | 정수 `0` 또는 `3`~`18` | `0` | `0`(또는 3 미만)은 동그라미, `3`은 세모, `4`는 네모, `5`는 오각형. |
| `star` | `true` / `false` | `false` | `sides >= 3`일 때 `true`면 뾰족한 별 모양이 된다. |
| `angle` | 숫자 (라디안) | `0` | 본체 회전 각도. **도(°)가 아니라 라디안**이다 (`각도 * 3.14159 / 180`). |
| `size` | `1` ~ `67` | `50` | 본체 반지름. 주의: `sides >= 3`인 다각형은 화면에 그릴 때 `size * 1.3` 크기로 커진다. |
| `spinSpeed` | `-0.5` ~ `0.5` | `0` | `0`이면 마우스를 따라 회전. `0`이 아니면 혼자 빙글빙글 돈다. |
| `color` | `0`~`27` 또는 `"#rrggbb"` / `"#rrggbbaa"` | `27` | `27`은 팀 색(내 화면은 파랑, 적 화면은 빨강). `"#00000000"`을 쓰면 투명하게 숨길 수 있다. |

---

### 3.2 도형 파츠 (`tank.bodyShapes[]`)

그림을 그릴 때 원, 삼각형, 사각형, 다각형, 별을 만드는 핵심 부품이다.

| 필드 | 범위 / 타입 | 기본값 | 설명 및 주의점 |
| :--- | :--- | :--- | :--- |
| `sides` | 정수 `0` 또는 `3`~`18` | `4` | `0`이면 원. `4`는 기본적으로 45도 돌아간 똑바른 정사각형. `3`은 `angle=0`일 때 오른쪽을 가리키는 삼각형. |
| `star` | `true` / `false` | `false` | `true`면 별 모양. 안쪽 꼭짓점 반지름은 `size * 0.4`, 바깥 꼭짓점은 `size`. 짝수 정점이 안쪽이라 `sides=3` 별의 뾰족한 끝은 60°, 180°, 300°에 온다. |
| `size` | `1` ~ `400` | `25` | 반지름 크기. 본체(`body`)와 달리 다각형이어도 `1.3`배 되지 않고 정확히 `size` 그대로 그려진다. |
| `xOffset` | `-800` ~ `800` | `0` | 가로 위치. `+`는 오른쪽, `-`는 왼쪽. |
| `yOffset` | `-800` ~ `800` | `0` | 세로 위치. `-`는 위쪽, `+`는 아래쪽. |
| `angle` | `-100` ~ `100` (라디안) | `0` | 회전 각도(라디안). 양수면 시계 방향으로 돈다. |
| `fixedRotation` | `true` / `false` | `false` | `true`면 탱크가 마우스를 따라 돌아도 이 도형은 세상 기준으로 각도가 고정된다. |
| `spinSpeed` | `-0.5` ~ `0.5` | `0` | 혼자 도는 속도. 정지 그림에는 `0`. |
| `collidable` | `true` / `false` | `false` | 그림용 부품은 반드시 `false`로 둔다(`true`면 몸체 판정이 생기고 8개 제한에 걸린다). |
| `aboveBody` | `true` / `false` | `false` | `true`면 탱크 본체 위에, `false`면 본체 아래에 그려진다. |
| `order` | 정수 `-4096` ~ `4096` | `0` | 겹침 순서. 숫자가 작을수록 뒤(아래)에, 클수록 앞(위)에 그려진다. |
| `color` | `0`~`27` 또는 `"#rrggbb"` / `"#rrggbbaa"` | `0` | 색깔. 테두리는 이 색의 72% 밝기로 자동 생성된다. |
| `mount` / `mountTurret` / `mountPart` | 정수 (기본 `-1`) | `-1` | 다른 부품 위에 올릴 때 부모 번호를 적는다. `mountPart: 0`이면 `bodyShapes[0]`에 붙는다. |
| `editor` | `{ "name": "...", "group": "..." }` | 생략 가능 | 에디터 왼쪽 레이어 목록에 보이는 이름과 그룹 이름(각 48자 이내). |

---

### 3.3 포신 (`tank.barrels[]`)

원래는 총알을 쏘는 대포지만, `bulletType: "none"`으로 두면 **아무 탄도 쏘지 않는 자유로운 직사각형/사다리꼴/선 도형**으로 쓸 수 있다.

| 필드 | 범위 / 타입 | 기본값 | 설명 및 주의점 |
| :--- | :--- | :--- | :--- |
| `angle` | `-10000` ~ `10000` (라디안) | `0` | 포신이 뻗는 방향(라디안). `0`은 오른쪽, `pi/2`는 아래, `-pi/2`는 위. |
| `addFinalAngle` | `0` | `0` | v3 포맷에서는 항상 `0`을 유지한다. |
| `startDistance` | `-1000` ~ `1000` | `0` | 중심에서 포신 시작점(밑변)까지 `angle` 방향으로 떨어진 거리. 음수도 가능하다. |
| `distance` | `1` ~ `500` (절댓값 1 이상) | `95` | 포신의 길이. **절대 `0`으로 두면 안 된다**(`gA` 함수에서 0이면 강제로 투명 처리됨). |
| `offset` | `-1000` ~ `1000` | `0` | `angle` 방향에 수직(오른쪽 90도 방향)으로 평행 이동한 거리. |
| `heightMultiplier` | `0.01` ~ `2.5` (권장 `0.05` ~ `2.5`) | `1` | 시작점(밑변) 두께 비율. 실제 전체 폭은 **`42 * heightMultiplier`**(최대 105, 최소 0.42). |
| `muzzleScale` | `0.01` ~ `100` | `1` | 끝점(윗변) 폭 / 시작점 폭 비율. 끝점 실제 폭은 **`42 * heightMultiplier * muzzleScale`**이며, `heightMultiplier * muzzleScale <= 2.5`를 지켜야 클램프되지 않는다. |
| `bulletType` | `"none"`, `"bullet"`, `"drone"`, `"trap"` | `"bullet"` | 그림용 장식 포신은 반드시 `"none"`으로 둔다. |
| `projectile` | `-1` 또는 `0`~`15` | `-1` | `bulletType: "none"`이면 반드시 `-1`. |
| `invisible` | `true` / `false` | `false` | `true`면 화면에는 안 보이지만 총알은 쏠 수 있다(숨은 무기용). |
| `color` | `0`~`27` 또는 `"#rrggbb"` / `"#rrggbbaa"` | `1` | 채우기 색. 테두리는 72% 밝기로 자동 생성된다. |
| `order` | `-4096` ~ `4096` | `0` | 겹침 순서(작을수록 뒤, 클수록 앞). |
| `flags.aboveBody` | `true` / `false` | `false` | 주의: `barrels`는 `aboveBody`가 최상위가 아니라 **`flags` 객체 안**에 들어간다! |
| `mount` / `mountTurret` / `mountPart` | 정수 (기본 `-1`) | `-1` | `mountPart: 0`으로 두면 `bodyShapes[0]`에 붙어 함께 정방향으로 고정된다. |

포신 꼭짓점 렌더링 공식 (`index.js`의 `ND` 함수 그대로):
```text
ax = cos(angle),  ay = sin(angle)
px = -sin(angle), py = cos(angle)
밑변 중심 (bx, by) = (ax * startDistance + px * offset, ay * startDistance + py * offset)
끝변 중심 (ex, ey) = (bx + ax * distance, by + ay * distance)
밑변 반폭 = 21 * heightMultiplier
끝변 반폭 = 21 * heightMultiplier * muzzleScale
```

---

### 3.4 자동 포탑 (`tank.turrets[]`)

최대 9개까지 추가할 수 있는 원형 받침대다.

- 필드: `xOffset` (`-800..800`), `yOffset` (`-800..800`), `baseSize` (`1..300`), `range` (`0..4000`), `angle`, `arc` (`0..3.15`), `controllable`, `aboveBody`, `order`, `color`.
- 주의: `turrets`에는 `mountPart` 기능이 없다. 그래서 `fixedRotation: true` 앵커에 묶이지 않고 항상 탱크 조준 방향을 따라 공전한다. 정방향 고정 얼굴(`upright: true`)에서는 가운데 `(0, 0)`이 아닌 위치에 포탑을 쓰지 않는다. 조준 방향으로 회전하는 비행선/무기 탱크에서는 추가 원 9개로 자유롭게 활용할 수 있다.

---

## 4. 기본 팔레트 색상 번호 (`0` ~ `27`)

커스텀 `"#rrggbb"` 대신 아래 번호를 써도 되며, 반대로 정확한 색이 필요할 때는 무조건 `"#rrggbb"` 또는 `"#rrggbbaa"`를 쓰는 것이 낫다.

| 번호 | 이름 | HEX | 번호 | 이름 | HEX |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `0` | Border | `#555555` | `14` | Box | `#BBBBBB` |
| `1` | Cannon | `#999999` | `16` | Orange | `#FCC376` |
| `2` | Blue | `#00B2E1` | `17` | Fallen | `#C0C0C0` |
| `4` | Red | `#F14E54` | `18` | Cyan | `#35C5DB` |
| `5` | Purple | `#BF7FF5` | `19` | White | `#FFFFFF` |
| `6` | Green | `#00E16E` | `20` | Charcoal | `#3D3D3D` |
| `7` | Shiny | `#8AFF69` | `21` | Teal | `#12A5A5` |
| `8` | Yellow | `#FFE869` | `22` | Indigo | `#4A57C8` |
| `9` | Salmon | `#FC7677` | `23` | Brown | `#A9724A` |
| `10` | Periwinkle | `#768DFC` | `24` | Crimson | `#B5323A` |
| `11` | Pink | `#F177DD` | `25` | Forest | `#2E9E5B` |
| `13` | Mint | `#43FF91` | `26` | Plum | `#7B4FA8` |
| `27` | Team Color | (팀 색) | - | Custom | `"#rrggbb"` / `"#rrggbbaa"` |

---

## 5. 레이어 겹침(그리기) 순서

`index.js`의 `yL` 및 `TD` 기준 실제 그려지는 순서는 아래와 같다.

1. 부모가 없는(`mount* == -1`) 부품 중 `aboveBody: false`인 것들을 `order` 오름차순으로 그림.
2. 탱크 본체(`body`)를 그림.
3. 부모가 없는 부품 중 `aboveBody: true`인 것들을 `order` 오름차순으로 그림.
4. 어떤 부품에 자식(`mountPart` 등)이 붙어 있다면, 그 부모를 그릴 차례에:
   - 자식의 `aboveBody: false`인 것들 (`order` 오름차순)
   - 부모 자신
   - 자식의 `aboveBody: true`인 것들 (`order` 오름차순)
   순서로 묶여서 그려진다.
5. `order` 값이 같으면 `bodyShapes` -> `barrels` -> `turrets` 순으로 그려지므로, 순서를 헷갈리지 않으려면 모든 레이어에 `1, 2, 3, ...`처럼 서로 다른 `order` 번호를 부여한다(`tank_builder.py`가 자동으로 부여함).

---

## 6. Custom Sandbox 적용 방법 및 콘솔 명령어

1. `diep.io` 로그인 후 **Custom Servers -> Create Sandbox**로 본인 방을 만든다(팩 로드와 편집은 방장만 가능).
2. 게임 안에서 **Tank Editor**를 연다.
3. **Import** 버튼을 누르고 생성된 JSON 코드를 붙여넣은 뒤 **Import as new pack**(새 팩으로 가져오기) 또는 **Add to this pack**(현재 팩에 추가)을 클릭한다.
4. **Load into lobby**를 누르면 방 전체에 적용되고, 탱크 화면의 **Play** 버튼을 누르면 즉시 그 탱크로 스폰된다.
5. 개발자 콘솔(`Home` 키)에서 바로 커스텀 탱크로 바꿀 때:
   - `set_class c1` -> ID `100001` 탱크로 변신 (`c2` = `100002`, `cN` = `100000 + N`)
   - `set_level max` -> 최대 레벨로 올리기
   - `spawn_boss <보스이름>` -> 커스텀 보스 소환
   - `set_invulnerability <플레이어ID> true` -> 무적 켜기
