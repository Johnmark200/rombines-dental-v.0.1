/**
 * Rombines Dental Clinic - Background Video Controller
 * Reusable component supporting autoplay, muted, looping, responsive fallbacks,
 * overlay control, and browser restriction resilience.
 */

class VideoBackground {
  /**
   * @param {Object} options Configuration options
   */
  constructor(options = {}) {
    this.config = Object.assign(
      {
        containerSelector: "#hero-media",
        videoSelector: "#background-video",
        overlaySelector: ".hero-overlay",
        videoSrc: "",
        poster: "https://images.pexels.com/photos/3845983/pexels-photo-3845983.jpeg?auto=compress&cs=tinysrgb&w=1280",
        mobileFallback: "https://images.pexels.com/photos/3845983/pexels-photo-3845983.jpeg?auto=compress&cs=tinysrgb&w=1280",
        autoplay: true,
        muted: true,
        loop: true,
        playbackRate: 1,
        overlayColor: "#0a222e",
        overlayOpacity: 0.55,
        startTime: 0,
        endTime: 0,
        breakpointMobile: 640
      },
      options
    );

    this.container = document.querySelector(this.config.containerSelector);
    this.video = document.querySelector(this.config.videoSelector);
    this.overlay = document.querySelector(this.config.overlaySelector);
    this.heroElement = this.container ? this.container.closest(".hero") : null;

    this.isReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.isSaveData = Boolean(navigator.connection && navigator.connection.saveData);
    this.isMobile = window.matchMedia(`(max-width: ${this.config.breakpointMobile}px)`).matches;

    this.init();
  }

  init() {
    if (!this.container || !this.video) return;

    // Apply overlay styling
    if (this.overlay) {
      this.overlay.style.backgroundColor = this.config.overlayColor;
      this.overlay.style.opacity = this.config.overlayOpacity;
    }

    // Set video element attributes
    this.video.muted = this.config.muted;
    this.video.defaultMuted = this.config.muted;
    this.video.loop = this.config.loop;
    this.video.playbackRate = this.config.playbackRate;
    this.video.setAttribute("playsinline", "");
    this.video.setAttribute("webkit-playsinline", "");

    // Check device capabilities and user preferences
    if (!this.config.videoSrc || this.isReducedMotion || this.isSaveData || this.isMobile) {
      this.activateFallback();
      return;
    }

    this.attachEvents();
    this.loadVideo();
  }

  activateFallback() {
    if (this.heroElement) {
      this.heroElement.classList.add("use-fallback");
    }
    if (this.video) {
      this.video.style.display = "none";
      try {
        this.video.pause();
      } catch (e) {
        /* ignore */
      }
    }

    // Ensure fallback poster exists in container
    let posterImg = this.container.querySelector("img");
    if (!posterImg) {
      posterImg = document.createElement("img");
      posterImg.className = "canva-image";
      posterImg.alt = "Rombines Dental Clinic care environment";
      posterImg.loading = "eager";
      this.container.appendChild(posterImg);
    }
    posterImg.src = this.isMobile && this.config.mobileFallback ? this.config.mobileFallback : this.config.poster;
    posterImg.style.display = "block";
  }

  loadVideo() {
    this.video.src = this.config.videoSrc;
    this.video.load();

    const playPromise = this.video.play();
    if (playPromise !== undefined) {
      playPromise.catch((error) => {
        console.warn("Video autoplay blocked by browser policy or network issue, using poster fallback:", error);
        this.activateFallback();
      });
    }
  }

  attachEvents() {
    this.video.addEventListener("error", () => {
      this.activateFallback();
    });

    this.video.addEventListener("loadedmetadata", () => {
      if (this.config.startTime > 0) {
        this.video.currentTime = this.config.startTime;
      }
    });

    if (this.config.endTime > this.config.startTime && this.config.endTime > 0) {
      this.video.addEventListener("timeupdate", () => {
        if (this.video.currentTime >= this.config.endTime) {
          this.video.currentTime = this.config.startTime;
          this.video.play().catch(() => this.activateFallback());
        }
      });
    }

    // Handle viewport resizing between desktop and mobile
    window.addEventListener("resize", () => {
      const nowMobile = window.matchMedia(`(max-width: ${this.config.breakpointMobile}px)`).matches;
      if (nowMobile !== this.isMobile) {
        this.isMobile = nowMobile;
        if (this.isMobile) {
          this.activateFallback();
        } else if (this.config.videoSrc && !this.isReducedMotion && !this.isSaveData) {
          if (this.heroElement) this.heroElement.classList.remove("use-fallback");
          if (this.video) {
            this.video.style.display = "block";
            this.video.play().catch(() => this.activateFallback());
          }
        }
      }
    });
  }

  // Public control methods
  pause() {
    if (this.video) this.video.pause();
  }

  play() {
    if (this.video) this.video.play().catch(() => this.activateFallback());
  }

  setOpacity(opacity) {
    if (this.overlay) {
      this.overlay.style.opacity = opacity;
    }
  }
}

if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", () => {
    const customConfig = window.videoConfig || {};
    window.rombinesVideo = new VideoBackground(customConfig);
  });
}
