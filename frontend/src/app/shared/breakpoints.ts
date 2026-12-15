/**
 * The one layout breakpoint (docs/UI_DESIGN.md): side nav and filter column above it, top bar
 * and filter sheet at or below it. CSS cannot import this, so every `@media (max-width: 720px)`
 * (app.ts, styles.scss, vacancies.page.scss, pipeline.page.ts) is its twin: change them together.
 */
export const WIDE = '(min-width: 721px)';
