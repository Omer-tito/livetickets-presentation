(function () {
  const slides = Array.from(document.querySelectorAll('.slide'));
  const decoScenes = Array.from(document.querySelectorAll('.deco-scene'));
  const total = slides.length;
  let current = 0;

  const prevBtn = document.getElementById('prevBtn');
  const nextBtn = document.getElementById('nextBtn');
  const progressFill = document.getElementById('progressFill');
  const currentLabel = document.getElementById('currentSlide');
  const totalLabel = document.getElementById('totalSlides');

  totalLabel.textContent = total;

  function render() {
    slides.forEach((slide, i) => {
      slide.classList.remove('active', 'prev-slide');
      if (i === current) {
        slide.classList.add('active');
      } else if (i < current) {
        slide.classList.add('prev-slide');
      }
    });
    if (decoScenes.length) {
      const sceneIndex = current % decoScenes.length;
      decoScenes.forEach((scene, i) => {
        scene.classList.toggle('active', i === sceneIndex);
      });
    }
    currentLabel.textContent = current + 1;
    progressFill.style.width = ((current + 1) / total) * 100 + '%';
    prevBtn.disabled = current === 0;
    nextBtn.disabled = current === total - 1;
    history.replaceState(null, '', '#' + (current + 1));
  }

  // Deep-link support: open with #3 to start on slide 3
  const hashSlide = parseInt(location.hash.replace('#', ''), 10);
  if (!isNaN(hashSlide) && hashSlide >= 1 && hashSlide <= total) {
    current = hashSlide - 1;
  }

  function goNext() {
    if (current < total - 1) {
      current++;
      render();
    }
  }

  function goPrev() {
    if (current > 0) {
      current--;
      render();
    }
  }

  nextBtn.addEventListener('click', goNext);
  prevBtn.addEventListener('click', goPrev);

  // Lightbox for images
  const lightbox = document.getElementById('lightbox');
  const lightboxImg = document.getElementById('lightboxImg');

  document.querySelectorAll('.slide-content img').forEach((img) => {
    img.addEventListener('click', () => {
      lightboxImg.src = img.src;
      lightboxImg.alt = img.alt;
      lightbox.classList.add('active');
    });
  });

  lightbox.addEventListener('click', () => {
    lightbox.classList.remove('active');
  });

  document.addEventListener('keydown', (e) => {
    if (lightbox.classList.contains('active')) {
      if (e.key === 'Escape') lightbox.classList.remove('active');
      return;
    }
    switch (e.key) {
      case 'ArrowLeft':
      case 'PageDown':
      case ' ':
        e.preventDefault();
        goNext();
        break;
      case 'ArrowRight':
      case 'PageUp':
        e.preventDefault();
        goPrev();
        break;
      case 'Home':
        current = 0;
        render();
        break;
      case 'End':
        current = total - 1;
        render();
        break;
    }
  });

  // Swipe support for touch devices
  let touchStartX = 0;
  document.addEventListener('touchstart', (e) => {
    touchStartX = e.changedTouches[0].screenX;
  });
  document.addEventListener('touchend', (e) => {
    const touchEndX = e.changedTouches[0].screenX;
    const diff = touchEndX - touchStartX;
    if (Math.abs(diff) > 50) {
      if (diff > 0) goPrev();
      else goNext();
    }
  });

  render();
})();
