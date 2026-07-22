"use client";

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type WheelEvent as ReactWheelEvent,
} from "react";
import type { ResourceResponse } from "@/lib/manju-types";

export interface CanvasViewport {
  panX: number;
  panY: number;
  zoom: number;
}

export interface HomeCanvasItem {
  resource: ResourceResponse;
  x: number;
  y: number;
  visibleOnHome: boolean;
  positionLocked: boolean;
}

interface Gesture {
  kind: "pan" | "card";
  pointerId: number;
  startClientX: number;
  startClientY: number;
  startPanX: number;
  startPanY: number;
  resourceId?: string;
  startWorldX?: number;
  startWorldY?: number;
  moved: boolean;
}

const MIN_ZOOM = 0.35;
const MAX_ZOOM = 1.8;
const CARD_WIDTH = 236;
const CARD_HEIGHT = 132;
const OVERSCAN = 420;
const SPATIAL_BUCKET_SIZE = 512;
const INITIAL_RENDER_LIMIT = 80;

export function HomeCanvas({
  items,
  viewport,
  loading,
  onViewportChange,
  onMoveItem,
  onOpen,
  onToggleLock,
  onHide,
  onCreateProject,
}: {
  items: HomeCanvasItem[];
  viewport: CanvasViewport;
  loading: boolean;
  onViewportChange: (viewport: CanvasViewport) => void;
  onMoveItem: (resourceId: string, x: number, y: number) => void;
  onOpen: (resource: ResourceResponse) => void;
  onToggleLock: (resourceId: string) => void;
  onHide: (resourceId: string) => void;
  onCreateProject: () => void;
}) {
  const surfaceRef = useRef<HTMLDivElement>(null);
  const gestureRef = useRef<Gesture | null>(null);
  const suppressOpenRef = useRef(false);
  const [draftViewport, setDraftViewport] = useState<CanvasViewport | null>(null);
  const [draftPositions, setDraftPositions] = useState<Record<string, { x: number; y: number }>>({});
  const [surfaceSize, setSurfaceSize] = useState({ width: 0, height: 0 });

  const activeViewport = draftViewport ?? viewport;
  const itemById = useMemo(
    () => new Map(items.map((item) => [item.resource.resource_id, item])),
    [items],
  );
  const spatialBuckets = useMemo(() => {
    const buckets = new Map<string, string[]>();
    for (const item of items) {
      const minColumn = Math.floor(item.x / SPATIAL_BUCKET_SIZE);
      const maxColumn = Math.floor((item.x + CARD_WIDTH) / SPATIAL_BUCKET_SIZE);
      const minRow = Math.floor(item.y / SPATIAL_BUCKET_SIZE);
      const maxRow = Math.floor((item.y + CARD_HEIGHT) / SPATIAL_BUCKET_SIZE);
      for (let column = minColumn; column <= maxColumn; column += 1) {
        for (let row = minRow; row <= maxRow; row += 1) {
          const key = `${column}:${row}`;
          const bucket = buckets.get(key);
          if (bucket) bucket.push(item.resource.resource_id);
          else buckets.set(key, [item.resource.resource_id]);
        }
      }
    }
    return buckets;
  }, [items]);

  useEffect(() => {
    const surface = surfaceRef.current;
    if (!surface) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setSurfaceSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(surface);
    return () => observer.disconnect();
  }, []);

  const visibleItems = useMemo(() => {
    if (!surfaceSize.width || !surfaceSize.height) return items.slice(0, INITIAL_RENDER_LIMIT);
    const left = (-activeViewport.panX - OVERSCAN) / activeViewport.zoom;
    const top = (-activeViewport.panY - OVERSCAN) / activeViewport.zoom;
    const right = (surfaceSize.width - activeViewport.panX + OVERSCAN) / activeViewport.zoom;
    const bottom = (surfaceSize.height - activeViewport.panY + OVERSCAN) / activeViewport.zoom;
    const candidateIds = new Set<string>(Object.keys(draftPositions));
    const minColumn = Math.floor(left / SPATIAL_BUCKET_SIZE);
    const maxColumn = Math.floor(right / SPATIAL_BUCKET_SIZE);
    const minRow = Math.floor(top / SPATIAL_BUCKET_SIZE);
    const maxRow = Math.floor(bottom / SPATIAL_BUCKET_SIZE);
    for (let column = minColumn; column <= maxColumn; column += 1) {
      for (let row = minRow; row <= maxRow; row += 1) {
        for (const resourceId of spatialBuckets.get(`${column}:${row}`) ?? []) {
          candidateIds.add(resourceId);
        }
      }
    }
    return [...candidateIds].flatMap((resourceId) => {
      const item = itemById.get(resourceId);
      if (!item) return [];
      const draft = draftPositions[item.resource.resource_id];
      const x = draft?.x ?? item.x;
      const y = draft?.y ?? item.y;
      return x + CARD_WIDTH >= left && x <= right && y + CARD_HEIGHT >= top && y <= bottom
        ? [item]
        : [];
    });
  }, [activeViewport, draftPositions, itemById, items, spatialBuckets, surfaceSize]);

  function startPan(event: ReactPointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || event.target !== event.currentTarget) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    gestureRef.current = {
      kind: "pan",
      pointerId: event.pointerId,
      startClientX: event.clientX,
      startClientY: event.clientY,
      startPanX: activeViewport.panX,
      startPanY: activeViewport.panY,
      moved: false,
    };
  }

  function startCardDrag(
    event: ReactPointerEvent<HTMLButtonElement>,
    item: HomeCanvasItem,
  ) {
    if (event.button !== 0 || item.positionLocked) return;
    event.preventDefault();
    event.stopPropagation();
    event.currentTarget.setPointerCapture(event.pointerId);
    const position = draftPositions[item.resource.resource_id] ?? { x: item.x, y: item.y };
    gestureRef.current = {
      kind: "card",
      pointerId: event.pointerId,
      resourceId: item.resource.resource_id,
      startClientX: event.clientX,
      startClientY: event.clientY,
      startPanX: activeViewport.panX,
      startPanY: activeViewport.panY,
      startWorldX: position.x,
      startWorldY: position.y,
      moved: false,
    };
  }

  function moveGesture(event: ReactPointerEvent<HTMLElement>) {
    const gesture = gestureRef.current;
    if (!gesture || gesture.pointerId !== event.pointerId) return;
    if (gesture.kind === "card") event.stopPropagation();
    const deltaX = event.clientX - gesture.startClientX;
    const deltaY = event.clientY - gesture.startClientY;
    const moved = gesture.moved || Math.hypot(deltaX, deltaY) > 6;
    gestureRef.current = { ...gesture, moved };
    if (gesture.kind === "pan") {
      setDraftViewport({
        panX: gesture.startPanX + deltaX,
        panY: gesture.startPanY + deltaY,
        zoom: activeViewport.zoom,
      });
      return;
    }
    if (!gesture.resourceId || gesture.startWorldX === undefined || gesture.startWorldY === undefined) {
      return;
    }
    setDraftPositions((current) => ({
      ...current,
      [gesture.resourceId as string]: {
        x: gesture.startWorldX as number + deltaX / activeViewport.zoom,
        y: gesture.startWorldY as number + deltaY / activeViewport.zoom,
      },
    }));
  }

  function endGesture(event: ReactPointerEvent<HTMLElement>) {
    const gesture = gestureRef.current;
    if (!gesture || gesture.pointerId !== event.pointerId) return;
    gestureRef.current = null;
    suppressOpenRef.current = gesture.moved;
    globalThis.setTimeout(() => {
      suppressOpenRef.current = false;
    }, 0);
    if (gesture.kind === "pan") {
      onViewportChange({
        panX: gesture.startPanX + event.clientX - gesture.startClientX,
        panY: gesture.startPanY + event.clientY - gesture.startClientY,
        zoom: activeViewport.zoom,
      });
      setDraftViewport(null);
      return;
    }
    if (
      gesture.resourceId &&
      gesture.startWorldX !== undefined &&
      gesture.startWorldY !== undefined
    ) {
      const resourceId = gesture.resourceId;
      const position = {
        x: gesture.startWorldX + (event.clientX - gesture.startClientX) / activeViewport.zoom,
        y: gesture.startWorldY + (event.clientY - gesture.startClientY) / activeViewport.zoom,
      };
      onMoveItem(resourceId, position.x, position.y);
      setDraftPositions((current) => {
        const next = { ...current };
        delete next[resourceId];
        return next;
      });
    }
  }

  function cancelGesture(event: ReactPointerEvent<HTMLElement>) {
    const gesture = gestureRef.current;
    if (!gesture || gesture.pointerId !== event.pointerId) return;
    gestureRef.current = null;
    setDraftViewport(null);
    if (gesture.resourceId) {
      const resourceId = gesture.resourceId;
      setDraftPositions((current) => {
        const next = { ...current };
        delete next[resourceId];
        return next;
      });
    }
  }

  function zoomAt(event: ReactWheelEvent<HTMLDivElement>) {
    event.preventDefault();
    const rect = event.currentTarget.getBoundingClientRect();
    const localX = event.clientX - rect.left;
    const localY = event.clientY - rect.top;
    const nextZoom = clamp(activeViewport.zoom * Math.exp(-event.deltaY * 0.0014), MIN_ZOOM, MAX_ZOOM);
    const anchorWorldX = (localX - activeViewport.panX) / activeViewport.zoom;
    const anchorWorldY = (localY - activeViewport.panY) / activeViewport.zoom;
    const next = {
      zoom: nextZoom,
      panX: localX - anchorWorldX * nextZoom,
      panY: localY - anchorWorldY * nextZoom,
    };
    setDraftViewport(null);
    onViewportChange(next);
  }

  function setZoom(nextZoom: number) {
    const clamped = clamp(nextZoom, MIN_ZOOM, MAX_ZOOM);
    const centerX = surfaceSize.width / 2;
    const centerY = surfaceSize.height / 2;
    const anchorWorldX = (centerX - activeViewport.panX) / activeViewport.zoom;
    const anchorWorldY = (centerY - activeViewport.panY) / activeViewport.zoom;
    const next = {
      zoom: clamped,
      panX: centerX - anchorWorldX * clamped,
      panY: centerY - anchorWorldY * clamped,
    };
    setDraftViewport(null);
    onViewportChange(next);
  }

  function resetViewport() {
    const next = { panX: 72, panY: 72, zoom: 1 };
    setDraftViewport(null);
    onViewportChange(next);
  }

  const empty = !loading && items.length === 0;
  return (
    <section className="home-canvas" aria-label="Home domain canvas">
      <div className="canvas-heading">
        <div>
          <p className="workspace-eyebrow">Semantic workspace</p>
          <h1>Projects at a glance</h1>
          <p>Drag with the handle. Select a Resource name or Open to enter its context.</p>
        </div>
        <button className="primary-button" onClick={onCreateProject}>+ New project</button>
      </div>
      <div
        ref={surfaceRef}
        className="canvas-surface"
        role="region"
        aria-label="Draggable project canvas"
        onPointerDown={startPan}
        onPointerMove={moveGesture}
        onPointerUp={endGesture}
        onPointerCancel={cancelGesture}
        onLostPointerCapture={cancelGesture}
        onWheel={zoomAt}
        style={{
          backgroundPosition: `${activeViewport.panX}px ${activeViewport.panY}px`,
          backgroundSize: `${28 * activeViewport.zoom}px ${28 * activeViewport.zoom}px`,
        }}
      >
        <p className="sr-only">
          Use the card Open button for keyboard access. Drag an unlocked card handle to move it.
        </p>
        <div
          className="canvas-scene"
          style={{
            transform: `translate(${activeViewport.panX}px, ${activeViewport.panY}px) scale(${activeViewport.zoom})`,
          }}
        >
          {visibleItems.map((item) => {
            const position = draftPositions[item.resource.resource_id] ?? { x: item.x, y: item.y };
            return (
              <article
                className={`domain-canvas-card type-${item.resource.resource_type}`}
                key={item.resource.resource_id}
                style={{ transform: `translate(${position.x}px, ${position.y}px)` }}
                onDoubleClick={() => {
                  if (!suppressOpenRef.current) onOpen(item.resource);
                }}
              >
                <button
                  className="canvas-card-handle"
                  aria-label={item.positionLocked ? `${item.resource.name} is position locked` : `Move ${item.resource.name}`}
                  title={item.positionLocked ? "Position locked" : "Drag to move"}
                  onPointerDown={(event) => startCardDrag(event, item)}
                  onPointerMove={moveGesture}
                  onPointerUp={endGesture}
                  onPointerCancel={cancelGesture}
                  onLostPointerCapture={cancelGesture}
                >
                  {item.positionLocked ? "locked" : "drag"}
                </button>
                <div className="canvas-card-type">{item.resource.resource_type}</div>
                <h2>
                  <button className="canvas-card-name" onClick={() => onOpen(item.resource)}>
                    {item.resource.name}
                  </button>
                </h2>
                <p>{item.resource.description || "No description yet."}</p>
                <div className="canvas-card-footer" onDoubleClick={(event) => event.stopPropagation()}>
                  <button className="text-button" onClick={() => onOpen(item.resource)}>Open</button>
                  <button className="icon-text-button" onClick={() => onToggleLock(item.resource.resource_id)}>
                    {item.positionLocked ? "Unlock" : "Lock"}
                  </button>
                  <button className="icon-text-button" onClick={() => onHide(item.resource.resource_id)}>Unpin</button>
                </div>
              </article>
            );
          })}
        </div>
        {loading && <div className="canvas-state">Loading Projects…</div>}
        {empty && (
          <div className="canvas-empty">
            <span>01</span>
            <h2>Create the first Project</h2>
            <p>Projects are optional horizontal contexts that connect Domains across Topics.</p>
            <button className="primary-button" onClick={onCreateProject}>Create project</button>
          </div>
        )}
        <div className="canvas-toolbar" aria-label="Canvas controls">
          <button onClick={() => setZoom(activeViewport.zoom - 0.15)} aria-label="Zoom out">−</button>
          <span>{Math.round(activeViewport.zoom * 100)}%</span>
          <button onClick={() => setZoom(activeViewport.zoom + 0.15)} aria-label="Zoom in">+</button>
          <button onClick={resetViewport}>Reset</button>
        </div>
        <div className="canvas-count">{items.length} visible · {visibleItems.length} rendered</div>
      </div>
    </section>
  );
}

function clamp(value: number, minimum: number, maximum: number): number {
  return Math.min(maximum, Math.max(minimum, value));
}
