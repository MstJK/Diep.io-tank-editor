# diep.io Tank Editor AI Skill

Author / Co-Author: `mstjk`

An Agent Skill that enables AI assistants to design, build, validate, and visually preview custom `diep.io` Tank Editor blueprints (official Custom Sandbox v3 JSON pack format) from an uploaded image or character prompt.

## Installation

### 1. Install via Skills CLI (Recommended)

```bash
npx skills add MstJK/Diep.io-tank-editor
```

### 2. Manual Installation

1. Clone or download this repository:
   ```bash
   git clone https://github.com/MstJK/Diep.io-tank-editor.git
   ```
2. Copy `.agents/skills/diep-tank-editor` into your project's `.agents/skills/` directory or your AI agent's global skills folder.

## Quick Usage

Give your AI assistant an image or character name along with optional `size` and `quality` presets.
If omitted, both default to `medium`.

Prompt examples:

```text
Make mistik big size with advanced quality
```

```text
Make meli medium size with advanced quality
```

```text
Make this image small size with datasaving quality
```

```text
Make Homer Simpson face
```

## Size and Quality Presets

### 1. Size (`size`, default: `medium`)

| Preset | Scale | Recommended Radius | Description |
| --- | --- | --- | --- |
| `small` | `x0.65` | ~95 | Compact size close to standard tanks |
| `medium` | `x1.0` | ~145 | Default balanced ratio between outline width and detail |
| `big` | `x1.5` | ~220 | Large showcase size; fixed outline (`7.5`) appears thinner so fine details stay crisp |

### 2. Quality (`quality`, default: `medium`)

| Preset | Piece Budget | Description |
| --- | --- | --- |
| `datasaving` | <= 28 pieces | Lightweight build with smaller JSON size and minimal lag |
| `medium` | <= 48 pieces | Default balanced build for clarity and efficiency |
| `advanced` | up to 64 pieces | Uses up to 32 `bodyShapes` + 32 `barrels` for maximum detail |

## Examples

| mistik (`big` / `advanced`) | meli (`medium` / `advanced`) |
| :---: | :---: |
| <img src="assets/mistik-preview.png" alt="mistik tank preview" width="280" /> | <img src="assets/meli-preview.png" alt="meli tank preview" width="280" /> |

### 1. mistik (`big` size / `advanced` quality)

- Prompt: `Make mistik big size with advanced quality`
- Spec: `.agents/skills/diep-tank-editor/examples/mistik.spec.json`
- Pack: `.agents/skills/diep-tank-editor/examples/mistik.diep-pack.json`
- Specs: `size: big (x1.5)`, `quality: advanced`, `bodyShapes 30/32`, `barrels 29/32`, 59 pieces total (21.13 KB), `PASS`

### 2. meli (pinkrosegirl, `medium` size / `advanced` quality)

- Prompt: `Make meli medium size with advanced quality`
- Spec: `.agents/skills/diep-tank-editor/examples/meli.spec.json`
- Pack: `.agents/skills/diep-tank-editor/examples/meli.diep-pack.json`
- Specs: `size: medium (x1.0)`, `quality: advanced`, `bodyShapes 25/32`, `barrels 28/32`, 53 pieces total (19.44 KB), `PASS`

## Directory Structure

```text
.agents/skills/diep-tank-editor/
├── SKILL.md                           # Main skill instructions (author: mstjk)
├── templates/
│   ├── presets.json                   # Size and quality preset definitions
│   ├── spec-template.json             # Starter blueprint spec template
│   └── prompt-template.md             # Copy-paste prompt templates
├── references/
│   ├── tank-schema-and-limits.md      # Official v3 schema and diep.wasm limits
│   └── art-design-guide.md            # Piece budgeting, upright locking, and stroke guide
├── scripts/
│   ├── tank_builder.py                # Template generator, spec-to-v3 compiler, and decompiler
│   ├── tank_validator.py              # Official diep.wasm / index.js v3 rule validator
│   ├── tank_preview.py                # SVG/PNG renderer with side-by-side image comparison
│   └── palette_helper.py              # Coordinate grid overlay and HEX color sampler
└── examples/
    ├── mistik.spec.json               # mistik spec (big / advanced)
    ├── mistik.diep-pack.json          # mistik official v3 pack
    ├── meli.spec.json                 # meli (pinkrosegirl) spec
    └── meli.diep-pack.json            # meli official v3 pack
```

## CLI Commands

```bash
# 1. Generate a starter spec template
python .agents/skills/diep-tank-editor/scripts/tank_builder.py template --name mistik --size big --quality advanced -o work/mistik.spec.json

# 2. Build official v3 pack JSON (CLI flags override spec presets)
python .agents/skills/diep-tank-editor/scripts/tank_builder.py build work/mistik.spec.json --size big --quality advanced -o work/mistik.diep-pack.json

# 3. Validate against diep.io v3 rules
python .agents/skills/diep-tank-editor/scripts/tank_validator.py work/mistik.diep-pack.json

# 4. Render PNG preview and overlay comparison
python .agents/skills/diep-tank-editor/scripts/tank_preview.py work/mistik.diep-pack.json --png work/preview.png --compare input.jpg --radius 220
```

## How to Use in diep.io

1. Log in to `diep.io` and open **Custom Servers -> Create Sandbox**.
2. Open **Tank Editor** and click **Import**.
3. Paste the generated JSON code and click **Import as new pack** (or **Add to this pack**).
4. Click **Load into lobby** or **Play**.
5. To switch immediately from the console (`Home` key), run `set_class c1` (tank ID `100001`).
