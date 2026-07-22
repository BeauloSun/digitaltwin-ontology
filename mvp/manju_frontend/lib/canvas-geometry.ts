/**
 * Geometry primitives for the home canvas.
 *
 * World coordinates are independent of zoom. `panX` and `panY` are measured
 * in screen pixels, which keeps pointer panning predictable at every zoom.
 */

export interface Point {
  readonly x: number;
  readonly y: number;
}

export interface Size {
  readonly width: number;
  readonly height: number;
}

export interface CanvasViewport {
  readonly panX: number;
  readonly panY: number;
  readonly zoom: number;
}

export interface WorldBounds {
  readonly minX: number;
  readonly minY: number;
  readonly maxX: number;
  readonly maxY: number;
}

export const MIN_CANVAS_ZOOM = 0.25;
export const MAX_CANVAS_ZOOM = 2.5;

export const DEFAULT_CANVAS_VIEWPORT: CanvasViewport = Object.freeze({
  panX: 0,
  panY: 0,
  zoom: 1,
});

const ZERO_POINT: Point = Object.freeze({ x: 0, y: 0 });

export function clampZoom(zoom: number): number {
  if (!Number.isFinite(zoom)) return DEFAULT_CANVAS_VIEWPORT.zoom;
  return Math.min(MAX_CANVAS_ZOOM, Math.max(MIN_CANVAS_ZOOM, zoom));
}

export function normalizeViewport(viewport: CanvasViewport): CanvasViewport {
  return {
    panX: finiteOr(viewport.panX, DEFAULT_CANVAS_VIEWPORT.panX),
    panY: finiteOr(viewport.panY, DEFAULT_CANVAS_VIEWPORT.panY),
    zoom: clampZoom(viewport.zoom),
  };
}

/** Converts a world-space point into a browser client-space point. */
export function worldToClient(
  worldPoint: Point,
  viewport: CanvasViewport,
  canvasClientOrigin: Point = ZERO_POINT,
): Point {
  const normalized = normalizeViewport(viewport);
  return {
    x: canvasClientOrigin.x + normalized.panX + worldPoint.x * normalized.zoom,
    y: canvasClientOrigin.y + normalized.panY + worldPoint.y * normalized.zoom,
  };
}

/** Converts a browser client-space point into stable world coordinates. */
export function clientToWorld(
  clientPoint: Point,
  viewport: CanvasViewport,
  canvasClientOrigin: Point = ZERO_POINT,
): Point {
  const normalized = normalizeViewport(viewport);
  return {
    x:
      (clientPoint.x - canvasClientOrigin.x - normalized.panX) /
      normalized.zoom,
    y:
      (clientPoint.y - canvasClientOrigin.y - normalized.panY) /
      normalized.zoom,
  };
}

/**
 * Converts a pointer movement measured in client pixels to world movement.
 * Card dragging must use this conversion; canvas panning must not.
 */
export function clientDeltaToWorld(delta: Point, zoom: number): Point {
  const safeZoom = clampZoom(zoom);
  return { x: delta.x / safeZoom, y: delta.y / safeZoom };
}

/** Places a card near the visible canvas centre while keeping it inside narrow viewports. */
export function centeredCardWorldPosition(
  viewport: CanvasViewport,
  canvasClientSize: Size,
  cardClientSize: Size,
  inset = 16,
): Point {
  const safeInset = Math.max(0, finiteOr(inset, 0));
  const availableX = Math.max(0, canvasClientSize.width - cardClientSize.width);
  const availableY = Math.max(0, canvasClientSize.height - cardClientSize.height);
  return clientToWorld({
    x: Math.max(safeInset, availableX / 2),
    y: Math.max(safeInset, availableY / 2),
  }, viewport);
}

/** Pans the viewport by a client-space pointer delta. */
export function panViewport(
  viewport: CanvasViewport,
  clientDelta: Point,
): CanvasViewport {
  const normalized = normalizeViewport(viewport);
  return {
    ...normalized,
    panX: normalized.panX + finiteOr(clientDelta.x, 0),
    panY: normalized.panY + finiteOr(clientDelta.y, 0),
  };
}

/**
 * Changes zoom while keeping the world point under the pointer stationary.
 */
export function zoomViewportAtClientPoint(
  viewport: CanvasViewport,
  requestedZoom: number,
  clientAnchor: Point,
  canvasClientOrigin: Point = ZERO_POINT,
): CanvasViewport {
  const normalized = normalizeViewport(viewport);
  const nextZoom = clampZoom(requestedZoom);
  const anchorWorld = clientToWorld(
    clientAnchor,
    normalized,
    canvasClientOrigin,
  );

  return {
    panX:
      clientAnchor.x -
      canvasClientOrigin.x -
      anchorWorld.x * nextZoom,
    panY:
      clientAnchor.y -
      canvasClientOrigin.y -
      anchorWorld.y * nextZoom,
    zoom: nextZoom,
  };
}

/** Returns the world-space bounds currently visible inside the canvas. */
export function visibleWorldBounds(
  viewport: CanvasViewport,
  canvasClientOrigin: Point,
  canvasClientSize: Size,
  overscanWorldUnits = 0,
): WorldBounds {
  const topLeft = clientToWorld(canvasClientOrigin, viewport, canvasClientOrigin);
  const bottomRight = clientToWorld(
    {
      x: canvasClientOrigin.x + Math.max(0, canvasClientSize.width),
      y: canvasClientOrigin.y + Math.max(0, canvasClientSize.height),
    },
    viewport,
    canvasClientOrigin,
  );
  const overscan = Math.max(0, finiteOr(overscanWorldUnits, 0));

  return {
    minX: topLeft.x - overscan,
    minY: topLeft.y - overscan,
    maxX: bottomRight.x + overscan,
    maxY: bottomRight.y + overscan,
  };
}

export function isFinitePoint(point: Point): boolean {
  return Number.isFinite(point.x) && Number.isFinite(point.y);
}

export function isViewportWithinLimits(viewport: CanvasViewport): boolean {
  return (
    Number.isFinite(viewport.panX) &&
    Number.isFinite(viewport.panY) &&
    Number.isFinite(viewport.zoom) &&
    viewport.zoom >= MIN_CANVAS_ZOOM &&
    viewport.zoom <= MAX_CANVAS_ZOOM
  );
}

function finiteOr(value: number, fallback: number): number {
  return Number.isFinite(value) ? value : fallback;
}
