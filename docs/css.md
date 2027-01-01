# CSS

The boilerplate bundles MiddleClass CSS locally in `assets/middleclass.css`. It provides classless styling for semantic HTML, reusable components, layout utilities, and light and dark color schemes. The shared head template loads the stylesheet without a CSS build step or external dependency.

## Native layout and components

Prefer native HTML and the existing utilities before writing custom CSS.

| Purpose | MiddleClass class or convention |
| --- | --- |
| Centered content with responsive page gutters | `.container` |
| Readable prose width | `.reading-width` |
| Vertical arrangement | `.stack` |
| Wrapping horizontal arrangement | `.cluster` |
| Responsive grid | `.columns` |
| Push an item toward the inline end | `.push-end` |
| Header and linked site brand | `.header-bar`, `.brand` |
| Actions | Native buttons and `.button` on action links |
| Card surfaces | `.card` |
| Scrollable tables | `.table-wrap` |
| Feedback | `.notice` with optional state classes |
| Icon-only links | `.icon-link` |
| Skip navigation | `.skip-link` |

Combine utilities with semantic markup. For example, a page can use `<main id="main-content" tabindex="-1">` with a nested `<div class="container reading-width">`. Use `.stack` for content that needs uniform vertical gaps; it resets the block margins of its direct children. Use `.cluster` for wrapping groups of links or buttons and `.columns` for grids that adapt to the available space.

The default header uses `.container.header-bar` and a direct `.brand` link. When adding actual navigation links, place a labeled `<nav>` next to the brand inside the header bar. Use native `details.dropdown` for disclosure menus when needed; the framework supports `.nav-expanded` and `.nav-compact` on navigation list items, with expanded navigation at `72rem` and above.

## Design variables

Use the framework's spacing and geometry tokens rather than reimplementing its layout rules.

| Token | Default |
| --- | --- |
| `--mc-content-width` | 72rem |
| `--mc-reading-width` | 48rem |
| `--mc-gutter` | clamp(1rem, 4vw, 2rem) |
| `--mc-radius` | 0.5rem |
| `--mc-radius-small` | 0.25rem |
| `--mc-border-width` | 1px |
| `--mc-space-1` through `--mc-space-8` | 0.25rem, 0.5rem, 0.75rem, 1rem, 1.5rem, 2rem, 3rem, 4rem |

Use `--mc-stack-space`, `--mc-cluster-space`, and `--mc-columns-space` to customize specific layout gaps. Semantic colors such as `--mc-background`, `--mc-surface`, `--mc-text`, `--mc-text-muted`, `--mc-accent`, and `--mc-focus` follow the stylesheet's light and dark palettes.

## Site-specific styling

Keep the bundled framework unchanged. If the site needs brand colors, custom artwork, or layouts beyond the native utilities, add a separate stylesheet such as `assets/style.css` and link it after MiddleClass in `templates/head.html`:

```html
<link rel="stylesheet" href="/assets/middleclass.css">
<link rel="stylesheet" href="/assets/style.css">
```

Add the second link only after creating the corresponding file. Complete standalone HTML pages manage their own stylesheet links.

Prefer small, scoped overrides and existing variables. Keep responsive layout in CSS rather than JavaScript. Avoid inline styles; the default Content Security Policy permits stylesheets served by the site but does not authorize inline styling. Preserve the native focus treatment, readable contrast, and usable link and button targets.

Run `python3 build.py`, review warnings, and check representative pages at narrow and wide viewport sizes, including keyboard navigation and both appearance modes. See [Accessibility](accessibility.md), [Performance](performance.md), and [Security Headers](security-headers.md).
