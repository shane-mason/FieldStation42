function randomOtherIndex(playlist, current) {
    if (playlist.length <= 1) return 0;
    let next;
    do { next = Math.floor(Math.random() * playlist.length); } while (next === current);
    return next;
}

class PPVViewer {
    constructor(config = {}) {
        // Container elements
        this.container = document.getElementById('ppvContainer');
        this.backgroundLayer = document.getElementById('backgroundLayer');
        this.loadingOverlay = document.getElementById('loadingOverlay');

        // Display elements
        this.currentImage = document.getElementById('currentImage');
        this.noImage = document.getElementById('noImage');
        this.contentTitle = document.getElementById('contentTitle');
        this.contentDetails = document.getElementById('contentDetails');
        this.contentDescription = document.getElementById('contentDescription');
        this.slideCounter = document.getElementById('slideCounter');

        this.config = {
            channelNumber: null,
            variation: 'modern',
            cssOverride: null,
            backgroundImage: null,
            bgColor: null,
            slideDuration: 10000, // 10 seconds per slide
            musicPath: null,
            randomMusic: true,
            ...config
        };

        this.topContents = [];
        this.categories = [];
        this.openCategory = null;
        this.ring = [];
        this.currentIndex = 0;
        this.slideshowTimer = null;
        this.slideDirection = 'up'; // Track slide direction: 'up' or 'down'

        // Music playlist
        this.bgMusicPlayer = document.getElementById('bgMusicPlayer');
        this.musicPlaylist = [];
        this.currentMusicIndex = 0;

        this.init();
    }

    async init() {
        await this.loadTheme(this.config.variation);
        await this.loadContent();
        await this.loadMusicPlaylist();
        this.setupKeyboardNavigation();
        this.applyConfiguration();
        this.setupBackgroundMusic();
        this.startSlideshow();
    }

    loadTheme(name) {
        return new Promise((resolve) => {
            const link = document.createElement('link');
            link.rel = 'stylesheet';
            link.href = `themes/${name}.css`;
            link.addEventListener('load', resolve);
            link.addEventListener('error', () => {
                console.warn(`PPV theme "${name}" not found, using defaults.`);
                resolve();
            });
            document.head.appendChild(link);
        });
    }

    async loadContent() {
        if (!this.config.channelNumber) {
            this.showError('No channel number specified');
            return;
        }

        try {
            // Build API URL
            let apiUrl = `ppv/${this.config.channelNumber}`;
            if (this.config.variation && this.config.variation !== 'modern') {
                apiUrl += `?variation=${encodeURIComponent(this.config.variation)}`;
            }

            const response = await window.fs42Api.get(apiUrl);

            this.topContents = response.contents || [];
            this.categories = response.categories || [];
            this.ring = this.buildTopRing();

            // Hide loading overlay
            this.loadingOverlay.classList.add('hidden');

            if (this.ring.length > 0) {
                this.showSlide(this.firstAutoIndex());
            } else {
                this.showError('No content available');
            }
        } catch (error) {
            console.error('Error loading PPV content:', error);
            this.showError(`Failed to load content: ${error.message || 'Unknown error'}`);
        }
    }

    buildTopRing() {
        return [
            ...this.topContents.map(content => ({ type: 'movie', content })),
            ...this.categories.map(category => ({ type: 'category', category })),
        ];
    }

    buildCategoryRing(contents) {
        return [
            ...contents.map(content => ({ type: 'movie', content })),
            { type: 'back' },
        ];
    }

    autoType() {
        return this.ring.some(entry => entry.type === 'movie') ? 'movie' : 'category';
    }

    firstAutoIndex() {
        return Math.max(0, this.ring.findIndex(entry => entry.type === this.autoType()));
    }

    showSlide(index) {
        if (index < 0 || index >= this.ring.length) return;

        this.currentIndex = index;
        const entry = this.ring[index];

        this.slideCounter.textContent = `${index + 1}/${this.ring.length}`;

        if (entry.type === 'category') {
            const count = entry.category.content_count;
            this.showCard(entry.category.name, 'CATEGORY', `${count} ${count === 1 ? 'title' : 'titles'}`, 'Press ENTER to browse');
            return;
        }
        if (entry.type === 'back') {
            this.showCard('◀ BACK', 'Back to all titles', this.openCategory || '', 'Press ENTER to return');
            return;
        }

        const content = entry.content;
        if (this.noImage.classList.contains('card')) {
            this.noImage.classList.remove('card');
            this.noImage.textContent = 'NO PREVIEW AVAILABLE';
            if (content.has_image) this.noImage.classList.remove('visible');
        }

        // Update text content
        this.contentTitle.textContent = content.nfo?.title || content.filename;
        this.contentDetails.textContent = content.nfo?.info || '';
        this.contentDescription.textContent = content.nfo?.description || '';

        // Update image with vertical slide effect
        if (content.has_image && content.image_url) {
            // Slide out current image in the appropriate direction
            const slideOutClass = this.slideDirection === 'up' ? 'slide-out-up' : 'slide-out-down';
            const slideInClass = this.slideDirection === 'up' ? 'slide-in-up' : 'slide-in-down';

            this.currentImage.classList.add(slideOutClass);

            setTimeout(() => {
                if (this.ring[this.currentIndex] !== entry) return;

                // Reset all transition classes
                this.currentImage.classList.remove('visible', 'slide-out-up', 'slide-out-down', 'slide-in-up', 'slide-in-down');

                // Load new image
                this.currentImage.src = content.image_url;

                // Start with slide-in position
                this.currentImage.classList.add(slideInClass);
                this.currentImage.style.display = 'block';
                this.noImage.classList.remove('visible');

                // Force reflow to ensure transition works
                this.currentImage.offsetHeight;

                // Slide in to visible position
                this.currentImage.classList.remove(slideInClass);
                this.currentImage.classList.add('visible');

                // Handle image load errors
                this.currentImage.onerror = () => {
                    console.warn('Failed to load image:', content.image_url);
                    this.currentImage.classList.remove('visible');
                    this.currentImage.style.display = 'none';
                    this.noImage.classList.add('visible');
                };
            }, 500); // Wait for slide out
        } else {
            // No image available
            this.currentImage.classList.remove('visible');
            this.currentImage.style.display = 'none';
            this.noImage.classList.add('visible');
        }
    }

