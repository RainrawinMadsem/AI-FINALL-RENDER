// TTS (Text-to-Speech) Module
class TTSManager {
    constructor() {
        this.synth = window.speechSynthesis;
        this.voices = [];
        this.currentVoice = null;
        this.speaking = false;
        this.enabled = true;
        this.rate = 1.0;
        this.pitch = 1.0;
        this.volume = 1.0;
        this.loadVoices();
    }

    loadVoices() {
        this.voices = this.synth.getVoices();
        if (this.voices.length === 0) {
            setTimeout(() => this.loadVoices(), 100);
            return;
        }
        
        const thVoice = this.voices.find(v => v.lang.startsWith('th'));
        this.currentVoice = thVoice || this.voices[0];
    }

    getAvailableVoices() {
        const thVoices = this.voices.filter(v => v.lang.startsWith('th') || v.lang.startsWith('en'));
        return thVoices.length > 0 ? thVoices : this.voices;
    }

    speak(text, options = {}) {
        if (!this.enabled || !text) return;

        this.stop();

        let cleanText = text
            .replace(/<[^>]*>/g, ' ')
            .replace(/\[อ้างอิง:.*?\]/g, '')
            .replace(/📚|🚨|✅|⚠️|💖|🎵/g, '')
            .replace(/\s+/g, ' ')
            .trim();

        // แก้การออกเสียงชื่อระบบให้ถูกต้องทุกภาษา
        cleanText = cleanText
            .replace(/SABAIJAI/gi, 'สบายใจ')
            .replace(/sabaijai/gi, 'สบายใจ');

        if (!cleanText) return;

        const utterance = new SpeechSynthesisUtterance(cleanText);
        utterance.voice = this.currentVoice;
        utterance.rate = options.rate || this.rate;
        utterance.pitch = options.pitch || this.pitch;
        utterance.volume = options.volume || this.volume;

        utterance.onstart = () => {
            this.speaking = true;
            if (options.onStart) options.onStart();
        };

        utterance.onend = () => {
            this.speaking = false;
            if (options.onEnd) options.onEnd();
        };

        utterance.onerror = (event) => {
            console.error('TTS Error:', event);
            this.speaking = false;
        };

        this.synth.speak(utterance);
    }

    stop() {
        if (this.synth.speaking) {
            this.synth.cancel();
            this.speaking = false;
        }
    }

    pause() {
        if (this.synth.speaking && !this.synth.paused) {
            this.synth.pause();
        }
    }

    resume() {
        if (this.synth.paused) {
            this.synth.resume();
        }
    }

    setVoice(voiceIndex) {
        const voices = this.getAvailableVoices();
        if (voices[voiceIndex]) {
            this.currentVoice = voices[voiceIndex];
        }
    }

    setRate(rate) {
        this.rate = Math.max(0.1, Math.min(10, rate));
    }

    setPitch(pitch) {
        this.pitch = Math.max(0, Math.min(2, pitch));
    }

    setVolume(volume) {
        this.volume = Math.max(0, Math.min(1, volume));
    }

    toggle() {
        this.enabled = !this.enabled;
        if (!this.enabled) {
            this.stop();
        }
        return this.enabled;
    }
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = TTSManager;
}
