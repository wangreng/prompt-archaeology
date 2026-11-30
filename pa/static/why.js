/* Mouse and keyboard share the same explanatory text; SVG titles work without JS. */
const explanation = document.getElementById('edge-explanation');
const fallback = explanation.textContent;
for (const edge of document.querySelectorAll('.dag-edge')) {
  const show = () => { explanation.textContent = edge.dataset.explanation; };
  const reset = () => { explanation.textContent = fallback; };
  edge.addEventListener('mouseenter', show);
  edge.addEventListener('focus', show);
  edge.addEventListener('mouseleave', () => { if (document.activeElement !== edge) reset(); });
  edge.addEventListener('blur', reset);
}
