"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { ManjuApiError, manjuApi } from "@/lib/manju-api";
import type {
  CreateConnectionInput,
  DefinitionDetailResponse,
  DomainResourceType,
  JsonPropertyScalar,
  PropertyDefinition,
  PropertyDefinitionInput,
  PropertyKind,
  ResourceResponse,
  TopicDetailResponse,
} from "@/lib/manju-types";
import {
  useConnectionTypeCatalog,
} from "./connections/ConnectionTypeCatalog";
import {
  connectionTypeSupportsRoot,
  type ConnectionTypeOption,
} from "./connections/ConnectionEditor";
import { ConnectionTypeCreator } from "./connections/ConnectionTypeCreator";
import { ResourcePicker } from "./search/ResourcePicker";

export type CreateKind = "project" | "topic" | "entity";

interface CreateResourceDrawerProps {
  kind: CreateKind;
  resources: ResourceResponse[];
  initialTopicResourceId?: string;
  onClose: () => void;
  onCreated: (resource: ResourceResponse, message: string) => void | Promise<void>;
}

type DraftProperty = PropertyDefinitionInput & { draftId: string };
type ConnectionDirection = "outgoing" | "incoming";
type TemplateMode = "existing" | "new";

export interface ConnectionDraft {
  draftId: string;
  targetResourceId: string;
  connectionTypeResourceId: string;
  direction: ConnectionDirection;
}

const PROPERTY_KINDS: { value: PropertyKind; label: string }[] = [
  { value: "text", label: "Text" },
  { value: "integer", label: "Integer" },
  { value: "decimal", label: "Decimal" },
  { value: "boolean", label: "Boolean" },
  { value: "date", label: "Date" },
  { value: "datetime", label: "Date & time" },
];

const TITLES: Record<CreateKind, { title: string; copy: string }> = {
  project: {
    title: "New project",
    copy: "Create an optional horizontal context for connected Domains.",
  },
  topic: {
    title: "New topic",
    copy: "Choose one template to establish a logical storage boundary.",
  },
  entity: {
    title: "New entity",
    copy: "Create one business identity inside its owning Topic.",
  },
};

