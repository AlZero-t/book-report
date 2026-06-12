# references/mermaid-rendering-pitfalls.md

# Mermaid 关系图渲染的实战坑

## 核心坑：字号太小

Mermaid **默认字号 14px**，在 960px 宽度页面里，节点名和连线文字**完全看不清**。

**修复**（已经在模板里固化，**不要改回默认**）：

```javascript
mermaid.initialize({
  startOnLoad: true,
  theme: 'base',
  securityLevel: 'loose',
  themeVariables: {
    fontFamily: 'PingFang SC, Microsoft YaHei, sans-serif',
    fontSize: '20px',
    fontWeight: '600'
  },
  flowchart: {
    htmlLabels: true,
    curve: 'basis',
    nodeSpacing: 60,
    rankSpacing: 80,
    padding: 12,
    useMaxWidth: true
  }
});
```

CSS 也要补：
```css
.mermaid .nodeLabel, .mermaid .edgeLabel {
  font-size: 16px !important;
  font-weight: 600;
}
.mermaid-wrap svg { font-size: 18px !important; }
```

## 节点数限制

- **< 20 节点**：清晰可读
- **20-25 节点**：拥挤但能看（白鹿原 19 / 围城 26 都在这个区间）
- **> 25 节点**：必拆 2 张

## 布局方向 TD vs LR（**实测踩坑**）

- **`flowchart TD`**（垂直布局）：节点会按层向下铺，**底部行节点挤在一起 → 文字重叠/截断**。
  实测：~10 节点的图用 TD 就会出现底部节点标签互相覆盖，vision QA 一次失败。
- **`flowchart LR`**（横向布局）：**字符多但节点少的图（< 15 节点）首选**。
  实测：同样 ~10 节点改 LR 后，文字不再重叠，可读性 OK。
- **判断规则**：
  - 节点数 < 15、关系有方向性 → **LR**
  - 节点数 ≥ 15、层级清晰（如家族/朝代）→ TD，但要缩短 label + 加 `width` 约束
  - 不确定 → **优先 LR**（因为视野宽），TD 在窄屏下必重叠

## SVG 容器宽度约束（修重叠）

```css
.mermaid svg { max-width: 100% !important; height: auto !important; }
```
即使布局对了，SVG 默认按 `useMaxWidth` 缩放后，节点 label 可能被裁剪。
强制 `max-width: 100%` + `height: auto` 让 SVG 跟着容器走，节点 label 有空间显示。

## 节点颜色 classDef 模式（已验证）

```mermaid
classDef main fill:#fde8e3,stroke:#c0392b,stroke-width:3px,color:#222
classDef other fill:#eef5fa,stroke:#5dade2,stroke-width:2px,color:#222
classDef family fill:#fef9e7,stroke:#f39c12,stroke-width:2px,color:#222
```

3 色（红=主角/黄=家族/蓝=支线）最适合中文文学。

## 关系符号

- `---` 普通关系
- `===` 粗线（夫妻/恋人/挚友）
- `-.->` 虚线（暧昧/暗恋/单恋/未完成）

**带文字的关系**：`A ===|夫妻| B`（符号 + 文字 + 符号包围节点）

## 已知 Mermaid 坑

1. **flowchart vs graph**：`flowchart` (新) > `graph` (旧)。新版本推荐 `flowchart`
2. **subgraph 标题带中文/特殊字符**：用引号包，`subgraph SUN["孙家（双水村）"]`
3. **HTML 标签里别用 `<br/>`**：用空格或换行符
4. **Mermaid CDN**：用 `https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js`，**不要用 unpkg**（国内访问慢）
5. **必须联网加载 CDN**：HTML 离线时关系图区域会显示源代码（用户能看但无渲染）

## 验证清单

跑完 HTML 报告后必须**用浏览器打开看一次**：
- 节点文字能读清吗？（字号够大？）
- 连线文字（"夫妻"/"恋人"）能看清吗？
- 颜色分类在视觉上区分明显吗？

**不要在没打开浏览器的情况下宣称"关系图渲染成功"**——Mermaid 是 JS 渲染，可能有 CDN 拉取失败、字符编码问题等。

## 视觉验证的硬上限（**用户偏好**）

- 用 `browser_vision` 看 Mermaid 渲染效果，**截图迭代 ≤ 2 轮**。
- 第 1 轮失败：修布局/字号/label 长度，**不修颜色/箭头样式**（这些是 nice-to-have，纠缠就是过度设计）。
- 第 2 轮仍有问题：交付时附"已知：XX 节点 label 略挤"提示，不再迭代。
- 超过 2 轮 = 过度设计。**用户的规则是"先看效果再决策"，但不是"看到完美"**。
