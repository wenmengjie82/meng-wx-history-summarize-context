# Design System

## Color Strategy
**Restrained** - 专业工具应保持克制，以内容为中心

### Primary Palette
- **Navy**: `oklch(0.25 0.02 250)` - 主文本、标题
- **Warm Orange**: `#D97757` - 强调、链接、数据
- **Slate**: `oklch(0.55 0.01 250)` - 次要文本

### Accent Colors
- **Amber**: `oklch(0.70 0.15 70)` - 警告、要点标记
- **Emerald**: `oklch(0.60 0.15 160)` - 积极信号、共识
- **Red**: `oklch(0.55 0.20 25)` - 风险提示

### Backgrounds
- **Paper**: `oklch(0.99 0.005 250)` - 主背景
- **Card**: `oklch(0.97 0.008 250)` - 卡片背景
- **Border**: `oklch(0.88 0.01 250)` - 分隔线

## Typography
- **Font Family**: Microsoft YaHei (微软雅黑) - 系统自带，渲染稳定
- **Scale**: 
  - Display: 22pt (主标题)
  - H1: 15pt (章节)
  - H2: 10.5pt (卡片标题)
  - Body: 9pt (正文)
  - Small: 7.5pt (元数据)
- **Line Height**: 1.5–1.6x for body, tighter for headings
- **Weight Contrast**: Regular (400) vs Bold (700), no medium weights

## Spacing System
- Base unit: 1mm
- Scale: 2mm, 3mm, 5mm, 8mm, 12mm, 20mm
- Rhythm: 内容组之间 5mm，章节之间 8mm

## Components

### Cards
- Border: 1pt solid Border color
- Corner radius: 8pt
- Padding: 10–12mm
- Background: Card color
- No shadows (print-friendly)

### Section Headers
- Prefix: Colored bullet (●)
- Underline: 0.5mm accent line, 80% width
- Spacing: 8mm before, 3mm after

### Stats Grid
- Equal-width columns
- Vertical dividers
- Emphasized numbers (13pt bold)
- Muted labels (7.5pt regular)

### Progress Bars
- Height: 3.5mm
- Border radius: 1.75mm
- Track: light gray
- Fill: brand warm orange
- Label + value on same line

## Print Considerations
- No shadows or blurs
- High contrast (WCAG AAA for body text)
- Avoid pure white backgrounds (cream tint)
- Page numbers centered at bottom