export function CreateResourceDrawer({
  kind,
  resources,
  initialTopicResourceId,
  onClose,
  onCreated,
}: CreateResourceDrawerProps) {
  const [resourceId, setResourceId] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [properties, setProperties] = useState<DraftProperty[]>([
    createDraftProperty("name", "Name"),
  ]);
  const [templateId, setTemplateId] = useState("");
  const [templateDetail, setTemplateDetail] = useState<DefinitionDetailResponse | null>(null);
  const [templateLoading, setTemplateLoading] = useState(false);
  const [templateMode, setTemplateMode] = useState<TemplateMode>(
    resources.some((item) => item.resource_type === "topic_template") ? "existing" : "new",
  );
  const [newTemplateName, setNewTemplateName] = useState("");
  const [newTemplateDescription, setNewTemplateDescription] = useState("");
  const [newTemplateResourceId, setNewTemplateResourceId] = useState("");
  const [createdInlineTemplate, setCreatedInlineTemplate] = useState<DefinitionDetailResponse | null>(null);
  const [parentId, setParentId] = useState("");
  const [topicId, setTopicId] = useState(initialTopicResourceId ?? "");
  const [topicDetail, setTopicDetail] = useState<TopicDetailResponse | null>(null);
  const [propertyInputs, setPropertyInputs] = useState<Record<string, string>>({});
  const [connectionDrafts, setConnectionDrafts] = useState<ConnectionDraft[]>([]);
  const [completedConnectionDraftIds, setCompletedConnectionDraftIds] = useState<string[]>([]);
  const [createdResource, setCreatedResource] = useState<ResourceResponse | null>(null);
  const generatedResourceId = useRef("");
  const generatedTemplateResourceId = useRef("");
  const dialogRef = useRef<HTMLDivElement>(null);
  const initialFocusRef = useRef<HTMLInputElement>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);

  const templates = useMemo(
    () => resources.filter((item) => item.resource_type === "topic_template"),
    [resources],
  );
  const topics = useMemo(
    () => resources.filter((item) => item.resource_type === "topic"),
    [resources],
  );
  const projects = useMemo(
    () => resources.filter((item) => item.resource_type === "project"),
    [resources],
  );
  const domains = useMemo(
    () => resources.filter((item) => isDomainResourceType(item.resource_type)),
    [resources],
  );
  const connectionTypeCatalog = useConnectionTypeCatalog({ enabled: kind !== "project" });
  const connectionTypes = connectionTypeCatalog.resources;
  const effectiveTemplateId = templateId || templates[0]?.resource_id || "";
  const effectiveTopicId = topicId || topics[0]?.resource_id || "";
  const templateSelectionReady =
    !templateLoading &&
    templateDetail?.definition.resource.resource_id === effectiveTemplateId;
  const entitySelectionReady =
    !templateLoading &&
    topicDetail?.resource.resource_id === effectiveTopicId &&
    templateDetail?.version.resource_id === topicDetail?.template_ref.resource_id &&
    templateDetail?.version.version === topicDetail?.template_ref.version;

  const templatePropertiesDirty =
    properties.length !== 1 ||
    properties[0]?.key !== "name" ||
    properties[0]?.label !== "Name" ||
    properties[0]?.kind !== "text" ||
    properties[0]?.required !== false;
  const hasUnsavedChanges = createdResource
    ? completedConnectionDraftIds.length < connectionDrafts.length
    : Boolean(
        resourceId.trim() ||
        name.trim() ||
        description.trim() ||
        parentId ||
        topicId !== (initialTopicResourceId ?? "") ||
        Object.values(propertyInputs).some((value) => value.trim()) ||
        connectionDrafts.length ||
        newTemplateName.trim() ||
        newTemplateDescription.trim() ||
        newTemplateResourceId.trim() ||
        (kind === "topic" && templateMode === "new" && templatePropertiesDirty),
      );

  const requestClose = useCallback(() => {
    if (submitting) return;
    if (
      hasUnsavedChanges &&
      !globalThis.confirm("Discard the unsaved changes in this creation panel?")
    ) {
      return;
    }
    onClose();
  }, [hasUnsavedChanges, onClose, submitting]);

  useEffect(() => {
    returnFocusRef.current = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    const focusTimer = globalThis.setTimeout(() => initialFocusRef.current?.focus(), 0);
    return () => {
      globalThis.clearTimeout(focusTimer);
      returnFocusRef.current?.focus();
    };
  }, []);

  useEffect(() => {
    function handleDialogKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        requestClose();
        return;
      }
      if (event.key !== "Tab" || !dialogRef.current) return;
      const focusable = Array.from(
        dialogRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [href], [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => !element.hasAttribute("hidden"));
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", handleDialogKeyDown);
    return () => document.removeEventListener("keydown", handleDialogKeyDown);
  }, [requestClose]);

  useEffect(() => {
    if (kind !== "topic" || templateMode !== "existing" || !effectiveTemplateId) return;
    const controller = new AbortController();
    Promise.resolve()
      .then(() => {
        if (!controller.signal.aborted) {
          setTemplateLoading(true);
          setError(null);
        }
        return manjuApi.getDefinition(effectiveTemplateId, undefined, {
          signal: controller.signal,
        });
      })
      .then((detail) => {
        if (controller.signal.aborted) return;
        setTemplateDetail(detail);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setTemplateLoading(false);
      });
    return () => controller.abort();
  }, [effectiveTemplateId, kind, templateMode]);

  useEffect(() => {
    if (kind !== "entity" || !effectiveTopicId) return;
    const controller = new AbortController();
    void (async () => {
      try {
        await Promise.resolve();
        if (!controller.signal.aborted) {
          setTemplateLoading(true);
          setError(null);
        }
        const topic = await manjuApi.getTopicDetail(effectiveTopicId, {
          signal: controller.signal,
        });
        const template = await manjuApi.getDefinition(
          topic.template_ref.resource_id,
          topic.template_ref.version,
          { signal: controller.signal },
        );
        if (!controller.signal.aborted) {
          setTopicDetail(topic);
          setTemplateDetail(template);
          setPropertyInputs({});
        }
      } catch (reason: unknown) {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      } finally {
        if (!controller.signal.aborted) setTemplateLoading(false);
      }
    })();
    return () => controller.abort();
  }, [effectiveTopicId, kind]);

  function updateDraftProperty(draftId: string, patch: Partial<DraftProperty>) {
    setProperties((current) =>
      current.map((item) => (item.draftId === draftId ? { ...item, ...patch } : item)),
    );
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    let authoritativeResource = createdResource;
    let completedCount = completedConnectionDraftIds.length;
    try {
      if (connectionDrafts.some((draft) => !draft.targetResourceId || !draft.connectionTypeResourceId)) {
        throw new Error("Complete or remove every planned Connection before creating the Resource.");
      }
      if (!authoritativeResource) {
        if (!resourceId && !generatedResourceId.current) {
          generatedResourceId.current = newResourceId();
        }
        const common = {
          resource_id: resourceId || generatedResourceId.current,
          name,
          description,
        };
        if (kind === "project") {
          const created = await manjuApi.createProject({
            ...common,
            parent_project_resource_id: parentId || null,
          });
          authoritativeResource = created.resource;
        } else if (kind === "topic") {
          let selectedTemplate = templateDetail;
          if (templateMode === "new") {
            selectedTemplate = createdInlineTemplate;
            if (!selectedTemplate) {
              if (!newTemplateName.trim()) {
                throw new Error("Name the Topic template before creating the Topic.");
              }
              if (!newTemplateResourceId && !generatedTemplateResourceId.current) {
                generatedTemplateResourceId.current = newResourceId();
              }
              selectedTemplate = await manjuApi.createTopicTemplate({
                resource_id: newTemplateResourceId || generatedTemplateResourceId.current,
                name: newTemplateName.trim(),
                description: newTemplateDescription.trim(),
                properties: properties.map(({ key, label, kind: propertyKind, required }) => ({
                  key,
                  label,
                  kind: propertyKind,
                  required,
                })),
              });
              setCreatedInlineTemplate(selectedTemplate);
            }
          } else if (!selectedTemplate || !templateSelectionReady) {
            throw new Error("Wait for the selected Topic template to finish loading.");
          }
          const created = await manjuApi.createTopic({
            ...common,
            template_ref: selectedTemplate.definition.current_ref,
            parent_topic_resource_id: parentId || null,
          });
          authoritativeResource = created.resource;
        } else {
          if (!topicDetail || !templateDetail || !entitySelectionReady) {
            throw new Error("Wait for the selected Topic and template to finish loading.");
          }
          const enrichedInputs = { ...propertyInputs };
          if (
            templateDetail.spec.properties.some((property) => property.key === "name") &&
            !enrichedInputs.name
          ) {
            enrichedInputs.name = name;
          }
          const values = serializeProperties(templateDetail.spec.properties, enrichedInputs);
          const created = await manjuApi.createEntity({
            ...common,
            topic_resource_id: topicDetail.resource.resource_id,
            property_values: values,
          });
          authoritativeResource = created.resource;
        }
        setCreatedResource(authoritativeResource);
      }

      const completed = new Set(completedConnectionDraftIds);
      for (const draft of connectionDrafts) {
        if (completed.has(draft.draftId)) continue;
        if (!draft.targetResourceId || !draft.connectionTypeResourceId) {
          throw new Error("Complete or remove every planned Connection before continuing.");
        }
        const connection = draft.direction === "outgoing"
          ? {
              source_resource_id: authoritativeResource.resource_id,
              connection_type_resource_id: draft.connectionTypeResourceId,
              target_resource_id: draft.targetResourceId,
            }
          : {
              source_resource_id: draft.targetResourceId,
              connection_type_resource_id: draft.connectionTypeResourceId,
              target_resource_id: authoritativeResource.resource_id,
            };
        await createConnectionWithProjectionRetry(connection);
        completed.add(draft.draftId);
        completedCount = completed.size;
        setCompletedConnectionDraftIds([...completed]);
      }

      const suffix = connectionDrafts.length
        ? ` with ${connectionDrafts.length} Connection${connectionDrafts.length === 1 ? "" : "s"}`
        : "";
      await onCreated(authoritativeResource, `${humanType(kind)} created${suffix}`);
    } catch (reason: unknown) {
      const detail = errorMessage(reason);
      setError(
        authoritativeResource
          ? `${authoritativeResource.name} was created. ${completedCount} of ${connectionDrafts.length} planned Connections are saved; the remaining write failed: ${detail} Retry to continue without creating the Resource again.`
          : createdInlineTemplate
            ? `The Topic template was created, but the Topic was not: ${detail}`
            : detail,
      );
    } finally {
      setSubmitting(false);
    }
  }

  const title = TITLES[kind];
  const needsTopics = kind === "entity" && topics.length === 0;
  const selectionUnready =
    !createdResource && (
      (kind === "topic" && templateMode === "existing" && !templateSelectionReady) ||
      (kind === "entity" && !entitySelectionReady)
    );

  return (
    <>
      <button className="drawer-backdrop" aria-label="Close creation panel" onClick={requestClose} disabled={submitting} tabIndex={-1} />
      <div
        ref={dialogRef}
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-resource-title"
        aria-describedby="create-resource-description"
        aria-busy={submitting}
      >
        <header className="drawer-header">
          <div>
            <p className="eyebrow">Create resource</p>
            <h2 id="create-resource-title">{title.title}</h2>
            <p id="create-resource-description">{title.copy}</p>
          </div>
          <button className="icon-button" aria-label="Close" onClick={requestClose} disabled={submitting}>
            ×
          </button>
        </header>
        <form className="drawer-content" onSubmit={submit}>
          {needsTopics && (
            <div className="flow-note">
              <strong>Prerequisite</strong>
              <div>
                <strong>Create a Topic first</strong>
                <p>Every Entity has exactly one owning Topic. Project Connections remain optional.</p>
              </div>
            </div>
          )}

          {createdResource && (
            <div className="flow-note creation-resume-note" role="status">
              <strong>Saved</strong>
              <div>
                <strong>{createdResource.name}</strong>
                <p>The Resource already exists. Retry only continues unfinished Connections.</p>
              </div>
            </div>
          )}

          <section className="form-section">
            <div className="form-grid">
              <div className="field full">
                <label htmlFor="resource-name">Name</label>
                <input
                  ref={initialFocusRef}
                  id="resource-name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder={placeholderFor(kind)}
                  required
                  disabled={Boolean(createdResource)}
                />
              </div>
              <div className="field full">
                <label htmlFor="resource-description">Description</label>
                <textarea
                  id="resource-description"
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  placeholder="Add enough context for people and retrieval to understand this Resource."
                  disabled={Boolean(createdResource)}
                />
              </div>
            </div>
          </section>

          {kind === "project" && (
            <ParentSelector
              label="Parent project"
              value={parentId}
              resources={projects}
              onChange={setParentId}
            />
          )}

          {kind === "topic" && (
            <>
              <TopicTemplateSelector
                mode={templateMode}
                onModeChange={(mode) => {
                  setTemplateMode(mode);
                  setError(null);
                }}
                templates={templates}
                selectedTemplateId={effectiveTemplateId}
                onTemplateChange={setTemplateId}
                templateLoading={templateLoading}
                properties={properties}
                onAddProperty={() => setProperties((current) => [...current, createDraftProperty()])}
                onChangeProperty={updateDraftProperty}
                onRemoveProperty={(draftId) =>
                  setProperties((current) => current.filter((item) => item.draftId !== draftId))
                }
                newTemplateName={newTemplateName}
                onNewTemplateNameChange={setNewTemplateName}
                newTemplateDescription={newTemplateDescription}
                onNewTemplateDescriptionChange={setNewTemplateDescription}
                newTemplateResourceId={newTemplateResourceId}
                onNewTemplateResourceIdChange={setNewTemplateResourceId}
                disabled={Boolean(createdResource || createdInlineTemplate)}
              />
              <ParentSelector
                label="Parent topic"
                value={parentId}
                resources={topics}
                onChange={setParentId}
              />
            </>
          )}

          {kind === "entity" && (
            <EntityFields
              topics={topics}
              selectedTopicId={effectiveTopicId}
              onTopicChange={setTopicId}
              template={templateDetail}
              loading={templateLoading}
              values={propertyInputs}
              resourceName={name}
              onValueChange={(key, value) =>
                setPropertyInputs((current) => ({ ...current, [key]: value }))
              }
            />
          )}

          {(kind === "topic" || kind === "entity") && (
            <ConnectionPlanner
              drafts={connectionDrafts}
              domains={domains}
              connectionTypes={connectionTypes}
              connectionTypeRules={connectionTypeCatalog.options}
              connectionTypesLoading={connectionTypeCatalog.status === "idle" || connectionTypeCatalog.status === "loading"}
              connectionTypesError={connectionTypeCatalog.status === "error" ? connectionTypeCatalog.error : null}
              onRetryConnectionTypes={() => void connectionTypeCatalog.retry()}
              newResourceType={kind}
              completedDraftIds={new Set(completedConnectionDraftIds)}
              onAdd={(initial) => setConnectionDrafts((current) => [
                ...current,
                createConnectionDraft(initial),
              ])}
              onChange={(draftId, patch) => setConnectionDrafts((current) =>
                current.map((draft) => draft.draftId === draftId ? { ...draft, ...patch } : draft),
              )}
              onRemove={(draftId) => setConnectionDrafts((current) =>
                current.filter((draft) => draft.draftId !== draftId),
              )}
            />
          )}

          <section className="form-section">
            <details>
              <summary className="field-label">Advanced identity</summary>
              <div className="field" style={{ marginTop: 10 }}>
                <label htmlFor="resource-id">Resource ID</label>
                <input
                  id="resource-id"
                  value={resourceId}
                  onChange={(event) => setResourceId(event.target.value)}
                  pattern="[A-Za-z0-9][A-Za-z0-9._~-]{0,127}"
                  placeholder="Generated automatically when left blank"
                  disabled={Boolean(createdResource)}
                />
                <span className="field-hint">Opaque and immutable. It contains no type or storage routing.</span>
              </div>
            </details>
          </section>

          {error && <p className="form-error" role="alert">{error}</p>}

          <footer className="form-actions">
            <button className="secondary-button" type="button" onClick={requestClose} disabled={submitting}>
              Cancel
            </button>
            <button
              className="primary-button"
              type="submit"
              disabled={submitting || needsTopics || selectionUnready}
            >
              {submitting
                ? createdResource ? "Retrying Connections…" : "Creating…"
                : createdResource ? "Retry unfinished Connections" : `Create ${humanType(kind)}`}
            </button>
          </footer>
        </form>
      </div>
    </>
  );
}

