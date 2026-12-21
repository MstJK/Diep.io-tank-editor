# diep.io Tank Editor 요청 탬플릿

작성자(Author / Co-Author): `mstjk`

아래 문장을 그대로 복사해서 `<대상>`, `<size>`, `<quality>`만 바꿔 AI에게 요청하면 됩니다.
크기(`size`)나 퀄리티(`quality`)를 적지 않으면 자동으로 기본값(`medium` / `medium`)이 적용됩니다.

## 1. 기본 요청 형식

```text
<대상 또는 첨부 이미지> <small|medium|big> size with <datasaving|medium|advanced> quality로 만들어줘
```

## 2. 상황별 복사 예시

- 고퀄리티 대형 탱크 (디테일 최대):
  ```text
  mistik big size with advanced quality로 만들어줘
  ```
- 기본 크기 + 기본 퀄리티 (옵션 생략 가능):
  ```text
  meli 만들어줘
  ```
- 가벼운 저용량 + 아담한 크기:
  ```text
  이 사진 small size with datasaving quality로 만들어줘
  ```
- 기존 탱크의 크기나 디테일만 바꾸기:
  ```text
  방금 만든 탱크 big size로 키워주고 눈 하이라이트 추가해줘
  ```

## 3. 옵션 요약

| 항목 | 선택값 | 기본값 | 설명 |
| --- | --- | --- | --- |
| `size` | `small`, `medium`, `big` | `medium` | 전체 크기 배율 (`0.65배` / `1.0배` / `1.5배`) |
| `quality` | `datasaving`, `medium`, `advanced` | `medium` | 목표 부품 예산 (`28조각 이하` / `48조각 이하` / `최대 64조각`) |
