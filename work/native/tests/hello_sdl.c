/* M1 toolchain check: open an SDL3 window, clear it for half a second, print what was created, exit 0. */
#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <stdio.h>

int main(int argc, char **argv)
{
    (void)argc;
    (void)argv;
    if (!SDL_Init(SDL_INIT_VIDEO)) {
        printf("SDL_Init failed: %s\n", SDL_GetError());
        return 1;
    }
    SDL_Window *win;
    SDL_Renderer *ren;
    if (!SDL_CreateWindowAndRenderer("dw1 native: toolchain check", 640, 480, 0, &win, &ren)) {
        printf("window failed: %s\n", SDL_GetError());
        return 1;
    }
    Uint64 end = SDL_GetTicks() + 500;
    while (SDL_GetTicks() < end) {
        SDL_Event ev;
        while (SDL_PollEvent(&ev)) {
        }
        SDL_SetRenderDrawColor(ren, 32, 96, 160, 255);
        SDL_RenderClear(ren);
        SDL_RenderPresent(ren);
        SDL_Delay(16);
    }
    printf("SDL %d.%d.%d, renderer %s, pointer size %d\n", SDL_MAJOR_VERSION, SDL_MINOR_VERSION, SDL_MICRO_VERSION,
           SDL_GetRendererName(ren), (int)sizeof(void *));
    SDL_DestroyRenderer(ren);
    SDL_DestroyWindow(win);
    SDL_Quit();
    return 0;
}
