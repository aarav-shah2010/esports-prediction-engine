/* Small shadcn/ui-inspired primitives for the no-build dashboard shell. */
window.ui = {
  badge(label, tone = "slate") {
    return `<span class="tag tag-${tone}">${String(label)}</span>`;
  },
  button(label, attributes = "") {
    return `<button class="button" ${attributes}>${String(label)}</button>`;
  },
  card(content, className = "") {
    return `<section class="table-card ${className}">${content}</section>`;
  },
};
