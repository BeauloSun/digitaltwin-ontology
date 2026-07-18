/* Dev-only escape hatch: some embedded webviews suspend requestAnimationFrame
   (document reports "hidden"), which freezes the r3f render loop. This exposes
   window.__advance(frames) so tooling can step frames manually. No effect on
   production builds or normal browsers. */
import { advance } from '@react-three/fiber';

declare global {
  interface Window { __advance?: (frames?: number) => number }
}

if (import.meta.env.DEV && typeof window !== 'undefined' && !window.__advance) {
  window.__advance = (frames = 1) => {
    for (let i = 0; i < frames; i++) {
      /* r3f's clock measures real time; rewind oldTime so each stepped frame
         reports a ~16.7ms delta to useFrame animations */
      for (const key of ['__three', '__sphereThree']) {
        const state = (window as unknown as Record<string, { clock?: { oldTime: number } }>)[key];
        if (state?.clock) state.clock.oldTime = performance.now() - 16.7;
      }
      advance(performance.now(), true);
    }
    return frames;
  };
}
