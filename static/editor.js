document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#builder-form');
  if (!form) return;

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  const root = $('.visual-builder');
  const uploadUrl = root?.dataset.uploadUrl || '';
  const csrf = $('#vb-csrf')?.value || '';
  const hidden = $('#sections-json');
  const list = $('#section-list');
  const preview = $('#preview-sections');
  const canvas = $('#live-preview');

  if (!hidden || !list || !preview || !canvas) {
    console.error('Tolipage editor: required editor elements are missing.');
    return;
  }

  const fields = {
    title: '.vb-page-brand',
    headline: '[data-live="headline"]',
    description: '[data-live="description"]',
    button: '[data-live="button"]'
  };

  let sections = [];
  try {
    const parsed = JSON.parse(hidden.value || '[]');
    sections = Array.isArray(parsed) ? parsed : [];
  } catch (error) {
    console.error('Could not read saved sections:', error);
    sections = [];
  }

  let selected = sections.length ? 0 : -1;
  let saving = false;

  const hist = [];
  let hi = -1, dirty = false;
  function step(d) {
    if (!hist[hi + d]) return;
    hi += d;
    sections = JSON.parse(hist[hi]);
    selected = Math.min(selected, sections.length - 1);
    render();
  }
  $('[data-editor-undo]')?.addEventListener('click', () => step(-1));
  $('[data-editor-redo]')?.addEventListener('click', () => step(1));
  form.addEventListener('input', () => { dirty = true; });
  $$('.tp-smart-button').forEach(b => b.addEventListener('click', e => {
    if ((dirty || hi > 0) && !confirm('Unsaved changes will be lost. Continue?')) e.preventDefault();
  }));

  function syncHidden() {
    hidden.value = JSON.stringify(sections);
    if (hist[hi] !== hidden.value) { hist.splice(++hi); hist.push(hidden.value); }
    const count = $('#section-count');
    if (count) count.textContent = `${sections.length}/20`;
  }

  function updateHeroField(key, value) {
    const selector = fields[key];
    if (selector) {
      const node = $(selector);
      if (node) {
        node.textContent =
          key === 'title' ? `✦ ${value}` :
          key === 'button' ? `${value} ↗` :
          value;
      }
    }

    if (key === 'background') {
      canvas.style.setProperty('--preview-bg', value);
    }

    if (key === 'accent') {
      canvas.style.setProperty('--preview-accent', value);
    }

    if (key === 'image') {
      const wrap = $('#hero-image-wrap');
      const img = $('#hero-image');
      if (wrap && img) {
        wrap.hidden = !value;
        if (value) img.src = value;
        else img.removeAttribute('src');
      }
    }
  }

  // Live update for the main landing-page properties.
  form.addEventListener('input', event => {
    const field = event.target;
    if (!field.matches('[data-preview]')) return;
    updateHeroField(field.dataset.preview, field.value);
  });

  // Also update color and image previews when a control changes without input.
  form.addEventListener('change', event => {
    const field = event.target;
    if (field.matches('[data-preview]')) {
      updateHeroField(field.dataset.preview, field.value);
    }
  });

  function drawPreview() {
    preview.replaceChildren();

    sections.forEach((item, index) => {
      const article = document.createElement('article');
      article.className = 'vb-preview-section';
      if (item.type === 'feature') article.classList.add('is-feature');
      if (item.type === 'testimonial') article.classList.add('is-review');
      if (item.type === 'cta') article.classList.add('is-cta');
      if (index === selected) article.classList.add('is-selected');
      article.dataset.index = String(index);

      const tag = document.createElement('span');
      tag.className = 'vb-preview-tag';
      tag.textContent = String(item.type || 'text').toUpperCase();

      const heading = document.createElement('h2');
      heading.textContent = item.title || 'Your section heading';

      const body = document.createElement('p');
      body.textContent = item.body || 'Your section content will appear here.';

      article.append(tag, heading, body);

      if (item.image_url) {
        const image = document.createElement('img');
        image.src = item.image_url;
        image.alt = item.title || 'Section image';
        image.className = 'vb-section-preview-image';
        article.append(image);
      }

      if (item.button_text) {
        const button = document.createElement('span');
        button.className = 'vb-preview-cta';
        button.textContent = `${item.button_text} ↗`;
        article.append(button);
      }

      article.addEventListener('click', () => {
        selected = index;
        render();
      });

      preview.append(article);
    });
  }

  function renderList() {
    list.replaceChildren();

    if (!sections.length) {
      const empty = document.createElement('div');
      empty.className = 'vb-list-empty';
      empty.textContent = 'No sections yet. Add your first block above.';
      list.append(empty);
      return;
    }

    sections.forEach((item, index) => {
      const row = document.createElement('button');
      row.type = 'button';
      row.draggable = true;
      row.dataset.dragIndex = String(index);
      row.className = 'vb-section-row';
      if (index === selected) row.classList.add('active');

      const symbols = {
        feature: '✧',
        testimonial: '❝',
        cta: '↗',
        text: 'Ｔ'
      };

      const icon = document.createElement('span');
      icon.className = 'vb-row-icon';
      icon.textContent = symbols[item.type] || 'Ｔ';

      const copy = document.createElement('span');
      copy.className = 'vb-row-copy';

      const title = document.createElement('b');
      title.textContent = item.title || `Untitled ${item.type || 'section'}`;

      const type = document.createElement('small');
      type.textContent = item.type || 'text';

      copy.append(title, type);

      const arrow = document.createElement('span');
      arrow.className = 'vb-row-arrow';
      arrow.textContent = '›';

      row.append(icon, copy, arrow);

      row.addEventListener('click', () => {
        selected = index;
        render();
      });

      row.addEventListener('dragstart', event => {
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', String(index));
        row.classList.add('is-dragging');
      });

      row.addEventListener('dragend', () => {
        row.classList.remove('is-dragging');
        $$('.vb-section-row', list).forEach(el => el.classList.remove('is-drop-target'));
      });

      row.addEventListener('dragover', event => {
        event.preventDefault();
        row.classList.add('is-drop-target');
      });

      row.addEventListener('dragleave', () => {
        row.classList.remove('is-drop-target');
      });

      row.addEventListener('drop', event => {
        event.preventDefault();
        row.classList.remove('is-drop-target');

        const from = Number(event.dataTransfer.getData('text/plain'));
        const to = index;

        if (
          Number.isInteger(from) &&
          from >= 0 &&
          from < sections.length &&
          from !== to
        ) {
          const moved = sections.splice(from, 1)[0];
          sections.splice(to, 0, moved);
          selected = to;
          render();
        }
      });

      list.append(row);
    });
  }

  function renderInspector() {
    const box = $('#section-properties');
    const empty = $('.vb-empty-selection');

    if (!box || !empty) return;

    if (selected < 0 || !sections[selected]) {
      box.hidden = true;
      empty.hidden = false;
      return;
    }

    const item = sections[selected];

    box.hidden = false;
    empty.hidden = true;

    if ($('#selected-type')) $('#selected-type').value = item.type || 'text';
    if ($('#selected-title')) $('#selected-title').value = item.title || '';
    if ($('#selected-body')) $('#selected-body').value = item.body || '';
    if ($('#selected-button')) $('#selected-button').value = item.button_text || '';
    if ($('#selected-image-url')) $('#selected-image-url').value = item.image_url || '';
  }

  function render() {
    syncHidden();
    renderList();
    drawPreview();
    renderInspector();
  }

  function updateSelected(key, value) {
    if (selected < 0 || !sections[selected]) return;

    sections[selected][key] = value;
    syncHidden();
    renderList();
    drawPreview();
  }

  $('#selected-type')?.addEventListener('change', event => {
    updateSelected('type', event.target.value);
  });

  $('#selected-title')?.addEventListener('input', event => {
    updateSelected('title', event.target.value);
  });

  $('#selected-body')?.addEventListener('input', event => {
    updateSelected('body', event.target.value);
  });

  $('#selected-button')?.addEventListener('input', event => {
    updateSelected('button_text', event.target.value);
  });

  $('#selected-image-url')?.addEventListener('input', event => {
    updateSelected('image_url', event.target.value);
  });

  $('#delete-selected')?.addEventListener('click', () => {
    if (selected < 0 || !sections[selected]) return;

    sections.splice(selected, 1);
    selected = sections.length
      ? Math.min(selected, sections.length - 1)
      : -1;

    render();
  });

  // Add new content sections.
  $$('[data-add]').forEach(button => {
    button.addEventListener('click', () => {
      if (sections.length >= 20) {
        alert('Maximum 20 sections allowed.');
        return;
      }

      const type = button.dataset.add;
      const defaults = {
        text: {
          title: 'Your heading',
          body: 'Add your text here.'
        },
        feature: {
          title: 'Why choose us?',
          body: 'Describe a useful feature or benefit.'
        },
        testimonial: {
          title: 'What our members say',
          body: 'Add a customer review or testimonial.'
        },
        cta: {
          title: 'Ready to get started?',
          body: 'Invite visitors to take the next step.',
          button_text: 'Get started'
        }
      };

      if (!defaults[type]) return;

      sections.push({ type, ...defaults[type] });
      selected = sections.length - 1;
      render();
    });
  });

  // Desktop / Mobile preview switch.
  $$('[data-device]').forEach(button => {
    button.addEventListener('click', () => {
      const device = button.dataset.device;

      $$('[data-device]').forEach(other => {
        const active = other === button;
        other.classList.toggle('active', active);
        other.setAttribute('aria-pressed', active ? 'true' : 'false');
      });

      canvas.classList.toggle('mobile-mode', device === 'mobile');
      canvas.classList.toggle('desktop-mode', device === 'desktop');
    });
  });

  async function uploadImage(fileInput, onDone) {
    const file = fileInput?.files?.[0];
    if (!file) return;

    if (!uploadUrl) {
      alert('Image upload URL is missing. Please reload the editor.');
      fileInput.value = '';
      return;
    }

    const allowedTypes = ['image/jpeg', 'image/png', 'image/webp', 'image/gif'];
    // Some Android gallery/file-picker providers leave File.type empty.
    // Let the server resolve the extension and verify the actual file signature.
    if (file.type && !allowedTypes.includes(file.type.toLowerCase())) {
      alert('Use a JPG, PNG, WEBP or GIF image.');
      fileInput.value = '';
      return;
    }

    if (file.size > 3 * 1024 * 1024) {
      alert('Image must be smaller than 3 MB.');
      fileInput.value = '';
      return;
    }

    const data = new FormData();
    data.append('image', file);
    data.append('csrf_token', csrf);

    try {
      const response = await fetch(uploadUrl, {
        method: 'POST',
        body: data,
        headers: csrf ? { 'X-CSRFToken': csrf } : {}
      });

      let result = {};
      try {
        result = await response.json();
      } catch (_) {
        throw new Error('Server returned an invalid response.');
      }

      if (!response.ok) {
        throw new Error(result.error || 'Image upload failed.');
      }

      if (!result.url) {
        throw new Error('Uploaded image URL was not returned.');
      }

      onDone(result.url);
    } catch (error) {
      alert(error.message || 'Image upload failed. Please try again.');
    } finally {
      fileInput.value = '';
    }
  }

  // Hero image: show immediately, then replace temporary URL with saved URL.
  $('#hero-image-upload')?.addEventListener('change', event => {
    const file = event.target.files?.[0];
    if (!file) return;

    const localUrl = URL.createObjectURL(file);
    const wrap = $('#hero-image-wrap');
    const img = $('#hero-image');
    const field = $('[name="image_url"]');

    if (wrap && img) {
      wrap.hidden = false;
      img.src = localUrl;
    }

    uploadImage(event.target, url => {
      if (field) {
        field.value = url;
        field.dispatchEvent(new Event('input', { bubbles: true }));
      } else {
        updateHeroField('image', url);
      }
      URL.revokeObjectURL(localUrl);
    }).then(() => {
      // Keep the temporary preview visible if upload fails.
      if (img && img.src === localUrl) {
        img.addEventListener('error', () => {
          if (wrap) wrap.hidden = true;
        }, { once: true });
      }
    });
  });

  // Section image: show immediately, then save the uploaded image URL.
  $('#section-image-upload')?.addEventListener('change', event => {
    const file = event.target.files?.[0];
    if (!file) return;

    if (selected < 0 || !sections[selected]) {
      alert('Please select a section first.');
      event.target.value = '';
      return;
    }

    const localUrl = URL.createObjectURL(file);
    const article = preview.querySelector(`[data-index="${selected}"]`);

    if (article) {
      let img = $('.vb-section-preview-image', article);
      if (!img) {
        img = document.createElement('img');
        img.className = 'vb-section-preview-image';
        article.append(img);
      }
      img.src = localUrl;
    }

    uploadImage(event.target, url => {
      updateSelected('image_url', url);
      const imageField = $('#selected-image-url');
      if (imageField) imageField.value = url;
      URL.revokeObjectURL(localUrl);
    });
  });

  // Prevent accidental double submission; let the server handle save/publish.
  form.addEventListener('submit', event => {
    if (saving) {
      event.preventDefault();
      return;
    }

    syncHidden();
    saving = true;

    const submitter = event.submitter;
    const isPublish = submitter?.classList.contains('vb-publish');

    setTimeout(() => $$('.vb-save, .vb-publish', form).forEach(button => {
      button.disabled = true;
      if (button === submitter) button.textContent = isPublish ? 'Publishing...' : 'Saving...';
    }), 0);

    const status = $('.vb-status');
    if (status) status.textContent = isPublish ? 'Publishing...' : 'Saving...';
  });

  // Set initial preview from the values already rendered by the server.
  $$('[data-preview]').forEach(field => {
    updateHeroField(field.dataset.preview, field.value);
  });

  render();
});
                           