function TopicTemplateSelector({
  mode,
  onModeChange,
  templates,
  selectedTemplateId,
  onTemplateChange,
  templateLoading,
  properties,
  onAddProperty,
  onChangeProperty,
  onRemoveProperty,
  newTemplateName,
  onNewTemplateNameChange,
  newTemplateDescription,
  onNewTemplateDescriptionChange,
  newTemplateResourceId,
  onNewTemplateResourceIdChange,
  disabled,
}: {
  mode: TemplateMode;
  onModeChange: (mode: TemplateMode) => void;
  templates: ResourceResponse[];
  selectedTemplateId: string;
  onTemplateChange: (resourceId: string) => void;
  templateLoading: boolean;
  properties: DraftProperty[];
  onAddProperty: () => void;
  onChangeProperty: (id: string, patch: Partial<DraftProperty>) => void;
  onRemoveProperty: (id: string) => void;
  newTemplateName: string;
  onNewTemplateNameChange: (value: string) => void;
  newTemplateDescription: string;
  onNewTemplateDescriptionChange: (value: string) => void;
  newTemplateResourceId: string;
  onNewTemplateResourceIdChange: (value: string) => void;
  disabled: boolean;
}) {
  return (
    <section className="form-section topic-template-choice">
      <div className="form-section-head">
        <div>
          <h3>Topic template</h3>
          <p>Select a reusable Property contract or define one without leaving Topic creation.</p>
        </div>
      </div>
      <div className="template-mode-toggle" role="group" aria-label="Topic template source">
        <button
          type="button"
          className={mode === "existing" ? "active" : ""}
          aria-pressed={mode === "existing"}
          disabled={disabled || templates.length === 0}
          onClick={() => onModeChange("existing")}
        >
          Use existing
        </button>
        <button
          type="button"
          className={mode === "new" ? "active" : ""}
          aria-pressed={mode === "new"}
          disabled={disabled}
          onClick={() => onModeChange("new")}
        >
          Create new
        </button>
      </div>
      {mode === "existing" ? (
        <div className="field full">
          <label htmlFor="template-select">Template</label>
          <select
            id="template-select"
            value={selectedTemplateId}
            onChange={(event) => onTemplateChange(event.target.value)}
            required
            disabled={disabled || templates.length === 0}
          >
            {templates.length === 0 && <option value="">No templates yet</option>}
            {templates.map((item) => (
              <option key={item.resource_id} value={item.resource_id}>{item.name}</option>
            ))}
          </select>
          <span className="field-hint">
            {templateLoading ? "Loading the selected template…" : "The precise template version is stored with this Topic."}
          </span>
        </div>
      ) : (
        <fieldset className="inline-template-fields" disabled={disabled}>
          <div className="form-grid">
            <div className="field full">
              <label htmlFor="new-template-name">Template name</label>
              <input
                id="new-template-name"
                value={newTemplateName}
                onChange={(event) => onNewTemplateNameChange(event.target.value)}
                placeholder="Equipment record"
                required
              />
            </div>
            <div className="field full">
              <label htmlFor="new-template-description">Template description</label>
              <textarea
                id="new-template-description"
                value={newTemplateDescription}
                onChange={(event) => onNewTemplateDescriptionChange(event.target.value)}
                placeholder="Describe the shared shape of Entities in this Topic."
              />
            </div>
          </div>
          <TemplateFields
            properties={properties}
            onAdd={onAddProperty}
            onChange={onChangeProperty}
            onRemove={onRemoveProperty}
          />
          <details>
            <summary className="field-label">Advanced template identity</summary>
            <div className="field" style={{ marginTop: 10 }}>
              <label htmlFor="new-template-id">Template Resource ID</label>
              <input
                id="new-template-id"
                value={newTemplateResourceId}
                onChange={(event) => onNewTemplateResourceIdChange(event.target.value)}
                pattern="[A-Za-z0-9][A-Za-z0-9._~-]{0,127}"
                placeholder="Generated automatically when left blank"
              />
            </div>
          </details>
        </fieldset>
      )}
    </section>
  );
}

