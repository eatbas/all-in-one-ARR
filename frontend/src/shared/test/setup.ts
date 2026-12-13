/**
 * Global test setup: jest-dom matchers plus the jsdom polyfills that the
 * `ThemeProvider` and the Radix UI primitives depend on. Runs before every test
 * file (see `test.setupFiles` in `vite.config.ts`).
 */
import "@testing-library/jest-dom/vitest"
import { vi } from "vitest"

// jsdom 31.1+ evaluates `matchMedia` against its fixed 1024px, light-scheme
// viewport, which would make width queries environment-specific; `ThemeProvider`
// and some Radix primitives call it. Replace it with a deterministic stub that
// defaults to the "light" preference (`matches: false` for every query); tests
// that need OS-dark or `change` events override `window.matchMedia` locally.
window.matchMedia = vi.fn().mockImplementation((query: string) => ({
  matches: false,
  media: query,
  onchange: null,
  addEventListener: vi.fn(),
  removeEventListener: vi.fn(),
  addListener: vi.fn(),
  removeListener: vi.fn(),
  dispatchEvent: vi.fn(),
}))

// jsdom lacks `ResizeObserver`, which Radix observes for positioning.
class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
globalThis.ResizeObserver =
  ResizeObserverStub as unknown as typeof ResizeObserver

// jsdom lacks `IntersectionObserver`; the Trending grid uses one to drive its
// infinite scroll. Default to an inert stub so components can construct one;
// tests that need to simulate "scrolled into view" override
// `window.IntersectionObserver` locally (see Trending.test.tsx).
class IntersectionObserverStub {
  readonly root = null
  readonly rootMargin = ""
  readonly thresholds: ReadonlyArray<number> = []
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
  takeRecords(): IntersectionObserverEntry[] {
    return []
  }
}
globalThis.IntersectionObserver =
  IntersectionObserverStub as unknown as typeof IntersectionObserver

// Node 22+ ships built-in `localStorage`/`sessionStorage` globals that are
// unavailable without `--localstorage-file`; they shadow jsdom's Web Storage in
// the test env, so a bare `localStorage.clear()` throws on `undefined`. Install
// deterministic in-memory Storage for both so the suite behaves the same on
// every Node version; tests still `clear()` per `beforeEach` and may stub them
// locally (restored by `vi.unstubAllGlobals()`). Vitest 5 copies the jsdom
// globals as getter-only accessors, so plain assignment throws; define each one
// as a configurable, writable data property instead.
class MemoryStorage {
  private store = new Map<string, string>()
  get length(): number {
    return this.store.size
  }
  clear(): void {
    this.store.clear()
  }
  getItem(key: string): string | null {
    return this.store.get(key) ?? null
  }
  key(index: number): string | null {
    return [...this.store.keys()][index] ?? null
  }
  removeItem(key: string): void {
    this.store.delete(key)
  }
  setItem(key: string, value: string): void {
    this.store.set(key, String(value))
  }
}
/** Replace a Web Storage global with a fresh in-memory `MemoryStorage`. */
function installMemoryStorage(name: "localStorage" | "sessionStorage"): void {
  Object.defineProperty(globalThis, name, {
    configurable: true,
    writable: true,
    value: new MemoryStorage() as unknown as Storage,
  })
}
installMemoryStorage("localStorage")
installMemoryStorage("sessionStorage")

// jsdom does not implement `scrollIntoView`, which Radix calls when a
// menu/select opens; replace it with a no-op so interactions can proceed.
// Pointer capture is native since jsdom 31.1 (`hasPointerCapture` reports false
// and capture calls accept the mouse pointer), so it is not stubbed here.
Element.prototype.scrollIntoView = (): void => {}
