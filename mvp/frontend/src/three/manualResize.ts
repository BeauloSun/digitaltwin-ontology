/* Some embedded webviews ship a ResizeObserver that never fires, which leaves
   @react-three/fiber waiting forever for a first measurement (canvas stuck at
   300×150). This drop-in replacement measures immediately on observe() and then
   watches for size changes via a light interval + window resize — pass it to
   <Canvas resize={{ polyfill: ManualResizeObserver }}>. */

type Callback = (entries: { target: Element; contentRect: DOMRectReadOnly }[]) => void;

export class ManualResizeObserver {
  private cb: Callback;
  private els = new Map<Element, { w: number; h: number }>();
  private timer: number | null = null;
  private onWin = () => this.check(true);

  constructor(cb: Callback) {
    this.cb = cb;
  }

  private fire(el: Element) {
    const rect = el.getBoundingClientRect();
    this.els.set(el, { w: rect.width, h: rect.height });
    this.cb([{ target: el, contentRect: rect }]);
  }

  private check(force = false) {
    this.els.forEach((last, el) => {
      const rect = el.getBoundingClientRect();
      if (force || Math.abs(rect.width - last.w) > 0.5 || Math.abs(rect.height - last.h) > 0.5) {
        this.fire(el);
      }
    });
  }

  observe(el: Element) {
    this.fire(el);
    if (this.timer == null) {
      this.timer = window.setInterval(() => this.check(), 400);
      window.addEventListener('resize', this.onWin);
    }
  }

  unobserve(el: Element) {
    this.els.delete(el);
  }

  disconnect() {
    this.els.clear();
    if (this.timer != null) {
      clearInterval(this.timer);
      this.timer = null;
      window.removeEventListener('resize', this.onWin);
    }
  }
}