    showCard(cardText, title, details, description) {
        this.contentTitle.textContent = title;
        this.contentDetails.textContent = details;
        this.contentDescription.textContent = description;

        this.currentImage.classList.remove('visible', 'slide-out-up', 'slide-out-down', 'slide-in-up', 'slide-in-down');
        this.currentImage.style.display = 'none';
        this.noImage.textContent = cardText;
        this.noImage.classList.add('card', 'visible');
    }

    startSlideshow() {
        // Clear any existing timer
        if (this.slideshowTimer) {
            clearInterval(this.slideshowTimer);
        }

        // Auto-advance every 10 seconds (or configured duration)
        this.slideshowTimer = setInterval(() => {
            this.autoAdvance();
        }, this.config.slideDuration);
    }

    stopSlideshow() {
        if (this.slideshowTimer) {
            clearInterval(this.slideshowTimer);
            this.slideshowTimer = null;
        }
    }

    autoAdvance() {
        if (this.ring.length === 0) return;
        const type = this.autoType();
        for (let step = 1; step <= this.ring.length; step++) {
            const index = (this.currentIndex + step) % this.ring.length;
            if (this.ring[index].type === type) {
                this.slideDirection = 'up';
                this.showSlide(index);
                return;
            }
        }
    }

    nextSlide() {
        if (this.ring.length === 0) return;
        this.slideDirection = 'up'; // Moving to next slides up
        const nextIndex = (this.currentIndex + 1) % this.ring.length;
        this.showSlide(nextIndex);
    }

    previousSlide() {
        if (this.ring.length === 0) return;
        this.slideDirection = 'down'; // Moving to previous slides down
        const prevIndex = (this.currentIndex - 1 + this.ring.length) % this.ring.length;
        this.showSlide(prevIndex);
    }

    setupKeyboardNavigation() {
        document.addEventListener('keydown', (e) => {
            // Only react to keys injected via /player/web/key (remote controller or web remote)
            if (e.isTrusted) return;
            switch (e.key) {
                case 'PageUp':
                    e.preventDefault();
                    this.nextSlide();
                    // Reset slideshow timer
                    this.startSlideshow();
                    break;
                case 'PageDown':
                    e.preventDefault();
                    this.previousSlide();
                    // Reset slideshow timer
                    this.startSlideshow();
                    break;
                case 'Enter':
                    e.preventDefault();
                    this.confirmSelection();
                    break;
                case 'p':
                case 'P':
                    // Pause/resume slideshow
                    e.preventDefault();
                    if (this.slideshowTimer) {
                        this.stopSlideshow();
                        console.log('Slideshow paused');
                    } else {
                        this.startSlideshow();
                        console.log('Slideshow resumed');
                    }
                    break;
            }
        });
    }

    async confirmSelection() {
        const entry = this.ring[this.currentIndex];
        if (!entry) return;

        if (entry.type === 'category') {
            await this.openCategoryEntry(entry.category);
            return;
        }
        if (entry.type === 'back') {
            this.closeCategory();
            return;
        }

        const selectedContent = entry.content;

        console.log('Content selected:', selectedContent);

        // Stop slideshow while playing
        this.stopSlideshow();

        try {
            // Call the play_file API
            const response = await window.fs42Api.post(
                `ppv/${this.config.channelNumber}/play_file`,
                { file_path: selectedContent.video_path }
            );

            console.log('Play command sent:', response);

            // Optionally show a brief confirmation
            // For now, we'll just log it - the video should start playing
            // When the video ends, the player will return to the PPV channel
            // and the slideshow will resume automatically

        } catch (error) {
            console.error('Error sending play command:', error);
            alert(`Failed to play: ${error.detail || error.message}\n\nPress OK to resume slideshow.`);
            // Resume slideshow on error
            this.startSlideshow();
        }
    }