export function ConnectionPlanner({
  drafts,
  domains,
  connectionTypes,
  connectionTypeRules,
  connectionTypesLoading,
  connectionTypesError,
  onRetryConnectionTypes,
  newResourceType,
  completedDraftIds,
  onAdd,
  onChange,
  onRemove,
}: {
  drafts: ConnectionDraft[];
  domains: ResourceResponse[];
  connectionTypes: ResourceResponse[];
  connectionTypeRules: Record<string, ConnectionTypeOption>;
  connectionTypesLoading: boolean;
  connectionTypesError: string | null;
  onRetryConnectionTypes: () => void;
  newResourceType: "topic" | "entity";
  completedDraftIds: Set<string>;
  onAdd: (initial?: Partial<Pick<ConnectionDraft, "connectionTypeResourceId" | "direction">>) => void;
  onChange: (draftId: string, patch: Partial<ConnectionDraft>) => void;
  onRemove: (draftId: string) => void;
}) {
  const [showTypeCreator, setShowTypeCreator] = useState(false);
  const sortedDomains = [...domains].sort((left, right) => {
    const typeRank = (value: ResourceResponse) => value.resource_type === "project" ? 0 : value.resource_type === "topic" ? 1 : 2;
    return typeRank(left) - typeRank(right) || left.name.localeCompare(right.name);
  });
  const canAdd = !connectionTypesLoading && connectionTypes.some((connectionType) => {
    const rule = connectionTypeRules[connectionType.resource_id];
    return connectionTypeSupportsRoot(rule, newResourceType, "outgoing")
      || connectionTypeSupportsRoot(rule, newResourceType, "incoming");
  });
  const preferredDraft = drafts.find((draft) =>
    !completedDraftIds.has(draft.draftId) && !draft.connectionTypeResourceId,
  );
  const creatorDirection = preferredDraft?.direction ?? "outgoing";

  function acceptCreatedType(resource: ResourceResponse) {
    if (preferredDraft) {
      onChange(preferredDraft.draftId, {
        connectionTypeResourceId: resource.resource_id,
        targetResourceId: "",
      });
    } else {
      onAdd({
        connectionTypeResourceId: resource.resource_id,
        direction: creatorDirection,
      });
    }
    setShowTypeCreator(false);
  }

  return (
    <section className="form-section connection-planner">
      <div className="form-section-head">
        <div>
          <h3>Connections <span>optional</span></h3>
          <p>Connect this Domain to a Project, Topic, or Entity as part of creation.</p>
        </div>
        <div className="connection-planner-actions">
          <button
            className="ghost-button"
            type="button"
            onClick={() => setShowTypeCreator((current) => !current)}
            aria-expanded={showTypeCreator}
          >
            {showTypeCreator ? "Cancel type" : "+ New type"}
          </button>
          <button className="ghost-button" type="button" onClick={() => onAdd()} disabled={!canAdd}>+ Add Connection</button>
        </div>
      </div>
      {showTypeCreator && (
        <ConnectionTypeCreator
          connectionTypes={connectionTypeRules}
          rootType={newResourceType}
          direction={creatorDirection}
          embedded
          onCreated={acceptCreatedType}
        />
      )}
      {connectionTypesLoading && (
        <p className="sparse-note" role="status">Loading Connection Types…</p>
      )}
      {connectionTypesError && (
        <p className="connection-action-message error" role="alert">
          {connectionTypesError}{" "}
          <button type="button" className="text-button" onClick={onRetryConnectionTypes}>
            Retry types
          </button>
        </p>
      )}
      {!connectionTypesLoading && !connectionTypesError && !canAdd && (
        <p className="sparse-note">
          No Connection Type is available yet. Create one from any Domain connection panel, then return here.
        </p>
      )}
      {drafts.map((draft) => {
        const completed = completedDraftIds.has(draft.draftId);
        const rule = connectionTypeRules[draft.connectionTypeResourceId];
        const directionality = rule?.directionality;
        const compatibleConnectionTypes = connectionTypes.filter((connectionType) =>
          connectionTypeSupportsRoot(
            connectionTypeRules[connectionType.resource_id],
            newResourceType,
            draft.direction,
          ),
        );
        const allowedResourceTypes = allowedConnectionTargetTypes(rule, newResourceType, draft.direction);
        return (
          <div className={`connection-plan-row${completed ? " completed" : ""}`} key={draft.draftId}>
            <label>
              <span>Direction</span>
              <select
                value={draft.direction}
                disabled={completed || directionality === "symmetric"}
                onChange={(event) => {
                  const nextDirection = event.target.value as ConnectionDirection;
                  const selectedStillCompatible = connectionTypeSupportsRoot(
                    rule,
                    newResourceType,
                    nextDirection,
                  );
                  onChange(draft.draftId, {
                    direction: nextDirection,
                    connectionTypeResourceId: selectedStillCompatible
                      ? draft.connectionTypeResourceId
                      : "",
                    targetResourceId: "",
                  });
                }}
              >
                {directionality === "symmetric" ? (
                  <option value={draft.direction}>New Domain ↔ target · symmetric</option>
                ) : (
                  <>
                    <option value="outgoing">New Domain → target</option>
                    <option value="incoming">Target → new Domain</option>
                  </>
                )}
              </select>
            </label>
            <ConnectionDomainPicker
              domains={sortedDomains}
              allowedResourceTypes={allowedResourceTypes}
              selectedResourceId={draft.targetResourceId}
              disabled={completed}
              onSelect={(resourceId) => onChange(draft.draftId, { targetResourceId: resourceId })}
            />
            <label>
              <span>Existing Connection Type</span>
              <select
                value={draft.connectionTypeResourceId}
                disabled={completed}
                required
                onChange={(event) => onChange(draft.draftId, {
                  connectionTypeResourceId: event.target.value,
                  targetResourceId: "",
                })}
              >
                <option value="">Select an existing type</option>
                {compatibleConnectionTypes.map((connectionType) => (
                  <option value={connectionType.resource_id} key={connectionType.resource_id}>
                    {connectionType.name} · {connectionTypeRules[connectionType.resource_id]?.directionality}
                  </option>
                ))}
              </select>
            </label>
            {completed ? (
              <span className="connection-plan-complete">Saved</span>
            ) : (
              <button type="button" className="remove-field" aria-label="Remove planned Connection" onClick={() => onRemove(draft.draftId)}>×</button>
            )}
          </div>
        );
      })}
      <p className="sparse-note">Joining a Project is a normal Connection; Project does not add private Properties to the Domain.</p>
    </section>
  );
}

