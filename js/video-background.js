/**
 * Rombines Dental Clinic - Dynamic Homepage Video Controller
 * Supports muted autoplay, playsInline mobile playback, seamless looping,
 * IntersectionObserver visibility pause/resume, dynamic API resolution,
 * and automatic static-banner fallback when disabled or unavailable.
 */

class VideoBackground {
  constructor(options = {}) {
    this.config = Object.assign(
      {
        containerSelector: "#hero-media",
        videoSelector: "#background-video",
        apiUrl: "",
        videoSrc: "",
        poster: "",
        mobileFallback: "",
        autoplay: true,
        muted: true,
        loop: true,
        playbackRate: 1,
      },
      options
    );

    this.container = document.querySelector(this.config.containerSelector);
    this.video = document.querySelector(this.config.videoSelector);
    this.heroElement = this.container ? this.container.closest(".hero") : null;

    this.isReducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.isSaveData = Boolean(navigator.connection && navigator.connection.saveData);
    this._currentSrc = "";
    this._observer = null;

    this.init();
  }

  init() {
    if (!this.container || !this.video) return;

    // Enforce muted, playsInline, loop, and no player controls on the public homepage
    this.video.muted = true;
    this.video.defaultMuted = true;
    this.video.controls = false;
    this.video.loop = this.config.loop;
    this.video.playbackRate = this.config.playbackRate;
    this.video.setAttribute("muted", "");
    this.video.setAttribute("playsinline", "");
    this.video.setAttribute("webkit-playsinline", "");
    this.video.setAttribute("disablepictureinpicture", "");

    if (this.isReducedMotion || this.isSaveData) {
      this.activateFallback();
      return;
    }

    this.attachEvents();

    // Use pre-rendered server URL immediately if present for zero-flicker paint
    if (this.config.videoSrc) {
      this.loadVideo(this.config.videoSrc);
    } else if (!this.config.apiUrl) {
      this.activateFallback();
    }

    // Fetch live published video state once from the Django API so admin changes reflect automatically
    if (this.config.apiUrl) {
      this.fetchActiveVideo();
    }
  }

  async fetchActiveVideo() {
    try {
      const resp = await fetch(this.config.apiUrl, {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-cache",
      });
      if (!resp.ok) {
        if (!this._currentSrc) this.activateFallback();
        return;
      }
      const data = await resp.json();
      if (data && data.enabled && data.has_video && data.video && data.video.url) {
        if (data.video.url !== this._currentSrc) {
          this.loadVideo(data.video.url);
        }
      } else {
        this.activateFallback();
      }
    } catch (_) {
      if (!this._currentSrc) this.activateFallback();
    }
  }

  activateFallback() {
    if (this.heroElement) {
      this.heroElement.classList.add("use-fallback");
    }
    if (this.video) {
      this.video.classList.remove("is-ready");
      this.video.style.display = "none";
      try {
        this.video.pause();
      } catch (_) {}
    }
    const posterImg = this.container ? this.container.querySelector("img") : null;
    if (posterImg) {
      if (!posterImg.getAttribute("src") && this.config.poster) {
        posterImg.src = this.config.poster;
      }
      posterImg.style.display = "block";
    }
  }

  loadVideo(src) {
    if (!src || !this.video) {
      this.activateFallback();
      return;
    }
    this._currentSrc = src;
    if (this.heroElement) {
      this.heroElement.classList.remove("use-fallback");
    }
    this.video.style.display = "block";
    this.video.src = src;
    this.video.load();

    const playPromise = this.video.play();
    if (playPromise !== undefined) {
      playPromise.catch(() => {
        this.activateFallback();
      });
    }
  }

  attachEvents() {
    this.video.addEventListener("canplay", () => {
      this.video.classList.add("is-ready");
    });

    this.video.addEventListener("playing", () => {
      this.video.classList.add("is-ready");
    });

    this.video.addEventListener("error", () => {
      this.activateFallback();
    });

    // Pause when scrolled offscreen and resume when visible to conserve battery/CPU
    if (typeof IntersectionObserver !== "undefined") {
      this._observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (!this._currentSrc || (this.heroElement && this.heroElement.classList.contains("use-fallback"))) {
              return;
            }
            if (entry.isIntersecting) {
              this.video.play().catch(() => {});
            } else {
              try {
                this.video.pause();
              } catch (_) {}
            }
          });
        },
        { threshold: 0.1 }
      );
      this._observer.observe(this.container);
    }
  }

  pause() {
    if (this.video) this.video.pause();
  }

  play() {
    if (this.video) this.video.play().catch(() => this.activateFallback());
  }
}

if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", () => {
    const customConfig = window.videoConfig || {};
    window.rombinesVideo = new VideoBackground(customConfig);
  });
}
