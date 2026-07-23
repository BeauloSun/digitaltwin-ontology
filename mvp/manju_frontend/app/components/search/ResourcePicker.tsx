"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  type ReactNode,
  type Ref,
} from "react";
import type { ResourceResponse, ResourceType } from "@/lib/manju-types";
import { useResourceSearch } from "./useResourceSearch";

export interface ResourcePickerProps {
  query: string;
  onQueryChange: (query: string) => void;
  suggestions?: readonly ResourceResponse[];
  resourceTypes?: readonly ResourceType[];
  scopeResourceId?: string;
  excludedIds?: Iterable<string>;
  limit?: number;
  enabled?: boolean;
  placeholder?: string;
  inputLabel?: string;
  inputRef?: Ref<HTMLInputElement>;
  controlAfter?: ReactNode;
  onSelect: (resource: ResourceResponse) => void;
  onEscape?: () => void;
  renderActions?: (resource: ResourceResponse) => ReactNode;
}

export function ResourcePicker({
  query,
  onQueryChange,
  suggestions = [],
  resourceTypes = [],
  scopeResourceId,
  excludedIds = [],
  limit = 40,
  enabled = true,
  placeholder = "Name, ID, or natural language…",
  inputLabel = "Search resources",
  inputRef,
  controlAfter,
  onSelect,
  onEscape,
  renderActions,
}: ResourcePickerProps) {
  const listboxId = useId();
  const optionRefs = useRef(new Map<number, HTMLElement>());
  const search = useResourceSearch({
    query,
    suggestions,
    resourceTypes,
    scopeResourceId,
    excludedIds,
    limit,
    enabled,
  });
  const setInputRef = useCallback((node: HTMLInputElement | null) => {
    assignRef(inputRef, node);
  }, [inputRef]);

  useEffect(() => {
    if (search.activeIndex < 0) return;
    optionRefs.current.get(search.activeIndex)?.scrollIntoView({ block: "nearest" });
  }, [search.activeIndex]);

  const resultModeLabel = search.normalizedQuery && search.mode
    ? search.mode === "exact" ? "Exact" : "Related"
    : null;
  const resultsRole = renderActions ? "grid" : "listbox";

  return (
    <div className="resource-picker">
      <div className="finder-controls">
        <label className="finder-search-label">
          <span className="sr-only">{inputLabel}</span>
          <input
            ref={setInputRef}
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault();
                search.moveActive(event.key === "ArrowDown" ? 1 : -1);
              } else if (event.key === "Enter" && search.activeItem) {
                event.preventDefault();
                onSelect(search.activeItem.resource);
              } else if (event.key === "Escape" && onEscape) {
                event.preventDefault();
                onEscape();
              }
            }}
            placeholder={placeholder}
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={enabled}
            aria-controls={listboxId}
            aria-activedescendant={search.activeIndex < 0
              ? undefined
              : `${listboxId}-option-${search.activeIndex}`}
            aria-busy={search.loading}
          />
          {search.loading && <span className="finder-spinner" aria-hidden="true" />}
          <span className="sr-only" role="status" aria-live="polite">
            {search.loading ? "Searching resources" : ""}
          </span>
        </label>
        {controlAfter}
      </div>
      <div className="finder-result-meta" role="status" aria-live="polite">
        <span>{search.items.length} result{search.items.length === 1 ? "" : "s"}</span>
        {resultModeLabel && <span className={`finder-mode mode-${search.mode}`}>{resultModeLabel}</span>}
      </div>
      <div className="finder-status">
        {search.phase === "degraded" && (
          <p className="finder-note" role="status">
            <span className="capability-pending" />
            Text search found no current match, and semantic fallback is temporarily unavailable.
          </p>
        )}
        {search.phase === "error" && (
          <p className="finder-note" role="alert">
            <span className="capability-pending" />
            Search is unavailable. <button type="button" className="text-button" onClick={search.retry}>Retry</button>
          </p>
        )}
      </div>
      <div
        className="finder-results"
        id={listboxId}
        role={resultsRole}
        aria-label="Resource search results"
      >
        {search.items.map((item, index) => (
          <article
            className="finder-result"
            id={`${listboxId}-option-${index}`}
            key={item.resource.resource_id}
            role={renderActions ? "row" : "option"}
            aria-selected={index === search.activeIndex}
            ref={(node) => {
              if (node) optionRefs.current.set(index, node);
              else optionRefs.current.delete(index);
            }}
            style={index === search.activeIndex ? { background: "#f4f7f2" } : undefined}
            onMouseEnter={() => search.setActiveIndex(index)}
            onClick={() => onSelect(item.resource)}
          >
            <div role={renderActions ? "gridcell" : undefined} className={`finder-type type-${item.resource.resource_type}`}>
              {item.resource.resource_type.slice(0, 2)}
            </div>
            <div role={renderActions ? "gridcell" : undefined} className="finder-result-copy">
              <div className="finder-result-title">
                <strong>{item.resource.name}</strong>
                {item.matchLabel && <span>{item.matchLabel}</span>}
              </div>
              <p>{item.resource.resource_id}</p>
              <small>{item.resource.description || `${item.resource.resource_type} resource`}</small>
            </div>
            {renderActions && (
              <div role="gridcell" className="finder-result-actions" onClick={(event) => event.stopPropagation()}>
                {renderActions(item.resource)}
              </div>
            )}
          </article>
        ))}
        {!search.loading && search.items.length === 0 && search.phase !== "error" && (
          <div className="finder-empty">
            <strong>{search.normalizedQuery ? "No Resource found" : "No suggestions yet"}</strong>
            <p>{search.normalizedQuery
              ? "Try a broader phrase or remove a filter."
              : "Start typing to search all Resources."}</p>
          </div>
        )}
        {search.phase === "error" && (
          <div className="finder-empty">
            <strong>Resource Search unavailable</strong>
            <p>{search.error || "Try again in a moment."}</p>
          </div>
        )}
      </div>
    </div>
  );
}

function assignRef<T>(ref: Ref<T> | undefined, value: T | null): void {
  if (typeof ref === "function") ref(value);
  else if (ref) ref.current = value;
}
