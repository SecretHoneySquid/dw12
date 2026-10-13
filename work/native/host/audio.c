/* Audio output: the SPU's 44.1 kHz stereo frames, one VBlank's worth per call, into an SDL3 audio
 * stream. The VBlank clock and the sound card's clock drift apart slowly, so the SPU renders up to
 * 0.5% more or fewer frames per VBlank (Host_AudioRateFactor, a pitch change nobody hears) to hold
 * the queue near two VBlanks; only a long stall (a window drag) drops queued sound. */
#include <stdio.h>
#include <stdlib.h>

#include <SDL3/SDL.h>

#include "host.h"

static SDL_AudioStream *stream;
static int state; /* 0 not opened yet, 1 playing, -1 no audio (hidden run or no device) */

static int open_stream(void)
{
    SDL_AudioSpec spec;
    if (state != 0) return state > 0;
    if (Host_Hidden() || !SDL_InitSubSystem(SDL_INIT_AUDIO)) {
        state = -1;
        return 0;
    }
    spec.format = SDL_AUDIO_S16;
    spec.channels = 2;
    spec.freq = 44100;
    stream = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, NULL, NULL);
    if (stream == NULL) {
        printf("[audio] no audio device: %s\n", SDL_GetError());
        state = -1;
        return 0;
    }
    SDL_ResumeAudioStreamDevice(stream);
    state = 1;
    printf("[audio] 44100 Hz stereo\n");
    return 1;
}

/* --wav PATH (tests): everything the SPU renders, as a 44.1 kHz stereo WAV file. */
static FILE *wav;
static uint32_t wav_frames;

static void wav_header(void)
{
    uint32_t data = wav_frames * 4, riff = 36 + data, fmt_size = 16, rate = 44100, bytes = 44100 * 4;
    uint16_t pcm = 1, channels = 2, align = 4, bits = 16;
    fseek(wav, 0, SEEK_SET);
    fwrite("RIFF", 1, 4, wav); fwrite(&riff, 4, 1, wav); fwrite("WAVEfmt ", 1, 8, wav);
    fwrite(&fmt_size, 4, 1, wav); fwrite(&pcm, 2, 1, wav); fwrite(&channels, 2, 1, wav);
    fwrite(&rate, 4, 1, wav); fwrite(&bytes, 4, 1, wav); fwrite(&align, 2, 1, wav); fwrite(&bits, 2, 1, wav);
    fwrite("data", 1, 4, wav); fwrite(&data, 4, 1, wav);
    fseek(wav, 0, SEEK_END);
}

static void wav_close(void)
{
    if (wav != NULL) {
        wav_header();
        fclose(wav);
        wav = NULL;
    }
}

void Host_AudioQueue(const int16_t *frames, int n)
{
    int queued;
    if (Host_WavPath() != NULL) {
        if (wav == NULL && wav_frames == 0) {
            wav = fopen(Host_WavPath(), "wb");
            if (wav != NULL) {
                wav_header();
                atexit(wav_close);
            }
        }
        if (wav != NULL) {
            fwrite(frames, 4, (size_t)n, wav);
            wav_frames += (uint32_t)n;
        }
    }
    if (!open_stream()) return;
    queued = SDL_GetAudioStreamQueued(stream);
    if (queued > 44100 * 4 / 7) {
        /* more than 140 ms waiting (the game ran in a burst after a stall): start over from now */
        SDL_ClearAudioStream(stream);
        if (getenv("DW1_AUDIO_LOG") != NULL) printf("[audio] VBlank %u: queue cleared\n", Host_VBlankCount());
    }
    SDL_PutAudioStreamData(stream, frames, n * 4);
}

#define TARGET_FRAMES 1470 /* two VBlanks */

double Host_AudioRateFactor(void)
{
    static unsigned logged;
    double queued, err, factor;
    if (state <= 0) return 1.0;
    queued = SDL_GetAudioStreamQueued(stream) / 4.0;
    err = (TARGET_FRAMES - queued) / TARGET_FRAMES;
    if (err > 1.0) err = 1.0;
    if (err < -1.0) err = -1.0;
    factor = 1.0 + 0.005 * err;
    if (getenv("DW1_AUDIO_LOG") != NULL && Host_VBlankCount() - logged >= 120) {
        logged = Host_VBlankCount();
        printf("[audio] VBlank %u: %.0f frames queued, rate %.4f\n", logged, queued, factor);
    }
    return factor;
}
