"use client";

import { useEffect, useRef, useState } from "react";
import type { ResourceResponse, ResourceType } from "@/lib/manju-types";
import { ResourcePicker } from "./ResourcePicker";

const DOMAIN_TYPES = new Set<ResourceType>(["project", "topic", "entity"]);
const USER_VISIBLE_TYPES: ResourceType[] = [
  "project",
  "topic",
  "entity",
  "connection_type",
  "action",
  "calculation",
];
const TYPE_OPTIONS: { value: "all" | ResourceType; label: string }[] = [
  { value: "all", label: "All visible resources" },
  { value: "project", label: "Projects" },
  { value: "topic", label: "Topics" },
  { value: "entity", label: "Entities" },
  { value: "connection_type", label: "Connection types" },
  { value: "action", label: "Actions" },
  { value: "calculation", label: "Calculations" },
];

export function ResourceFinder({
  open,
  resources,
  pinnedIds,
  onClose,
  onOpen,
  onPin,
  onUnpin,
}: {
  open: boolean;
  resources: ResourceResponse[];
  pinnedIds: Set<string>;
  onClose: () => void;
  onOpen: (resource: ResourceResponse) => void;
  onPin: (resource: ResourceResponse) => void;
  onUnpin: (resource: ResourceResponse) => void;
}) {
  const [query, setQuery] = useState("");
  const [resourceType, setResourceType] = useState<"all" | ResourceType>("all");
  const [scopeResource, setScopeResource] = useState<ResourceResponse | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const wasOpenRef = useRef(false);
  const selectedResourceTypes = resourceType === "all" ? USER_VISIBLE_TYPES : [resourceType];

  useEffect(() => {
    if (open && !wasOpenRef.current) {
      openerRef.current = document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
      searchInputRef.current?.focus();
    } else if (!open && wasOpenRef.current) {
      openerRef.current?.focus();
      openerRef.current = null;
    }
    wasOpenRef.current = open;
  }, [open]);

  return (
    <aside className={`resource-finder${open ? " open" : ""}`} aria-hidden={!open} inert={!open}>
      <header className="finder-header">
        <div>
          <span className="finder-kicker">Resource Finder</span>
          <h2>Address anything</h2>
        </div>
        <button className="finder-close" onClick={onClose} aria-label="Close Resource Finder">×</button>
      </header>
      <ResourcePicker
        query={query}
        onQueryChange={setQuery}
        suggestions={resources}
        resourceTypes={selectedResourceTypes}
        scopeResourceId={scopeResource?.resource_id}
        limit={40}
        enabled={open}
        inputRef={searchInputRef}
        onSelect={onOpen}
        onEscape={onClose}
        controlAfter={(
          <div className="finder-filter-stack">
            <select
              value={resourceType}
              onChange={(event) => setResourceType(event.target.value as "all" | ResourceType)}
              aria-label="Resource type"
            >
              {TYPE_OPTIONS.map((option) => (
                <option value={option.value} key={option.value}>{option.label}</option>
              ))}
            </select>
            <FinderScopePicker
              resources={resources}
              selected={scopeResource}
              onSelect={setScopeResource}
            />
          </div>
        )}
        renderActions={(resource) => {
          const canPin = DOMAIN_TYPES.has(resource.resource_type);
          const pinned = pinnedIds.has(resource.resource_id);
          return (
            <>
              <button type="button" onClick={() => onOpen(resource)}>Open</button>
              {canPin && (
                <button type="button" onClick={() => pinned ? onUnpin(resource) : onPin(resource)}>
                  {pinned ? "Unpin home" : "Pin home"}
                </button>
              )}
            </>
          );
        }}
      />
      <footer className="finder-footer">
        <span>↑↓ selects · enter opens</span>
        <span>esc closes</span>
      </footer>
    </aside>
  );
}

function FinderScopePicker({
  resources,
  selected,
  onSelect,
}: {
  resources: ResourceResponse[];
  selected: ResourceResponse | null;
  onSelect: (resource: ResourceResponse | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  return (
    <div className="finder-scope-control">
      <button
        type="button"
        className="finder-scope-button"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
      >
        <span>{selected ? "Scoped to" : "Search scope"}</span>
        <strong>{selected?.name ?? "Global"}</strong>
      </button>
      {open && (
        <div className="finder-scope-popover">
          <div className="finder-scope-heading">
            <strong>Choose a Domain scope</strong>
            <button type="button" className="text-button" onClick={() => {
              onSelect(null);
              setQuery("");
              setOpen(false);
            }}>Use global</button>
          </div>
          <ResourcePicker
            query={query}
            onQueryChange={setQuery}
            suggestions={resources}
            resourceTypes={["project", "topic", "entity"]}
            limit={30}
            inputLabel="Find search scope"
            inputRef={inputRef}
            placeholder="Find Project, Topic, or Entity…"
            onEscape={() => setOpen(false)}
            onSelect={(resource) => {
              onSelect(resource);
              setQuery("");
              setOpen(false);
            }}
          />
        </div>
      )}
    </div>
  );
}