function ConnectionDomainPicker({
  domains,
  allowedResourceTypes,
  selectedResourceId,
  disabled,
  onSelect,
}: {
  domains: ResourceResponse[];
  allowedResourceTypes: DomainResourceType[];
  selectedResourceId: string;
  disabled: boolean;
  onSelect: (resourceId: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [remoteSelected, setRemoteSelected] = useState<ResourceResponse | null>(null);
  const allowedKey = [...new Set(allowedResourceTypes)].sort().join(",");
  const stableAllowedResourceTypes = useMemo(
    () => allowedKey ? allowedKey.split(",") as DomainResourceType[] : [],
    [allowedKey],
  );
  const selected = domains.find((domain) => domain.resource_id === selectedResourceId)
    ?? (remoteSelected?.resource_id === selectedResourceId ? remoteSelected : null);

  if (selectedResourceId) {
    return (
      <div className="connection-domain-selected">
        <span>Connected Domain</span>
        <strong>{selected?.name ?? selectedResourceId}</strong>
        <small>{selected ? `${selected.resource_type} · ${selected.resource_id}` : selectedResourceId}</small>
        {!disabled && <button type="button" className="text-button" onClick={() => {
          setRemoteSelected(null);
          setQuery("");
          onSelect("");
        }}>Change</button>}
      </div>
    );
  }

  return (
    <div className="connection-domain-search">
      <ResourcePicker
        query={query}
        onQueryChange={setQuery}
        suggestions={domains}
        resourceTypes={stableAllowedResourceTypes}
        enabled={!disabled && stableAllowedResourceTypes.length > 0}
        placeholder="Search Project, Topic, or Entity"
        inputLabel="Connected Domain"
        limit={30}
        onSelect={(resource) => {
          setRemoteSelected(resource);
          setQuery("");
          onSelect(resource.resource_id);
        }}
      />
    </div>
  );
}

function TemplateFields({
  properties,
  onAdd,
  onChange,
  onRemove,
}: {
  properties: DraftProperty[];
  onAdd: () => void;
  onChange: (id: string, patch: Partial<DraftProperty>) => void;
  onRemove: (id: string) => void;
}) {
  return (
    <section className="form-section">
      <div className="form-section-head">
        <div>
          <h3>Allowed Properties</h3>
          <p>Entities may only use this set; optional values can be omitted.</p>
        </div>
        <button className="ghost-button" type="button" onClick={onAdd}>+ Add field</button>
      </div>
      {properties.map((property) => (
        <div className="field-row" key={property.draftId}>
          <div className="field">
            <label>Key</label>
            <input
              value={property.key}
              onChange={(event) => onChange(property.draftId, { key: event.target.value })}
              placeholder="employee_name"
              required
            />
          </div>
          <div className="field">
            <label>Label</label>
            <input
              value={property.label}
              onChange={(event) => onChange(property.draftId, { label: event.target.value })}
              placeholder="Employee name"
              required
            />
          </div>
          <div className="field">
            <label>Type</label>
            <select
              value={property.kind}
              onChange={(event) =>
                onChange(property.draftId, { kind: event.target.value as PropertyKind })
              }
            >
              {PROPERTY_KINDS.map((item) => (
                <option key={item.value} value={item.value}>{item.label}</option>
              ))}
            </select>
          </div>
          <label className="check-field">
            <input
              type="checkbox"
              checked={property.required ?? false}
              onChange={(event) => onChange(property.draftId, { required: event.target.checked })}
            />
            Required
          </label>
          <button
            className="remove-field"
            type="button"
            aria-label={`Remove ${property.label || property.key || "field"}`}
            onClick={() => onRemove(property.draftId)}
          >
            ×
          </button>
        </div>
      ))}
      <p className="sparse-note">
        Templates are closed schemas, not complete records: an Entity sends only populated optional
        Properties and can never add fields outside this list.
      </p>
    </section>
  );
}

function ParentSelector({
  label,
  value,
  resources,
  onChange,
}: {
  label: string;
  value: string;
  resources: ResourceResponse[];
  onChange: (value: string) => void;
}) {
  return (
    <section className="form-section">
      <div className="field">
        <label>{label}</label>
        <select value={value} onChange={(event) => onChange(event.target.value)}>
          <option value="">None — keep at root</option>
          {resources.map((item) => (
            <option key={item.resource_id} value={item.resource_id}>{item.name}</option>
          ))}
        </select>
      </div>
    </section>
  );
}

function EntityFields({
  topics,
  selectedTopicId,
  onTopicChange,
  template,
  loading,
  values,
  resourceName,
  onValueChange,
}: {
  topics: ResourceResponse[];
  selectedTopicId: string;
  onTopicChange: (value: string) => void;
  template: DefinitionDetailResponse | null;
  loading: boolean;
  values: Record<string, string>;
  resourceName: string;
  onValueChange: (key: string, value: string) => void;
}) {
  return (
    <>
      <section className="form-section">
        <div className="field">
          <label htmlFor="topic-select">Owning topic</label>
          <select
            id="topic-select"
            value={selectedTopicId}
            onChange={(event) => onTopicChange(event.target.value)}
            required
            disabled={topics.length === 0}
          >
            {topics.length === 0 && <option value="">No Topics yet</option>}
            {topics.map((item) => (
              <option key={item.resource_id} value={item.resource_id}>{item.name}</option>
            ))}
          </select>
          <span className="field-hint">The Entity belongs to this Topic; Project Connections are optional.</span>
        </div>
      </section>
      <section className="form-section">
        <div className="form-section-head">
          <div>
            <h3>Properties</h3>
            <p>Only required values must be supplied; blank optional fields are omitted.</p>
          </div>
        </div>
        {loading && <div className="loading-state"><div><div className="loading-bar" />Loading schema…</div></div>}
        {!loading && template?.spec.properties.length === 0 && (
          <div className="empty-state">This template has no structured Properties.</div>
        )}
        {!loading && template && (
          <div className="form-grid">
            {template.spec.properties.map((property) => (
              <PropertyInput
                key={property.key}
                definition={property}
                value={
                  values[property.key] ?? (property.key === "name" ? resourceName : "")
                }
                onChange={(value) => onValueChange(property.key, value)}
              />
            ))}
          </div>
        )}
      </section>
    </>
  );
}

function PropertyInput({
  definition,
  value,
  onChange,
}: {
  definition: PropertyDefinition;
  value: string;
  onChange: (value: string) => void;
}) {
  const label = `${definition.label}${definition.required ? " *" : ""}`;
  if (definition.kind === "boolean") {
    return (
      <div className="field">
        <label>{label}</label>
        <select value={value} onChange={(event) => onChange(event.target.value)} required={definition.required}>
          <option value="">Not set</option>
          <option value="true">True</option>
          <option value="false">False</option>
        </select>
      </div>
    );
  }
  const type =
    definition.kind === "date"
      ? "date"
      : definition.kind === "datetime"
        ? "datetime-local"
        : definition.kind === "integer" || definition.kind === "decimal"
          ? "number"
          : "text";
  return (
    <div className="field">
      <label>{label}</label>
      <input
        type={type}
        step={definition.kind === "decimal" ? "any" : undefined}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        required={definition.required}
        placeholder={definition.required ? "Required" : "Optional — leave blank to omit"}
      />
      <span className="field-hint">{definition.key} · {definition.kind}</span>
    </div>
  );
}

function serializeProperties(
  definitions: PropertyDefinition[],
  values: Record<string, string>,
): Record<string, JsonPropertyScalar> {
  const result: Record<string, JsonPropertyScalar> = {};
  for (const definition of definitions) {
    const raw = values[definition.key] ?? "";
    if (raw === "") {
      if (definition.required) throw new Error(`${definition.label} is required.`);
      continue;
    }
    if (definition.kind === "integer") {
      const value = Number(raw);
      if (!Number.isSafeInteger(value)) {
        throw new Error(`${definition.label} must be a safe integer.`);
      }
      result[definition.key] = value;
    } else if (definition.kind === "decimal") {
      result[definition.key] = raw;
    } else if (definition.kind === "boolean") {
      result[definition.key] = raw === "true";
    } else if (definition.kind === "datetime") {
      const parsed = new Date(raw);
      if (Number.isNaN(parsed.getTime())) throw new Error(`${definition.label} is invalid.`);
      result[definition.key] = parsed.toISOString();
    } else {
      result[definition.key] = raw;
    }
  }
  return result;
}

function createDraftProperty(key = "", label = ""): DraftProperty {
  return {
    draftId: globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`,
    key,
    label,
    kind: "text",
    required: false,
  };
}

function createConnectionDraft(
  initial: Partial<Pick<ConnectionDraft, "connectionTypeResourceId" | "direction">> = {},
): ConnectionDraft {
  return {
    draftId: globalThis.crypto?.randomUUID?.() ?? `connection-${Date.now()}-${Math.random()}`,
    targetResourceId: "",
    connectionTypeResourceId: initial.connectionTypeResourceId ?? "",
    direction: initial.direction ?? "outgoing",
  };
}

function allowedConnectionTargetTypes(
  rule: ConnectionTypeOption | undefined,
  rootType: "topic" | "entity",
  direction: ConnectionDirection,
): DomainResourceType[] {
  if (!rule || !rule.directionality) return [];
  return (["project", "topic", "entity"] as DomainResourceType[]).filter((candidateType) => {
    const forward = rule.allowedSourceTypes.includes(rootType) && rule.allowedTargetTypes.includes(candidateType);
    const reverse = rule.allowedSourceTypes.includes(candidateType) && rule.allowedTargetTypes.includes(rootType);
    if (rule.directionality === "symmetric") return forward || reverse;
    return direction === "outgoing" ? forward : reverse;
  });
}

async function createConnectionWithProjectionRetry(
  input: CreateConnectionInput,
): Promise<void> {
  const retryDelays = [180, 420, 900];
  for (let attempt = 0; ; attempt += 1) {
    try {
      await manjuApi.createConnection(input);
      return;
    } catch (reason: unknown) {
      const retryable = reason instanceof ManjuApiError && reason.code === "projection_pending";
      const delay = retryDelays[attempt];
      if (!retryable || delay === undefined) throw reason;
      await new Promise<void>((resolve) => globalThis.setTimeout(resolve, delay));
    }
  }
}

function isDomainResourceType(value: ResourceResponse["resource_type"]): value is DomainResourceType {
  return value === "project" || value === "topic" || value === "entity";
}

function newResourceId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `r-${Date.now().toString(36)}`;
}

function errorMessage(reason: unknown): string {
  if (reason instanceof ManjuApiError) return reason.message;
  if (reason instanceof Error) return reason.message;
  return "The request could not be completed.";
}

function humanType(kind: CreateKind): string {
  return kind;
}

function placeholderFor(kind: CreateKind): string {
  return {
    project: "Factory modernisation",
    topic: "Employees",
    entity: "Ada Lovelace",
  }[kind];
}
