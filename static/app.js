// Make checkbox items toggle properly
document.querySelectorAll('.checkbox-item').forEach(item => {
  item.addEventListener('click', () => {
    const cb = item.querySelector('input[type=checkbox]');
    if (cb) cb.checked = !cb.checked;
  });
});
