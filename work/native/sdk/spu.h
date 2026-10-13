/* Emulated PS1 SPU: 512 KB sound RAM, the register file at 0x1F801C00..0x1F801FFF, 24 ADPCM voices
 * (pitch counter, 4-point interpolation, ADSR, volumes, pitch modulation, noise), reverb. Output
 * at 44100 Hz stereo. The translated libspu programs it through Spu_Write16 / Spu_Read16; DMA
 * channel 4 lands in Spu_DmaWrite / Spu_DmaRead (sdk/snd_hw.c). From the DW2 PC port (CC0). */
#ifndef DW1_SPU_H
#define DW1_SPU_H

#include <stdint.h>

#define SPU_RAM_SIZE 0x80000

extern uint8_t Spu_Ram[SPU_RAM_SIZE];

void Spu_Reset(void);
void Spu_Write16(uint32_t off, uint16_t v);   /* offset from 0x1F801C00 */
uint16_t Spu_Read16(uint32_t off);
void Spu_DmaWrite(const uint32_t *src, uint32_t words);
void Spu_DmaRead(uint32_t *dst, uint32_t words);
/* n stereo frames (s16 L, R interleaved) at 44100 Hz. */
void Spu_Render(int16_t *out, int n);

#endif /* DW1_SPU_H */