    async openCategoryEntry(category) {
        try {
            const response = await window.fs42Api.get(
                `ppv/${this.config.channelNumber}?category=${encodeURIComponent(category.name)}`
            );
            this.openCategory = category.name;
            this.ring = this.buildCategoryRing(response.contents || []);
            this.slideDirection = 'up';
            this.showSlide(0);
            this.startSlideshow();
        } catch (error) {
            console.error('Error loading category:', error);
        }
    }

    closeCategory() {
        const name = this.openCategory;
        this.openCategory = null;
        this.ring = this.buildTopRing();
        const index = this.ring.findIndex(entry => entry.type === 'category' && entry.category.name === name);
        this.slideDirection = 'down';
        this.showSlide(index >= 0 ? index : this.firstAutoIndex());
        this.startSlideshow();
    }

    applyConfiguration() {
        // Set background image or color from URL params
        if (this.config.backgroundImage) {
            this.backgroundLayer.style.backgroundImage = `url(${this.config.backgroundImage})`;
        } else if (this.config.bgColor) {
            this.container.style.background = this.config.bgColor;
        }

        // Load optional CSS override on top of the theme
        if (this.config.cssOverride) {
            const link = document.createElement('link');
            link.rel = 'stylesheet';
            link.href = this.config.cssOverride;
            link.onerror = () => console.warn('Failed to load CSS override:', this.config.cssOverride);
            document.head.appendChild(link);
        }
    }

    showError(message) {
        this.loadingOverlay.classList.remove('hidden');
        this.loadingOverlay.innerHTML = `
            <div class="loading-text" style="color: #ff4444;">
                Error: ${message}
            </div>
        `;
    }

    async loadMusicPlaylist() {
        try {
            if (this.config.musicPath) {
                const response = await fetch(`/media/list?path=${encodeURIComponent(this.config.musicPath)}&type=audio`);
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                const data = await response.json();
                this.musicPlaylist = data.files || [];
            } else {
                const response = await fetch('music_playlist.json');
                if (!response.ok) {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                const data = await response.json();
                this.musicPlaylist = data.music_files || [];
            }
            console.log('Loaded music playlist:', this.musicPlaylist);
        } catch (error) {
            console.warn('Failed to load music playlist:', error);
            // Continue without music
            this.musicPlaylist = [];
        }
    }

    setupBackgroundMusic() {
        if (!this.bgMusicPlayer || this.musicPlaylist.length === 0) {
            console.log('No background music available');
            return;
        }

        // Set initial volume
        this.bgMusicPlayer.volume = 0.3;

        // Load first track
        if (this.config.randomMusic) {
            this.playMusicTrack(Math.floor(Math.random() * this.musicPlaylist.length));
        } else {
            this.playMusicTrack(0);
        }

        // When a track ends, play the next one
        this.bgMusicPlayer.addEventListener('ended', () => {
            this.playNextTrack();
        });

        // Handle errors by skipping to next track
        this.bgMusicPlayer.addEventListener('error', (e) => {
            console.warn('Error loading music track:', this.musicPlaylist[this.currentMusicIndex], e);
            this.playNextTrack();
        });
    }

    playMusicTrack(index) {
        if (index < 0 || index >= this.musicPlaylist.length) {
            index = 0;
        }

        this.currentMusicIndex = index;
        this.bgMusicPlayer.src = this.musicPlaylist[index];

        // Try to play the music
        this.bgMusicPlayer.play().then(() => {
            console.log('Playing background music:', this.musicPlaylist[index]);
        }).catch(error => {
            console.warn('Background music autoplay failed:', error);
            // This is expected in some browsers - user interaction may be required
        });
    }

    playNextTrack() {
        if (this.config.randomMusic) {
            this.playMusicTrack(randomOtherIndex(this.musicPlaylist, this.currentMusicIndex));
            return;
        }
        // Loop back to first track after last one
        const nextIndex = (this.currentMusicIndex + 1) % this.musicPlaylist.length;
        this.playMusicTrack(nextIndex);
    }

    // Static method to create viewer from URL parameters
    static fromURLParams() {
        const params = new URLSearchParams(window.location.search);

        const channelNumber = params.get('channel');
        if (!channelNumber) {
            console.error('No channel parameter provided');
            return null;
        }

        const config = {
            channelNumber: parseInt(channelNumber),
            variation: params.get('variation') || 'modern',
            cssOverride: params.get('css') || null,
            backgroundImage: params.get('bg') || null,
            bgColor: params.get('bg_color') || null,
            slideDuration: parseInt(params.get('duration')) || 10000,
            musicPath: params.get('music') || null,
            randomMusic: params.get('random_music') !== 'false'
        };

        return new PPVViewer(config);
    }
}

// API for external control
window.PPVViewer = PPVViewer;

// Initialize viewer on page load
document.addEventListener('DOMContentLoaded', () => {
    window.currentPPVViewer = PPVViewer.fromURLParams();

    if (!window.currentPPVViewer) {
        document.getElementById('loadingOverlay').innerHTML = `
            <div class="loading-text" style="color: #ff4444;">
                Error: No channel specified. Please add ?channel=XX to the URL
            </div>
        `;
    }
});
